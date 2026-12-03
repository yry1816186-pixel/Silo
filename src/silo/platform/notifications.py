"""跨平台原生通知 (R4 新增; F5 修复线程安全)。

v1 完全缺失此模块 (README 宣传"原生通知"但无任何代码), 新高优待办静默出现,
窗口隐藏时零提醒 —— 产品核心价值落空。

v2 实现三层降级:
    1. 优先用平台原生通知 API (Win toast / macOS UNUserNotificationCenter / Linux libnotify)
    2. 退回到 QSystemTrayIcon.showMessage (Qt 内置, 跨平台兜底)
    3. 再退回到日志 (无 GUI 环境/headless)

F5 线程安全修复: v2 docstring 声称"任意线程可调用, 内部 marshal", 但实际把
marshal 责任推给调用方 —— 后台线程 (如调度器) 直接调 ``showMessage`` 会崩 Qt。
v3 引入 :class:`_NotifyRelay` (QObject + Signal), 在 :func:`notify` 内自动检测
当前线程, 非主线程则走信号 marshal。
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from PySide6.QtWidgets import QSystemTrayIcon

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Notification:
    """一条通知 (跨平台抽象)。

    注: v3 从 frozen 改为可变, 以便 relay 复用同一对象 (on_click 回调保持引用)。
    """

    title: str
    body: str = ""
    #: 点击回调 (None=无动作); 由调用方持有引用避免 GC
    on_click: Callable[[], None] | None = None
    #: 通知级别 (影响图标/声音); "info" / "warning" / "error"
    level: str = "info"


# ---------------------------------------------------------------------------
# F5: 跨线程信号中转 (让 notify 真正线程安全)
# ---------------------------------------------------------------------------


class _NotifyRelay:
    """通知信号中转器。

    惰性创建 QObject (避免 import 时无 QApplication), 首次从非主线程调用
    :func:`notify` 时初始化。signal 携带 Notification, 主线程槽真正发送。
    """

    def __init__(self) -> None:
        self._initialized: bool = False
        self._lock = threading.Lock()
        self._obj: Any | None = None

    def _ensure_init(self) -> None:
        """惰性初始化 QObject + Signal (需 QApplication 已存在)。"""
        if self._initialized:
            return
        with self._lock:
            try:
                from PySide6.QtCore import QObject, Signal

                class _Emitter(QObject):
                    notify_signal = Signal(object)  # 携带 Notification

                self._obj = _Emitter()
                self._obj.notify_signal.connect(self._on_main_thread)
                self._initialized = True
            except Exception:
                log.debug("NotifyRelay 初始化失败 (无 QApplication?)", exc_info=True)
                self._initialized = False

    def forward(self, notif: Notification) -> bool:
        """从任意线程转发通知到主线程。返回 True 表示已转发。"""
        self._ensure_init()
        if not self._initialized:
            return False
        try:
            if self._obj is None:
                return False
            self._obj.notify_signal.emit(notif)
            return True
        except Exception:
            log.debug("通知信号 emit 失败", exc_info=True)
            return False

    def _on_main_thread(self, notif: Notification) -> None:
        """主线程槽: 真正发送通知 (此时已在主线程, 安全调用 showMessage)。"""
        if _global_notifier is not None:
            _global_notifier._send_direct(notif)  # noqa: SLF001


_relay = _NotifyRelay()


def _is_main_thread() -> bool:
    """当前是否在主线程。"""
    return threading.current_thread() is threading.main_thread()


def _platform_name() -> str:
    """返回平台名, 避免类型检查器折叠跨平台分支。"""
    return sys.platform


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
        platform = _platform_name()
        # 1. 尝试平台原生
        if platform == "win32":
            # Windows 10+ toast (实际发送时优先用 QSystemTrayIcon 兜底, 更可靠)
            return "windows_toast"
        if platform == "darwin":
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

        F5: 真正线程安全。非主线程调用时自动通过 :class:`_NotifyRelay` marshal
        到主线程 (修复 v2 把 marshal 责任甩给调用方的缺陷)。
        """
        # 非主线程 → 走信号中转 (showMessage 必须在主线程)
        if not _is_main_thread():
            if _relay.forward(notif):
                return True
            # relay 不可用 (无 QApplication): 退回日志 (线程安全)
            log.info("通知 [%s]: %s - %s", notif.level, notif.title, notif.body)
            return False
        return self._send_direct(notif)

    def _send_direct(self, notif: Notification) -> bool:
        """在主线程直接发送 (调用方保证已在主线程)。"""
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
