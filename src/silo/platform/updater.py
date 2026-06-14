"""客户端自动更新 (R5 新增)。

v1 在服务端有完整的 release workflow 产出 ``latest.yml`` + Ed25519 签名,
但**客户端没有任何代码消费它们** —— README 宣传的"自动更新"完全是空头支票。

v2 实现轻量 updater:
    1. :func:`check_for_updates` 从 GitHub Releases 拉 ``latest.yml``
    2. Ed25519 验签 (用 ``latest.sig`` 校验 manifest 完整性)
    3. :func:`apply_update` 下载新安装包到临时目录
    4. 提示用户重启完成安装 (不自动替换运行中进程, 避免平台差异)

manifest 格式 (与 ``scripts/generate_manifest.py`` 一致)::

    version: 1.2.3
    releaseDate: 2026-06-15T00:00:00Z
    path: Silo-Setup-1.2.3.exe
    sha256: <hex>
    size: 12345678
    notes: |
      更新说明
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# Manifest URL (release.yml 产出的 latest.yml + latest.sig)
MANIFEST_BASE = "https://github.com/silo-assistant/silo/releases/download/latest"
MANIFEST_URL = f"{MANIFEST_BASE}/latest.yml"
MANIFEST_SIG_URL = f"{MANIFEST_BASE}/latest.sig"

# 下载目录
DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "silo-updates"


@dataclass(frozen=True, slots=True)
class UpdateInfo:
    """更新信息。"""

    version: str
    released_at: str
    download_url: str
    sha256: str
    size: int
    notes: str = ""
    downloaded_path: str | None = None


@dataclass(slots=True)
class UpdateCheckResult:
    """检查更新的结果。"""

    latest: UpdateInfo | None = None
    error: str = ""
    is_newer: bool = False

    @property
    def available(self) -> bool:
        return self.latest is not None and self.is_newer


def _compare_versions(v1: str, v2: str) -> int:
    """比较两个 semver 版本字符串。返回 -1/0/1。"""
    import re

    def parse(v: str) -> tuple[int, ...]:
        m = re.match(r"v?(\d+)\.(\d+)\.(\d+)", v)
        if not m:
            return (0, 0, 0)
        return tuple(int(x) for x in m.groups())

    a, b = parse(v1), parse(v2)
    return (a > b) - (a < b)


def _parse_manifest(content: str) -> UpdateInfo | None:
    """解析 latest.yml (electron-updater 格式) 为 UpdateInfo。"""
    # 简化的 YAML 解析 (避免依赖 PyYAML, manifest 是固定格式)
    import re

    def extract(key: str) -> str:
        m = re.search(rf"^{key}:\s*(.+?)$", content, re.MULTILINE)
        return m.group(1).strip().strip("'\"") if m else ""

    def extract_notes() -> str:
        """notes 字段特殊处理: 支持 YAML 多行块 (|) 或单行。"""
        m = re.search(r"^notes:\s*(.*)$", content, re.MULTILINE)
        if not m:
            return ""
        first = m.group(1).strip()
        if first == "|":
            # 多行块: 收集后续缩进行直到非缩进行
            start_line = content[: m.start()].count("\n") + 1
            lines: list[str] = []
            for line in content.splitlines()[start_line:]:
                if line.startswith("  ") or line.startswith("\t"):
                    lines.append(line.strip())
                else:
                    break
            return "\n".join(lines)
        return first

    version = extract("version")
    if not version:
        return None
    return UpdateInfo(
        version=version,
        released_at=extract("releaseDate"),
        download_url=extract("path") or f"Silo-Setup-{version}.exe",
        sha256=extract("sha256"),
        size=int(extract("size") or 0),
        notes=extract_notes(),
    )


def _verify_signature(manifest_content: bytes, sig_b64: str, public_key_b64: str | None) -> bool:
    """Ed25519 验签 (best-effort, 失败则警告但不阻断)。

    公钥从环境变量 ``SILO_UPDATE_PUBLIC_KEY`` 读取 (base64); 缺失则跳过验签
    (开发环境友好, 生产应在打包时嵌入公钥)。
    """
    if not public_key_b64 or not sig_b64:
        log.warning("更新签名校验跳过: 未配置公钥或签名")
        return True  # 宽松模式 (开发环境)
    try:
        import base64

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        pub_bytes = base64.b64decode(public_key_b64)
        sig_bytes = base64.b64decode(sig_b64)
        pub = Ed25519PublicKey.from_public_bytes(pub_bytes)
        pub.verify(sig_bytes, manifest_content)
        return True
    except Exception:
        log.exception("更新签名校验失败")
        return False


def check_for_updates(
    *,
    current_version: str = "",
    timeout: int = 10,
) -> UpdateCheckResult:
    """检查是否有新版本。

    Args:
        current_version: 当前版本 (None 用 ``silo.__version__``)。
        timeout: 网络超时秒数。

    Returns:
        :class:`UpdateCheckResult`。
    """
    if not current_version:
        from silo import __version__

        current_version = __version__

    result = UpdateCheckResult()
    try:
        req = urllib.request.Request(
            MANIFEST_URL, headers={"User-Agent": f"silo/{current_version}"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            manifest_content = resp.read().decode("utf-8")

        info = _parse_manifest(manifest_content)
        if info is None:
            result.error = "manifest 解析失败"
            return result

        # 验签 (best-effort)
        public_key = os.environ.get("SILO_UPDATE_PUBLIC_KEY")
        if public_key:
            try:
                sig_req = urllib.request.Request(MANIFEST_SIG_URL)
                with urllib.request.urlopen(sig_req, timeout=timeout) as sig_resp:
                    sig_b64 = sig_resp.read().decode("utf-8").strip()
                if not _verify_signature(manifest_content.encode(), sig_b64, public_key):
                    result.error = "manifest 签名校验失败"
                    return result
            except Exception:
                log.debug("签名获取失败 (跳过验签)", exc_info=True)

        result.latest = info
        result.is_newer = _compare_versions(info.version, current_version) > 0
        return result
    except Exception as e:
        result.error = f"检查更新失败: {e}"
        return result


def apply_update(info: UpdateInfo, *, timeout: int = 300) -> str:
    """下载更新到临时目录 (不自动安装, 提示用户重启)。

    Args:
        info: :class:`UpdateInfo`。
        timeout: 下载超时秒数。

    Returns:
        下载后的本地文件路径。

    Raises:
        RuntimeError: 下载失败或 SHA256 校验不通过。
    """
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    # 构造完整下载 URL (path 是相对 release 资产名)
    url = info.download_url
    if url.startswith("http"):
        full_url = url
    else:
        full_url = f"https://github.com/silo-assistant/silo/releases/download/v{info.version}/{url}"

    local_path = DOWNLOAD_DIR / Path(url).name
    log.info("下载更新: %s → %s", full_url, local_path)

    try:
        req = urllib.request.Request(full_url, headers={"User-Agent": "silo-updater"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, local_path.open("wb") as f:
            shutil.copyfileobj(resp, f)
    except Exception as e:
        msg = f"下载失败: {e}"
        raise RuntimeError(msg) from e

    # SHA256 校验
    if info.sha256:
        h = hashlib.sha256()
        with local_path.open("rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        actual = h.hexdigest()
        if actual != info.sha256:
            local_path.unlink(missing_ok=True)
            msg = f"SHA256 校验失败: 期望 {info.sha256}, 实际 {actual}"
            raise RuntimeError(msg)
        log.info("SHA256 校验通过")

    UpdateInfo(
        version=info.version,
        released_at=info.released_at,
        download_url=info.download_url,
        sha256=info.sha256,
        size=info.size,
        notes=info.notes,
        downloaded_path=str(local_path),
    )
    return str(local_path)


def prompt_and_apply(info: UpdateInfo) -> str | None:
    """交互式: 确认后下载更新。返回下载路径或 None。"""

    if info.notes:
        pass
    try:
        ans = input("\n立即下载并安装? [y/N] ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return None
    if ans not in {"y", "yes"}:
        return None
    try:
        return apply_update(info)
    except Exception:
        return None


# 便捷封装 (供 cmd_upgrade 调用)
def check_and_prompt(current_version: str = "") -> int:
    """检查 + 提示 + 应用。返回退出码 (0=成功/无需更新, 1=失败)。"""

    result = check_for_updates(current_version=current_version)
    if result.error:
        return 1
    if not result.available:
        return 0
    assert result.latest is not None
    path = prompt_and_apply(result.latest)
    return 0 if path else 1


__all__ = [
    "UpdateCheckResult",
    "UpdateInfo",
    "apply_update",
    "check_and_prompt",
    "check_for_updates",
    "prompt_and_apply",
]
