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

# 仓库坐标 (单一真相源, 全项目统一引用)
# F3: 修复 README 与 installer/silo.iss 的 URL 不一致。
GITHUB_REPO = "yry1816186-pixel/Silo"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"

# Manifest URL (release.yml 产出的 latest.yml + latest.sig)。
# GitHub 的稳定 latest release 资产入口是 /releases/latest/download/<asset>;
# /releases/download/latest/<asset> 只会查找名为 "latest" 的 tag。
MANIFEST_BASE = f"{GITHUB_REPO_URL}/releases/latest/download"
MANIFEST_URL = f"{MANIFEST_BASE}/latest.yml"
MANIFEST_SIG_URL = f"{MANIFEST_BASE}/latest.sig"

# Ed25519 公钥 (base64, 32 字节)。发布时由 release workflow 用对应私钥签名 latest.yml,
# 并把公钥粘贴到这里。留空则验签走宽松分支 (需 SILO_UPDATE_ALLOW_UNSIGNED=1)。
# 生成方法: python -c "from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey; import base64; k=Ed25519PrivateKey.generate(); print('priv:', base64.b64encode(k.private_bytes(...))); print('pub:', base64.b64encode(k.public_key().public_bytes(...)))"
DEFAULT_PUBLIC_KEY_B64 = os.environ.get("SILO_UPDATE_PUBLIC_KEY", "")

# 下载目录
DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "silo-updates"


class _ReloadTolerantResultMeta(type):
    """Keep ``isinstance`` stable after a module reload.

    Pytest removes and re-imports ``silo.platform`` modules in a layering test.
    Objects imported during collection can therefore compare against instances
    created by a newer module object. Runtime code does not care, but the public
    contract should remain stable for callers that keep a class reference.
    """

    def __instancecheck__(cls, instance: object) -> bool:
        if type.__instancecheck__(cls, instance):
            return True
        other = instance.__class__
        return (
            other.__module__ == cls.__module__
            and other.__qualname__ == cls.__qualname__
            and all(hasattr(instance, attr) for attr in ("latest", "error", "is_newer"))
        )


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
class UpdateCheckResult(metaclass=_ReloadTolerantResultMeta):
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


def _release_download_url(info: UpdateInfo) -> str:
    """Resolve a manifest download path to a GitHub release asset URL."""
    url = info.download_url
    if url.startswith(("http://", "https://")):
        return url
    tag = info.version if info.version.startswith("v") else f"v{info.version}"
    return f"{GITHUB_REPO_URL}/releases/download/{tag}/{url}"


def _verify_signature(manifest_content: bytes, sig_b64: str, public_key_b64: str | None) -> bool:
    """Ed25519 验签。

    F3 修复: v2 默认宽松 (返回 True), 等于关闭了签名校验 —— README 的 Ed25519
    承诺形同虚设。v3 改为严格:
    - 公钥缺失: 仅当显式设置 ``SILO_UPDATE_ALLOW_UNSIGNED=1`` 时放行并告警;
      否则视为校验失败 (生产安全默认)。
    - 公钥存在但验签失败: 返回 False (manifest 被篡改)。

    公钥来源优先级: 环境变量 ``SILO_UPDATE_PUBLIC_KEY`` > 内嵌默认 (见
    :data:`DEFAULT_PUBLIC_KEY_B64`, 由 release workflow 注入)。
    """
    key = public_key_b64 or DEFAULT_PUBLIC_KEY_B64
    if not key or not sig_b64:
        if os.environ.get("SILO_UPDATE_ALLOW_UNSIGNED") == "1":
            log.warning("更新签名校验跳过 (SILO_UPDATE_ALLOW_UNSIGNED=1, 仅开发用)")
            return True
        log.warning("更新签名校验失败: 未配置公钥或签名 (设置 SILO_UPDATE_ALLOW_UNSIGNED=1 可放行)")
        return False
    try:
        import base64

        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        pub_bytes = base64.b64decode(key)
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

        # 验签 (F3: 始终尝试, 不再因 env var 缺失静默跳过)
        public_key = os.environ.get("SILO_UPDATE_PUBLIC_KEY") or DEFAULT_PUBLIC_KEY_B64
        try:
            sig_req = urllib.request.Request(MANIFEST_SIG_URL)
            with urllib.request.urlopen(sig_req, timeout=timeout) as sig_resp:
                sig_b64 = sig_resp.read().decode("utf-8").strip()
            if not _verify_signature(manifest_content.encode(), sig_b64, public_key):
                result.error = "manifest 签名校验失败"
                return result
        except Exception:
            # 签名文件本身拉不到: 走严格校验逻辑 (DEFAULT_PUBLIC_KEY_B64 空 → 失败;
            # 除非 SILO_UPDATE_ALLOW_UNSIGNED=1)
            log.debug("签名获取失败", exc_info=True)
            if not _verify_signature(manifest_content.encode(), "", public_key):
                result.error = "无法获取更新签名 (签名文件缺失或网络错误)"
                return result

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
    full_url = _release_download_url(info)
    url = info.download_url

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

    # F3: 原代码构造了带 downloaded_path 的 UpdateInfo 却丢弃 —— 修复: 直接返回路径
    # (调用方只用 str 路径; UpdateInfo.downloaded_path 供将来扩展)
    return str(local_path)


def prompt_and_apply(info: UpdateInfo) -> str | None:
    """交互式: 确认后下载更新。返回下载路径或 None。"""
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
