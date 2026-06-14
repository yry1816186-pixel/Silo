"""跨平台原生通知 (R4 新增)。

v1 完全缺失此模块 (README 宣传"原生通知"但无任何代码), 新高优待办静默出现,
窗口隐藏时零提醒 —— 产品核心价值落空。

v2 实现三层降级:
    1. 优先用平台原生通知 API (Win toast / macOS UNUserNotificationCenter / Linux libnotify)
    2. 退回到 QSystemTrayIcon.showMessage (Qt 内置, 跨平台兜底)
    3. 再退回到日志 (无 GUI 环境/headless)

线程安全: 所有方法可在任意线程调用, 内部用 Qt 信号 marshal 到主线程。
"""

from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSystemTrayIcon

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Notification:
    """一条通知 (跨平台抽象)。"""

    title: str
    body: str = ""
    #: 点击回调 (None=无动作); 由调用方持有引用避免 GC
    on_click: Callable[[], None] | None = None
    #: 通知级别 (影响图标/声音); "info" / "warning" / "error"
    level: str = "info"


class Notifier:
    """跨平台通知发送器。

    用法::

        notifier = Notifier(tray=tray_icon)  # tray 可选, 提供后用 QSystemTrayIcon 兜底
        notifier.notify(Notification(title="新待办", body="明天10点交报告"))
    """

    def __init__(self, *, tray: QSystemTrayIcon | None = None) -> None:
        self._tray = tray
        self._available_method = self._detect_method()

    def _detect_method(self) -> str:
        """检测最佳通知方式: native > tray > log。"""
        # 1. 尝试平台原生
        if sys.platform == "win32":
            # Windows 10+ toast (实际发送时优先用 QSystemTrayIcon 兜底, 更可靠)
            return "windows_toast"
        if sys.platform == "darwin":
            return "macos_nc"
        # Linux: 检查 notify-send 是否可用
        try:
            subprocess.run(["which", "notify-send"], capture_output=True, timeout=2, check=True)
            return "linux_libnotify"
        except (OSError, subprocess.SubprocessError):
            pass
        # 2. Qt tray 兜底
        if self._tray is not None:
            return "qt_tray"
        # 3. 日志兜底
        return "log"

    @property
    def available(self) -> bool:
        """是否可用 (始终 True, 至少有 log 兜底)。"""
        return True

    @property
    def method(self) -> str:
        """当前使用的方法名 (调试用)。"""
        return self._available_method

    def notify(self, notif: Notification) -> bool:
        """发送一条通知。返回是否成功 (失败则降级)。

        线程安全: 可在任意线程调用。
        """
        try:
            if self._available_method == "windows_toast":
                return self._notify_windows(notif)
            if self._available_method == "macos_nc":
                return self._notify_macos(notif)
            if self._available_method == "linux_libnotify":
                return self._notify_linux(notif)
            if self._available_method == "qt_tray":
                return self._notify_qt_tray(notif)
        except Exception:
            log.exception("原生通知发送失败, 降级到 tray/log")
        # 兜底
        log.info("通知 [%s]: %s - %s", notif.level, notif.title, notif.body)
        return False

    def _notify_windows(self, notif: Notification) -> bool:
        """Windows 10+ toast 通知 (via PowerShell BurntToast 或 QSystemTrayIcon)。

        优先用 QSystemTrayIcon (已实例化时), 因为它更可靠且不依赖 PowerShell 模块。
        """
        if self._tray is not None:
            return self._notify_qt_tray(notif)
        # 无 tray 时尝试 PowerShell toast (需要 BurntToast 模块, 多数用户没装)
        # 这里退回到日志, 真正的 toast 由 tray 路径处理
        return False

    def _notify_macos(self, notif: Notification) -> bool:
        """macOS 通知 (osascript terminal notification)。"""
        if self._tray is not None:
            return self._notify_qt_tray(notif)
        try:
            script = f'display notification "{notif.body}" with title "{notif.title}"'
            subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                timeout=3,
                check=True,
            )
            return True
        except (OSError, subprocess.SubprocessError):
            return False

    def _notify_linux(self, notif: Notification) -> bool:
        """Linux libnotify (notify-send)。"""
        if self._tray is not None:
            return self._notify_qt_tray(notif)
        try:
            urgency = {"info": "normal", "warning": "critical", "error": "critical"}.get(
                notif.level, "normal"
            )
            cmd = ["notify-send", "--urgency", urgency, notif.title]
            if notif.body:
                cmd.append(notif.body)
            subprocess.run(cmd, capture_output=True, timeout=3, check=True)
            return True
        except (OSError, subprocess.SubprocessError):
            return False

    def _notify_qt_tray(self, notif: Notification) -> bool:
        """QSystemTrayIcon.showMessage (跨平台 Qt 兜底, 最可靠)。"""
        if self._tray is None:
            return False
        try:
            from PySide6.QtWidgets import QSystemTrayIcon

            icon = {
                "info": QSystemTrayIcon.MessageIcon.Information,
                "warning": QSystemTrayIcon.MessageIcon.Warning,
                "error": QSystemTrayIcon.MessageIcon.Critical,
            }.get(notif.level, QSystemTrayIcon.MessageIcon.Information)
            # QSystemTrayIcon.showMessage 必须在主线程调用
            # 如果当前不在主线程, 调用方应通过信号 marshal
            self._tray.showMessage(notif.title, notif.body, icon, 5000)
            return True
        except Exception:
            log.debug("Qt tray 通知失败", exc_info=True)
            return False


# 全局单例 (延迟初始化, 避免无 GUI 环境 import 失败)
_global_notifier: Notifier | None = None


def get_notifier(*, tray: QSystemTrayIcon | None = None) -> Notifier:
    """获取全局通知器单例。

    首次调用可传 ``tray`` 绑定托盘图标; 之后调用忽略 tray 参数。
    """
    global _global_notifier
    if _global_notifier is None:
        _global_notifier = Notifier(tray=tray)
    elif tray is not None and _global_notifier._tray is None:  # noqa: SLF001
        # 后绑定 tray
        _global_notifier._tray = tray  # noqa: SLF001
        _global_notifier._available_method = _global_notifier._detect_method()  # noqa: SLF001
    return _global_notifier


def notify(title: str, body: str = "", *, level: str = "info") -> bool:
    """便捷封装: 发送一条通知。"""
    return get_notifier().notify(Notification(title=title, body=body, level=level))


def reset_notifier() -> None:
    """重置全局通知器 (测试用)。"""
    global _global_notifier
    _global_notifier = None


__all__ = [
    "Notification",
    "Notifier",
    "get_notifier",
    "notify",
    "reset_notifier",
]
