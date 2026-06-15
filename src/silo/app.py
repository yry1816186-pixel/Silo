"""QApplication 装配根 (整合所有组件)。

创建 QApplication, 装配 MainWindow + Scheduler + Tray,
启动事件循环。

用法::

    from silo.app import run_app
    run_app(settings)
"""

from __future__ import annotations

import logging
import sys
from typing import Any

from silo.core.config import SiloSettings, load_settings
from silo.core.events import EventType, get_event_bus
from silo.core.repository import Repository
from silo.datasources.registry import load_builtin_backends, registry
from silo.llm.analyzer import Analyzer
from silo.llm.provider import create_provider
from silo.platform.paths import db_path
from silo.scheduler.engine import RefreshResult, Scheduler

log = logging.getLogger(__name__)


def create_app() -> Any:
    """创建并配置 QApplication。

    Returns:
        :class:`QApplication` 实例。
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
        app.setApplicationName("思路 Silo")
        app.setApplicationVersion("3.0.0")
        app.setOrganizationName("Silo")
    return app


def assemble_components(
    settings: SiloSettings | None = None,
) -> dict[str, Any]:
    """装配所有组件 (不含 UI)。

    Args:
        settings: 配置。None 加载默认。

    Returns:
        包含 ``settings``, ``repo``, ``data_sources``, ``analyzer``,
        ``scheduler`` 的字典。
    """
    settings = settings or load_settings()

    # 数据库
    repo = Repository(db_path())

    # 数据源
    load_builtin_backends()
    data_sources = []
    for entry in settings.datasources:
        if not entry.enabled:
            continue
        cls = registry.get(entry.backend)
        if cls is None:
            log.warning("未知数据源后端: %s", entry.backend)
            continue
        # 合并 entry 的额外字段为 config dict
        config = {
            k: v
            for k, v in entry.__dict__.items()
            if k not in {"backend", "enabled", "display_name"}
        }
        ds = cls(config)
        data_sources.append(ds)

    # 分析器
    analyzer = Analyzer(
        settings.llm,
        provider=create_provider(settings.llm),
        chat_threshold=settings.analysis.chat_analyze_threshold,
        msg_threshold=settings.analysis.msg_analyze_threshold,
        language=settings.language,
    )

    # 调度器
    scheduler = Scheduler(
        settings=settings,
        repo=repo,
        data_sources=data_sources,
        analyzer=analyzer,
    )

    return {
        "settings": settings,
        "repo": repo,
        "data_sources": data_sources,
        "analyzer": analyzer,
        "scheduler": scheduler,
    }


def _maybe_show_wizard(settings: SiloSettings, *, app: Any) -> None:
    """G3: 首次运行时弹出引导向导。

    触发条件: ``settings.first_run`` 为 True (新用户)。
    向导完成后写回 settings.first_run = False, 之后不再弹。
    失败不致命 (无 PySide6 / 向导异常都不影响主窗口)。
    """
    if not getattr(settings, "first_run", False):
        return
    try:
        from PySide6.QtCore import QTimer

        from silo.core.config import save_settings
        from silo.ui.dialogs.wizard import OnboardingWizard

        def _show() -> None:
            try:
                wiz = OnboardingWizard()
                if wiz.exec() == OnboardingWizard.DialogCode.Accepted:
                    new_settings = wiz.build_settings()
                    if new_settings is not None:
                        new_settings.first_run = False
                        save_settings(new_settings)
                        log.info("向导完成, 已保存配置")
                    else:
                        # 即使用户取消也标记 first_run=False 避免反复弹
                        settings.first_run = False
                        save_settings(settings)
                else:
                    settings.first_run = False
                    save_settings(settings)
            except Exception:
                log.exception("向导显示失败 (不影响主窗口)")

        # 延迟 800ms 弹出, 让主窗口先渲染
        QTimer.singleShot(800, _show)
    except Exception:
        log.debug("首次运行向导装配失败", exc_info=True)


def run_app(settings: SiloSettings | None = None) -> int:
    """启动完整应用 (UI + 调度器)。

    Args:
        settings: 配置。None 加载默认。

    Returns:
        Qt 退出码。
    """
    from silo.ui.main_window import MainWindow

    app = create_app()

    # R5: 安装全局崩溃处理器 (未处理异常 → 写本地 crash log + 弹对话框)
    try:
        from silo.platform.crash_reporter import install_crash_handler

        install_crash_handler()
    except Exception:
        log.debug("崩溃处理器安装失败 (非致命)", exc_info=True)

    components = assemble_components(settings)
    scheduler: Scheduler = components["scheduler"]
    repo: Repository = components["repo"]

    # F2: 微信 ↔ Silo 联动启动 (Silo 启动时按配置拉起微信 + 微信退出监控)
    try:
        from silo.platform.companion import apply_companion_config

        apply_companion_config(components["settings"].wechat_companion)
    except Exception:
        log.debug("联动启动装配失败 (非致命)", exc_info=True)

    # 创建主窗口
    window = MainWindow(
        repo=repo,
        scheduler=scheduler,
        initial_theme=components["settings"].ui.theme,
    )

    # 连接: 刷新请求 -> 调度器 (在后台线程跑, 避免 LLM 阻塞 UI)
    # 用 threading 而非 QThread 是因为 Scheduler.refresh 内部已自带锁与状态,
    # 不需要 Qt worker 的取消/进度特性 (那是 R2/R4 才做的事)
    def _do_refresh() -> None:
        import threading

        def _run() -> None:
            scheduler.refresh()

        threading.Thread(target=_run, name="silo-manual-refresh", daemon=True).start()

    window.refresh_requested.connect(_do_refresh)

    # 连接: 调度器刷新完成 -> 更新 UI
    # 关键 (修复 v1 头号崩溃): 用 MainWindow 暴露的线程安全 relay,
    # 调度器后台线程调用 ``refresh_callback`` 时会通过 Qt 信号自动 marshal
    # 到主线程, 不再跨线程操作 widget。
    scheduler.on_refreshed = window.refresh_callback

    # 连接: 待办操作 -> feedback
    def _handle_todo_action(todo_id: int, action: str) -> None:
        from silo.core.feedback import record_todo_dismiss_by_id, record_todo_done_by_id

        if action == "done":
            record_todo_done_by_id(repo, todo_id)
        elif action == "dismiss":
            record_todo_dismiss_by_id(repo, todo_id)
        elif action == "view":
            # R4 实现: 打开上下文查看器
            todo = repo.get_todo(todo_id)
            if todo is not None:
                try:
                    from silo.ui.dialogs.context_viewer import ContextViewerDialog

                    dlg = ContextViewerDialog(
                        todo=todo, data_sources=components["data_sources"], parent=window
                    )
                    dlg.exec()
                except Exception:
                    log.exception("打开上下文查看器失败")
            else:
                log.warning("查看原文: todo #%d 不存在", todo_id)
        get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, action=action)

    window.todo_action.connect(_handle_todo_action)

    # 启动调度器
    scheduler.start(run_immediately=True)

    # 注册单实例 IPC 服务端 (修复 v1: serve() 从未被调用导致 cmd_refresh 永远失败)
    try:
        from silo.platform.single_instance import SingleInstance

        si = SingleInstance(port=components["settings"].single_instance_port)
        if si.acquire():

            def _ipc_refresh() -> RefreshResult:
                return scheduler.refresh()

            def _ipc_status() -> dict[str, object]:
                return {
                    "todos_open": len(repo.list_todos(status=None, limit=1)),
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
            # 把 si 挂在 app 上, 避免 GC
            app.setProperty("_single_instance", si)  # type: ignore[attr-defined]
        # 如果 acquire 失败: 理论上不该发生 (cmd_run 入口已检查),
        # 这里只记日志, 不阻塞启动
    except Exception:
        log.exception("单实例 IPC 启动失败, 跳过 (不影响主功能)")

    # ---- R4: 系统托盘 + 原生通知 + 提醒服务 ----
    from silo.core.models import TodoStatus

    try:
        from silo.platform.notifications import get_notifier, notify
        from silo.platform.tray import TrayController

        tray = TrayController(app=app, palette=window.palette)
        if tray.start():
            # 托盘信号 -> 主窗口动作
            tray.show_window_requested.connect(window.show)
            tray.refresh_requested.connect(window.refresh_requested.emit)
            tray.quit_requested.connect(app.quit)
            # 初始 badge
            open_count = len(repo.list_todos(status=(TodoStatus.OPEN,), limit=999))
            tray.update_badge(open_count)
            app.setProperty("_tray", tray)  # type: ignore[attr-defined]
            get_notifier(tray=tray.tray_icon)

            # 调度器刷新完成时更新 badge + 新待办通知
            def _update_tray_and_notify(result: RefreshResult) -> None:
                open_count = repo.count_todos(status=TodoStatus.OPEN)  # G8: 不再截断到 999
                tray.update_badge(open_count)
                if result.todos_added > 0:
                    notify(
                        f"✨ 新增 {result.todos_added} 个待办",
                        "点击查看",
                        level="info",
                    )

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

            # 注意: window.refresh_callback 已经 marshal 到主线程,
            # 这里通过包装再叠一层 badge 更新 (仍在主线程)
            original_callback = window.refresh_callback

            def _combined_callback(result: RefreshResult) -> None:
                original_callback(result)
                _update_tray_and_notify(result)

            scheduler.on_refreshed = _combined_callback

            # 关闭窗口默认最小化到托盘 (而非退出)
            window._minimize_to_tray_on_close = True  # type: ignore[attr-defined]  # noqa: SLF001
    except Exception:
        log.exception("托盘/通知启动失败 (不影响主功能)")

    # ---- R4: 提醒服务 (定时扫描 due_at, 发通知) ----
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
        reminder_svc = ReminderService(repo=repo, notify_fn=_notify_fn, config=reminder_cfg)
        reminder_timer = QTimer()
        reminder_timer.timeout.connect(reminder_svc.scan_once)
        reminder_timer.start(reminder_svc._config.scan_interval_seconds * 1000)  # noqa: SLF001
        app.setProperty("_reminder_timer", reminder_timer)  # type: ignore[attr-defined]
        # 启动后 5 秒先扫一次
        QTimer.singleShot(5000, reminder_svc.scan_once)
    except Exception:
        log.exception("提醒服务启动失败 (不影响主功能)")

    # 显示窗口 (居中 + 提到最前, 确保 pythonw/多显示器下可见)
    window.bring_to_front()

    # G3: 首次运行自动弹引导向导 (原代码只在 silo init 才弹, 新用户直接看到空 UI)
    _maybe_show_wizard(components["settings"], app=app)

    # 1 秒后再确保一次置顶 (某些 WM 下 activateWindow 需要事件循环跑起来才生效)
    try:
        from PySide6.QtCore import QTimer

        def _ensure_visible() -> None:
            if not window.isVisible():
                window.show()
            window.raise_()
            window.activateWindow()

        QTimer.singleShot(1000, _ensure_visible)
    except Exception:
        pass

    log.info("思路 Silo 已启动")
    return int(app.exec())


def run_headless(settings: SiloSettings | None = None) -> int:
    """无界面模式 (仅调度器)。

    Args:
        settings: 配置。

    Returns:
        永不返回 (阻塞直到 Ctrl+C)。
    """
    import signal

    components = assemble_components(settings)
    scheduler: Scheduler = components["scheduler"]
    scheduler.start(run_immediately=True)

    log.info("无界面模式运行, Ctrl+C 退出")

    def _sigint(sig: int, frame: object) -> None:
        log.info("收到中断信号, 退出")
        scheduler.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, _sigint)
    # 永久阻塞 (signal.pause 在 Windows 不存在)
    import threading

    threading.Event().wait()
    return 0


__all__ = [
    "assemble_components",
    "create_app",
    "run_app",
    "run_headless",
]
