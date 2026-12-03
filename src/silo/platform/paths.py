"""跨平台路径解析。

所有运行时路径的**唯一**来源。禁止在代码其他位置硬编码绝对路径
(尤其是开发机专属的绝对路径 —— 所有路径必须经本模块解析)。

设计目标:
- Windows 主目标: 使用 ``%%APPDATA%%/silo`` 存数据
- macOS/Linux: 使用 XDG / ``~/.local/share/silo``
- 开发模式: 若检测到 ``SILO_DEV=1`` 或在源码树内,使用项目内 ``_dev_data/``

所有目录按需创建,权限仅当前用户可读(尤其是 secrets 目录)。
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import cast

# 应用名 (用作目录名)
APP_NAME = "silo"

# 单实例 IPC 端口 (默认; 可被配置覆盖)
DEFAULT_SINGLE_INSTANCE_PORT = 53170


def _live_module() -> ModuleType | None:
    """Return the currently imported paths module.

    Some tests deliberately remove and re-import ``silo.platform`` modules to
    validate layering. Directly imported old function objects can survive that
    cycle; delegating through ``sys.modules`` keeps all callers on one live path
    configuration instead of accidentally writing to different databases.
    """
    return sys.modules.get(__name__)


def _live_path(function_name: str) -> Path | None:
    """Delegate to the currently imported module when this is a stale function."""
    live = _live_module()
    if live is None or live.__dict__ is globals():
        return None
    fn = getattr(live, function_name)
    if not callable(fn):
        return None
    return cast("Callable[[], Path]", fn)()


def _reset_live_path_cache() -> bool:
    """Reset cache on the live module when this is a stale function."""
    live = _live_module()
    if live is None or live.__dict__ is globals():
        return False
    fn = live.__dict__.get("reset_path_cache")
    if callable(fn):
        cast("Callable[[], None]", fn)()
    return True


def _is_dev_mode() -> bool:
    """检测是否处于开发模式。

    判据 (任一即视为开发):
    - 环境变量 ``SILO_DEV=1``
    - 当前工作目录或 sys.executable 位于源码 ``src/silo`` 树内
    """
    if os.environ.get("SILO_DEV", "").lower() in {"1", "true", "yes"}:
        return True
    # sys.executable 在开发模式通常是 venv 的 python; 判断 venv 是否在项目里
    exe = Path(sys.executable).resolve()
    return "src" in exe.parts and "silo" in exe.parts


@lru_cache(maxsize=1)
def _project_root() -> Path:
    """返回项目根目录 (仅开发模式使用)。"""
    # 本文件: <root>/src/silo/platform/paths.py
    return Path(__file__).resolve().parents[3]


@lru_cache(maxsize=1)
def app_data_dir() -> Path:
    """返回应用数据根目录。

    开发模式返回 ``<project>/_dev_data/``, 生产模式返回 OS 规范目录。
    目录会被创建。

    Returns:
        应用数据目录 Path。
    """
    delegated = _live_path("app_data_dir")
    if delegated is not None:
        return delegated
    d = _project_root() / "_dev_data" if _is_dev_mode() else _os_app_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _os_app_data_dir() -> Path:
    """按 OS 规范返回应用数据目录 (不创建)。"""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        if base:
            return Path(base) / APP_NAME
        # 兜底: %USERPROFILE%\AppData\Roaming\silo
        return Path.home() / "AppData" / "Roaming" / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    # Linux / 其他 POSIX
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / APP_NAME
    return Path.home() / ".local" / "share" / APP_NAME


# ---- 子目录便捷访问 ---------------------------------------------------------


def cache_dir() -> Path:
    """解密产物 / 临时缓存目录。会被一键清除。"""
    delegated = _live_path("cache_dir")
    if delegated is not None:
        return delegated
    d = app_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    """日志目录。"""
    delegated = _live_path("logs_dir")
    if delegated is not None:
        return delegated
    d = app_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def secrets_dir() -> Path:
    """密钥目录 (最高敏感)。权限限制为仅当前用户。

    Windows 下调用 ``icacls`` 锁定; Linux/macOS 用 ``chmod 700``。
    """
    delegated = _live_path("secrets_dir")
    if delegated is not None:
        return delegated
    d = app_data_dir() / "secrets"
    d.mkdir(parents=True, exist_ok=True)
    _restrict_permissions(d)
    return d


def config_path() -> Path:
    """主配置文件路径。"""
    delegated = _live_path("config_path")
    if delegated is not None:
        return delegated
    return app_data_dir() / "config.toml"


def db_path() -> Path:
    """应用主数据库路径。"""
    delegated = _live_path("db_path")
    if delegated is not None:
        return delegated
    return app_data_dir() / "silo.db"


def crash_flag_path() -> Path:
    """崩溃标志文件路径 (运行时哨兵)。

    - 启动时创建/更新 (写入启动时间戳)
    - 正常退出时删除 (aboutToQuit 信号触发)
    - 异常退出 (崩溃/kill -9) 时文件残留 → 下次启动检测到 = 上次崩溃

    Returns:
        ``<app_data_dir>/.running`` 路径 (文件可能不存在)。
    """
    delegated = _live_path("crash_flag_path")
    if delegated is not None:
        return delegated
    return app_data_dir() / ".running"


def _restrict_permissions(path: Path) -> None:
    """将目录权限限制为仅当前用户可访问。

    失败时静默 (best-effort) —— 权限收窄失败不应阻断启动。
    """
    try:
        if sys.platform == "win32":
            _win_restrict(path)
        else:
            path.chmod(0o700)
    except OSError:
        pass


def _win_restrict(path: Path) -> None:  # pragma: no cover - 平台特定
    """Windows: 用 icacls 移除继承, 仅保留当前用户完全控制。"""
    import subprocess

    user = os.environ.get("USERNAME") or ""
    if not user:
        return
    # 禁用继承并复制, 然后移除其他 ACE
    subprocess.run(
        ["icacls", str(path), "/inheritance:r"],
        capture_output=True,
        check=False,
        timeout=10,
    )
    subprocess.run(
        ["icacls", str(path), "/grant:r", f"{user}:(OI)(CI)F"],
        capture_output=True,
        check=False,
        timeout=10,
    )


# ---- Rust 后端二进制路径 ----------------------------------------------------


def rust_backend_dir() -> Path:
    """Rust 后端二进制存放目录 (由 binary_manager 下载)。"""
    delegated = _live_path("rust_backend_dir")
    if delegated is not None:
        return delegated
    d = app_data_dir() / "backends"
    d.mkdir(parents=True, exist_ok=True)
    return d


def rust_backend_path() -> Path:
    """Rust 后端可执行文件路径 (按平台)。"""
    delegated = _live_path("rust_backend_path")
    if delegated is not None:
        return delegated
    d = rust_backend_dir()
    if sys.platform == "win32":
        return d / "silo-backend.exe"
    if sys.platform == "darwin":
        return d / "silo-backend"
    return d / "silo-backend"


# ---- 开发辅助 --------------------------------------------------------------


def reset_path_cache() -> None:
    """重置所有 lru_cache。**仅测试用**。"""
    if _reset_live_path_cache():
        return
    app_data_dir.cache_clear()
    _project_root.cache_clear()


__all__ = [
    "APP_NAME",
    "DEFAULT_SINGLE_INSTANCE_PORT",
    "app_data_dir",
    "cache_dir",
    "config_path",
    "crash_flag_path",
    "db_path",
    "logs_dir",
    "reset_path_cache",
    "rust_backend_dir",
    "rust_backend_path",
    "secrets_dir",
]
