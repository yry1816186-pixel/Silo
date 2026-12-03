"""开机自启 (统一实现, 消除原项目的两套冲突实现)。

原项目问题:
- ``src/butler/autostart.py`` 用 schtasks (计划任务)
- ``install_autostart.py`` 用 winreg (注册表 Run 键)
- 两者 ``install_autostart`` 符号名冲突, 只有前者被 wizard 使用

本模块统一为单一实现, 优先用注册表 Run 键 (更简单, 用户可见可管理),
并提供 schtasks 作为备选。

仅 Windows 实现实际功能; 其他平台提供 stub (架构预留)。
"""

from __future__ import annotations

import logging
import sys
from enum import StrEnum

log = logging.getLogger(__name__)

APP_NAME = "Silo"


class AutostartMethod(StrEnum):
    """自启实现方式。"""

    REGISTRY = "registry"  # HKCU\...\Run (Windows)
    SCHEDTASK = "schtasks"  # 计划任务 (Windows)
    LAUNCHCTL = "launchctl"  # macOS LaunchAgent
    DESKTOP = "desktop"  # Linux .desktop autostart


def is_supported() -> bool:
    """当前平台是否支持自启。"""
    return sys.platform == "win32"


# ---------------------------------------------------------------------------
# Windows: 注册表 Run 键 (默认, 更简单)
# ---------------------------------------------------------------------------


def _win_run_key() -> str:
    return r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"


def _launcher_path() -> str:
    """获取启动器路径 (silo.exe 或 python -m silo)。"""
    # 打包后: sys.executable 是 silo.exe
    # 开发模式: 用 pythonw + silo 模块
    if getattr(sys, "frozen", False):
        return sys.executable
    # 开发模式: 用 pythonw
    import shutil
    from pathlib import Path

    pythonw = Path(sys.executable).parent / "pythonw.exe"
    if pythonw.exists():
        return f'"{pythonw}" -m silo'
    python_exe = shutil.which("python") or sys.executable
    return f'"{python_exe}" -m silo'


def install() -> bool:
    """安装开机自启。

    Returns:
        True 成功; False 不支持或失败。
    """
    if not is_supported():
        log.warning("当前平台不支持自启: %s", sys.platform)
        return False
    try:
        import winreg

        # 用 CreateKeyEx 而不是 OpenKey: 全新的 Windows 账号下 Run 键可能根本不存在,
        # OpenKey 会抛 FileNotFoundError (WinError 2), 自启会静默失败。
        key = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _win_run_key(), 0, winreg.KEY_SET_VALUE)
        with key:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _launcher_path())
        log.info("已安装开机自启 (注册表 Run 键)")
        return True
    except OSError as e:
        log.error("安装自启失败: %s", e)
        return False


def uninstall() -> bool:
    """卸载开机自启。

    Returns:
        True 成功; False 不支持或未安装。
    """
    if not is_supported():
        return False
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _win_run_key(), 0, winreg.KEY_SET_VALUE)
        with key:
            winreg.DeleteValue(key, APP_NAME)
        log.info("已卸载开机自启")
        return True
    except FileNotFoundError:
        return False  # 本来就没装
    except OSError as e:
        log.error("卸载自启失败: %s", e)
        return False


def is_installed() -> bool:
    """检测是否已安装自启。"""
    if not is_supported():
        return False
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _win_run_key(), 0, winreg.KEY_READ)
        with key:
            try:
                winreg.QueryValueEx(key, APP_NAME)
                return True
            except FileNotFoundError:
                return False
    except OSError:
        return False


def status() -> dict[str, object]:
    """返回自启状态 (供 UI/doctor 用)。"""
    return {
        "supported": is_supported(),
        "installed": is_installed(),
        "method": AutostartMethod.REGISTRY.value if is_supported() else None,
        "platform": sys.platform,
    }


# 兼容性别名 (与原项目符号名一致, 便于迁移)
install_autostart = install
uninstall_autostart = uninstall


__all__ = [
    "APP_NAME",
    "AutostartMethod",
    "install",
    "install_autostart",
    "is_installed",
    "is_supported",
    "status",
    "uninstall",
    "uninstall_autostart",
]
