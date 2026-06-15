"""wechat-dump-rs 后端集成 (替代 404 的 silo-backend)。

wechat-dump-rs (0xlane) 是成熟的微信 4.0 数据库解密工具:
  - `-a` 自动模式: 提取 key + 解密所有 db
  - `-k` 仅导出 key (输出到文件)
  - `-i <db> -k <key>` 离线解密单个 db

本模块负责:
1. 检测 wechat-dump-rs.exe 是否存在 (backends 目录 / PATH / 下载目录)
2. 调用它提取 key (-k 模式)
3. 调用它解密 db 目录 (-i 模式 或 -a 模式)

用户需自行下载 wechat-dump-rs.exe (因 DMCA, 项目可能需从镜像获取),
放到 %APPDATA%/silo/backends/ 或加入 PATH。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

# 可执行文件名 (Windows)
_WDR_NAMES = ("wechat-dump-rs.exe", "wechat-dump-rs", "WDR.exe")


def _candidate_paths() -> list[Path]:
    """所有可能找到 wechat-dump-rs 的位置。"""
    paths: list[Path] = []
    # 1. silo backends 目录
    try:
        from silo.platform.paths import rust_backend_dir

        backends = rust_backend_dir()
        for name in _WDR_NAMES:
            paths.append(backends / name)
    except Exception:
        pass
    # 2. 项目根 / scripts
    try:
        from silo.platform.paths import app_data_dir

        for name in _WDR_NAMES:
            paths.append(app_data_dir() / name)
    except Exception:
        pass
    # 3. 用户下载目录 (浏览器默认)
    if sys.platform == "win32":
        dl = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
        for name in _WDR_NAMES:
            paths.append(dl / name)
    # 4. PATH 查找
    for name in _WDR_NAMES:
        found = shutil.which(name)
        if found:
            paths.append(Path(found))
    # 5. 环境变量显式指定
    env_path = os.environ.get("WDR_PATH", "")
    if env_path:
        paths.append(Path(env_path))
    return paths


def find_wdr() -> Path | None:
    """查找 wechat-dump-rs 可执行文件。

    Returns:
        路径, 或 None (未找到)。
    """
    for p in _candidate_paths():
        if p.exists() and p.is_file():
            log.debug("找到 wechat-dump-rs: %s", p)
            return p
    return None


def is_wdr_available() -> bool:
    """wechat-dump-rs 是否可用。"""
    return find_wdr() is not None


def extract_key_with_wdr(
    *,
    timeout: int = 120,
    progress: "callable[[str], None] | None" = None,  # type: ignore[name-defined]
) -> str | None:
    """用 wechat-dump-rs -k 从运行中的微信进程提取 master key。

    wechat-dump-rs -k 会把 key 输出到 stdout 或文件。
    本函数解析输出提取 64 位 hex key。

    Args:
        timeout: 超时秒数。
        progress: 进度回调。

    Returns:
        64 位 hex key, 或 None。
    """
    wdr = find_wdr()
    if wdr is None:
        log.warning("wechat-dump-rs 未安装")
        return None

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            try:
                progress(msg)
            except Exception:  # noqa: BLE001
                pass

    _log(f"🔑 调用 wechat-dump-rs 提取 key: {wdr}")
    try:
        # -k 模式: 导出 key
        r = subprocess.run(
            [str(wdr), "-k"],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired:
        _log("⚠ wechat-dump-rs 提取 key 超时")
        return None
    except (OSError, subprocess.SubprocessError) as e:
        _log(f"⚠ wechat-dump-rs 调用失败: {e}")
        return None

    if r.returncode != 0:
        _log(f"⚠ wechat-dump-rs 返回码 {r.returncode}: {r.stderr[:200]}")
        return None

    # 从输出解析 key (64 位 hex)
    import re

    # 匹配 64 位 hex 字符串
    combined = (r.stdout or "") + "\n" + (r.stderr or "")
    m = re.search(r"\b([0-9a-fA-F]{64})\b", combined)
    if m:
        key = m.group(1).lower()
        _log(f"✓ key 提取成功: {key[:16]}...")
        return key

    # 某些版本把 key 写到文件
    _log("⚠ 输出中未找到 64 位 hex key, 检查文件...")
    _log(f"  stdout: {r.stdout[:300]}")
    _log(f"  stderr: {r.stderr[:300]}")
    return None


def decrypt_with_wdr(
    db_dir: str | Path,
    output_dir: str | Path,
    key_hex: str,
    *,
    timeout: int = 600,
    progress: "callable[[str], None] | None" = None,  # type: ignore[name-defined]
) -> bool:
    """用 wechat-dump-rs 解密 db 目录。

    策略: 遍历 db_dir 下所有 .db, 对每个用 -i <db> -k <key> 解密。
    某些版本支持目录模式, 优先尝试。

    Args:
        db_dir: 加密 db 目录。
        output_dir: 输出目录。
        key_hex: 64 位 hex key。
        timeout: 超时秒数。
        progress: 进度回调。

    Returns:
        True 至少一个 db 解密成功。
    """
    wdr = find_wdr()
    if wdr is None:
        log.warning("wechat-dump-rs 未安装")
        return False

    db_dir = Path(db_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            try:
                progress(msg)
            except Exception:  # noqa: BLE001
                pass

    dbs = [p for p in db_dir.rglob("*.db") if not p.name.endswith(("-wal", "-shm", "-journal"))]
    _log(f"🔐 用 wechat-dump-rs 解密 {len(dbs)} 个 db...")

    success = 0
    for db in dbs:
        rel = db.relative_to(db_dir)
        out = output_dir / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        try:
            r = subprocess.run(
                [str(wdr), "-i", str(db), "-k", key_hex, "-o", str(out)],
                capture_output=True,
                text=True,
                timeout=timeout,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if r.returncode == 0 and out.exists():
                success += 1
            else:
                log.debug("解密 %s 失败: %s", db.name, r.stderr[:200])
        except (OSError, subprocess.SubprocessError, subprocess.TimeoutExpired) as e:
            log.warning("解密 %s 异常: %s", db.name, e)

    _log(f"✓ 解密完成: {success}/{len(dbs)} 成功")
    return success > 0


def decrypt_all_with_wdr(
    *,
    timeout: int = 600,
    progress: "callable[[str], None] | None" = None,  # type: ignore[name-defined]
) -> Path | None:
    """用 wechat-dump-rs -a 自动模式: 提取 key + 解密所有 db。

    Returns:
        解密产物目录, 或 None。
    """
    wdr = find_wdr()
    if wdr is None:
        return None

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            try:
                progress(msg)
            except Exception:  # noqa: BLE001
                pass

    _log("🚀 wechat-dump-rs -a 自动模式 (提取 key + 解密所有 db)...")
    try:
        r = subprocess.run(
            [str(wdr), "-a"],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except (OSError, subprocess.SubprocessError, subprocess.TimeoutExpired) as e:
        _log(f"⚠ wechat-dump-rs -a 失败: {e}")
        return None

    if r.returncode != 0:
        _log(f"⚠ wechat-dump-rs -a 返回码 {r.returncode}")
        return None

    # 从输出解析 output 目录
    import re

    combined = (r.stdout or "") + "\n" + (r.stderr or "")
    _log(f"  输出: {combined[:300]}")
    # 查找 "output to" 或 "decryption complete" 之后的路径
    m = re.search(r"output\s*(?:to)?[:\s]+([A-Za-z]:\\[^\s]+|/[^\s]+)", combined, re.IGNORECASE)
    if m:
        out_dir = Path(m.group(1))
        if out_dir.exists():
            _log(f"✓ 解密产物: {out_dir}")
            return out_dir
    return None


__all__ = [
    "decrypt_all_with_wdr",
    "decrypt_with_wdr",
    "extract_key_with_wdr",
    "find_wdr",
    "is_wdr_available",
]
