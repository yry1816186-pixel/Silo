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
from silo.scheduler.engine import Scheduler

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
        app.setApplicationVersion("1.0.0a0")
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


def run_app(settings: SiloSettings | None = None) -> int:
    """启动完整应用 (UI + 调度器)。

    Args:
        settings: 配置。None 加载默认。

    Returns:
        Qt 退出码。
    """
    from silo.ui.main_window import MainWindow

    app = create_app()
    components = assemble_components(settings)
    scheduler: Scheduler = components["scheduler"]
    repo: Repository = components["repo"]

    # 创建主窗口
    window = MainWindow(
        repo=repo,
        scheduler=scheduler,
        initial_theme=components["settings"].ui.theme,
    )

    # 连接: 刷新请求 -> 调度器
    def _do_refresh() -> None:
        import threading

        def _run() -> None:
            scheduler.refresh()

        threading.Thread(target=_run, daemon=True).start()

    window.refresh_requested.connect(_do_refresh)

    # 连接: 调度器刷新完成 -> 更新 UI
    scheduler.on_refreshed = window.on_refresh_finished

    # 连接: 待办操作 -> feedback
    def _handle_todo_action(todo_id: int, action: str) -> None:
        from silo.core.feedback import record_todo_dismiss_by_id, record_todo_done_by_id

        if action == "done":
            record_todo_done_by_id(repo, todo_id)
        elif action == "dismiss":
            record_todo_dismiss_by_id(repo, todo_id)
        elif action == "view":
            log.info("查看原文: todo #%d (Phase 5 待实现 context viewer)", todo_id)
        get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, action=action)

    window.todo_action.connect(_handle_todo_action)

    # 启动调度器
    scheduler.start(run_immediately=True)

    # 显示窗口
    window.show()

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
