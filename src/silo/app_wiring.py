"""应用信号/集成装配 — 从 :mod:`silo.app` 拆出的接线逻辑。

``run_app`` 原本 321 行, 是一个巨型编排函数, 混了启动序列 + 组件装配 + 一堆
内联信号处理器闭包 (刷新/待办操作/文件操作/单实例 IPC/托盘通知/提醒服务)。
本模块把后两类 (信号接线 + 可选集成) 拆成独立函数, 让 run_app 只剩"启动序列",
接线逻辑也能被单独测试。

每个函数都接受已构造好的对象 (window/scheduler/repo/components), 不构造任何东西,
职责单一: 把信号连到槽, 或把可选集成 (托盘/提醒/单实例) 挂上去。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from silo.scheduler.engine import RefreshResult, Scheduler

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

    from silo.core.repository import Repository
    from silo.ui.main_window import MainWindow

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 刷新接线
# ---------------------------------------------------------------------------


def wire_refresh(window: MainWindow, scheduler: Scheduler) -> None:
    """连接: 主窗口刷新请求 -> 调度器后台刷新 (不阻塞 UI)。

    用 threading 而非 QThread: Scheduler.refresh 内部已自带锁与状态, 不需要
    Qt worker 的取消/进度特性。
    """
    import threading

    def _do_refresh() -> None:
        def _run() -> None:
            scheduler.refresh()

        threading.Thread(target=_run, name="silo-manual-refresh", daemon=True).start()

    window.refresh_requested.connect(_do_refresh)
    # 关键 (修复 v1 头号崩溃): 用 MainWindow 暴露的线程安全 relay, 调度器后台
    # 线程调用 refresh_callback 时通过 Qt 信号自动 marshal 到主线程。
    scheduler.on_refreshed = window.refresh_callback


# ---------------------------------------------------------------------------
# 待办操作 / 文件操作
# ---------------------------------------------------------------------------


def handle_todo_action(
    repo: Repository,
    todo_id: int,
    action: str,
    *,
    window: MainWindow,
    components: dict[str, Any],
) -> None:
    """主窗口 todo_action 信号的处理槽: done/dismiss/copy/postpone/view。"""
    from silo.core.events import EventType, get_event_bus
    from silo.core.feedback import record_todo_dismiss_by_id, record_todo_done_by_id

    if action == "done":
        record_todo_done_by_id(repo, todo_id)
    elif action == "dismiss":
        record_todo_dismiss_by_id(repo, todo_id)
    elif action == "copy":
        # v3: 复制标题到剪贴板
        todo = repo.get_todo(todo_id)
        if todo is not None:
            try:
                from PySide6.QtGui import QGuiApplication

                QGuiApplication.clipboard().setText(todo.title)
            except Exception:
                log.debug("复制到剪贴板失败", exc_info=True)
    elif action.startswith("postpone:"):
        # v3: 推迟 N 小时, 通过 repo.update_todo_due 落库
        try:
            hours = int(action.split(":", 1)[1])
        except (ValueError, IndexError):
            hours = 1
        todo = repo.get_todo(todo_id)
        if todo is not None:
            import time as _time

            base = todo.due_at or _time.time()
            try:
                repo.update_todo_due(todo_id, base + hours * 3600)
            except Exception:
                log.debug("推迟待办失败", exc_info=True)
    elif action == "view":
        # R4 实现: 打开上下文查看器
        todo = repo.get_todo(todo_id)
        if todo is not None:
            try:
                from silo.ui.dialogs.context_viewer import ContextViewerDialog

                dlg = ContextViewerDialog(
                    todo=todo,
                    data_sources=components["data_sources"],
                    parent=window,
                )
                dlg.exec()
            except Exception:
                log.exception("打开上下文查看器失败")
        else:
            log.warning("查看原文: todo #%d 不存在", todo_id)
    get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, action=action)


def handle_file_action(repo: Repository, file_id: int, action: str) -> None:
    """主窗口 file_action 信号的处理槽: handled/dismissed。"""
    from silo.core.models import FileStatus

    status = {
        "handled": FileStatus.HANDLED,
        "dismissed": FileStatus.DISMISSED,
    }.get(action)
    if status is None:
        log.warning("未知文件操作: file=%s action=%s", file_id, action)
        return
    try:
        repo.set_file_status(file_id, status)
    except Exception:
        log.exception("更新文件状态失败: file=%s action=%s", file_id, action)


# ---------------------------------------------------------------------------
# 单实例 IPC
# ---------------------------------------------------------------------------


def setup_single_instance(
    app: QApplication,
    components: dict[str, Any],
    *,
    window: MainWindow,
    scheduler: Scheduler,
) -> None:
    """注册单实例 IPC 服务端 (REFRESH/STATUS/QUIT/SHOW)。

    修复 v1: serve() 从未被调用导致 cmd_refresh 永远失败。
    """
    from silo.core.models import TodoStatus

    repo: Repository = components["repo"]
    try:
        from silo.platform.single_instance import SingleInstance

        si = SingleInstance(port=components["settings"].single_instance_port)
        if not si.acquire():
            # acquire 失败理论上不该发生 (cmd_run 入口已检查), 只记日志不阻塞。
            return

        def _ipc_refresh() -> RefreshResult:
            return scheduler.refresh()

        def _ipc_status() -> dict[str, object]:
            return {
                "todos_open": repo.count_todos(status=TodoStatus.OPEN),
                "running": scheduler.is_running(),
            }

        def _ipc_show() -> None:
            window.show()
            window.raise_()
            window.activateWindow()

        si.serve(
            commands={
                "REFRESH": _ipc_refresh,
                "STATUS": _ipc_status,
                "QUIT": app.quit,
                "SHOW": _ipc_show,
            }
        )
        app.setProperty("_single_instance", si)
    except Exception:
        log.exception("单实例 IPC 启动失败, 跳过 (不影响主功能)")


# ---------------------------------------------------------------------------
# 系统托盘 + 通知 + badge
# ---------------------------------------------------------------------------


def setup_tray_and_notifications(
    app: QApplication,
    window: MainWindow,
    scheduler: Scheduler,
    components: dict[str, Any],
) -> bool:
    """装配系统托盘 + 原生通知 + badge 联动。托盘不可用时返回 False。"""
    from silo.core.models import TodoStatus

    repo: Repository = components["repo"]
    try:
        from silo.platform.notifications import get_notifier, notify
        from silo.platform.tray import TrayController

        tray = TrayController(app=app, palette=window.palette)
        if not tray.start():
            return False
        # 托盘信号 -> 主窗口动作
        tray.show_window_requested.connect(window.show)
        tray.refresh_requested.connect(window.refresh_requested.emit)
        tray.quit_requested.connect(app.quit)
        # 初始 badge
        tray.update_badge(repo.count_todos(status=TodoStatus.OPEN))
        app.setProperty("_tray", tray)
        get_notifier(tray=tray.tray_icon)

        # 调度器刷新完成时更新 badge + 新待办通知
        def _update_tray_and_notify(result: RefreshResult) -> None:
            open_count = repo.count_todos(status=TodoStatus.OPEN)  # G8: 不截断到 999
            tray.update_badge(open_count)
            if result.todos_added > 0:
                notify(f"✨ 新增 {result.todos_added} 个待办", "点击查看", level="info")

        def _refresh_badge_only(**_kwargs: object) -> None:
            """G2: todo 状态变更时即时刷新 badge (不等 60min 调度 tick)。"""
            try:
                tray.update_badge(repo.count_todos(status=TodoStatus.OPEN))
            except Exception:
                log.debug("badge 即时刷新失败", exc_info=True)

        # G2: 订阅 TODOS_UPDATED (用户标记 DONE/DISMISSED 后 badge 立即变)
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().subscribe(EventType.TODOS_UPDATED, _refresh_badge_only)
        except Exception:
            log.debug("TODOS_UPDATED 订阅失败", exc_info=True)

        # window.refresh_callback 已 marshal 到主线程, 这里叠一层 badge 更新 (仍主线程)
        original_callback = window.refresh_callback

        def _combined_callback(result: RefreshResult) -> None:
            original_callback(result)
            _update_tray_and_notify(result)

        scheduler.on_refreshed = _combined_callback

        # 关闭窗口默认最小化到托盘 (而非退出)
        window._minimize_to_tray_on_close = True  # type: ignore[attr-defined]  # noqa: SLF001
        return True
    except Exception:
        log.exception("托盘/通知启动失败 (不影响主功能)")
        return False


# ---------------------------------------------------------------------------
# 提醒服务 (定时扫描 due_at, 发通知)
# ---------------------------------------------------------------------------


def setup_reminder_service(app: QApplication, repo: Repository, components: dict[str, Any]) -> None:
    """启动提醒服务 (定时扫描 due_at 到期的待办并发原生通知)。"""
    try:
        from PySide6.QtCore import QTimer

        from silo.core.reminder import ReminderConfig, ReminderService
        from silo.platform.notifications import notify as _notify_fn

        # F6: 从 UIConfig 读免打扰时段
        ui_cfg = components["settings"].ui
        reminder_cfg = ReminderConfig(
            quiet_hours=ui_cfg.quiet_hours,
            quiet_hours_allow_urgent=ui_cfg.quiet_hours_allow_urgent,
        )

        def _notify_reminder(title: str, body: str) -> None:
            _notify_fn(title, body, level="warning")

        reminder_svc = ReminderService(repo=repo, notify_fn=_notify_reminder, config=reminder_cfg)
        reminder_timer = QTimer()
        reminder_timer.timeout.connect(reminder_svc.scan_once)
        reminder_timer.start(reminder_svc._config.scan_interval_seconds * 1000)  # noqa: SLF001
        app.setProperty("_reminder_timer", reminder_timer)
        # 启动后 5 秒先扫一次
        QTimer.singleShot(5000, reminder_svc.scan_once)
    except Exception:
        log.exception("提醒服务启动失败 (不影响主功能)")


# ---------------------------------------------------------------------------
# 退出清理
# ---------------------------------------------------------------------------


def setup_quit_handler(app: QApplication, components: dict[str, Any]) -> None:
    """退出时按配置关闭微信 (默认不关, 避免误关用户正在用的微信)。"""
    settings = components["settings"]

    def _on_quit_close_wechat() -> None:
        if not settings.wechat_companion.close_wechat_with_silo:
            return
        try:
            from silo.platform.companion import close_wechat

            close_wechat()
        except Exception:
            log.debug("退出时关闭微信失败", exc_info=True)

    app.aboutToQuit.connect(_on_quit_close_wechat)


__all__ = [
    "handle_file_action",
    "handle_todo_action",
    "setup_quit_handler",
    "setup_reminder_service",
    "setup_single_instance",
    "setup_tray_and_notifications",
    "wire_refresh",
]
