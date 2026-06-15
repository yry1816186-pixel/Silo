"""主窗口 (替代原项目 tkinter widget)。

PySide6 实现:
- 卡片式待办列表 (可滚动)
- 待处理文件区
- 今日会话列表
- 顶部工具栏 (刷新 / 主题切换 / 设置 / 关闭)
- 系统托盘集成

线程模型 (v2 修复):
    UI 严格只在主线程操作。后台线程 (如调度器) **绝不**直接调用 widget 方法。
    旧版直接把 ``scheduler.on_refreshed = window.on_refresh_finished`` 连起来,
    导致调度器线程跨线程改 QLayout/QLabel, 引发随机 Qt 崩溃
    (``QObject::setParent`` 断言 / 堆损坏)。

    v2 通过一个 ``QSignalRelay`` 中转对象暴露 ``Signal``,
    调度器线程调用 ``relay.forward(result)`` (普通 Python 方法),
    Qt 自动以 :class:`Qt.ConnectionType.QueuedConnection` 跨线程
    把投递 marshal 回主线程, 在主线程触发 ``relayed`` 信号,
    再由 ``MainWindow`` 在主线程槽里更新 UI。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from silo.core.config import ThemeName
from silo.core.repository import Repository
from silo.scheduler.engine import RefreshResult, Scheduler
from silo.ui.themes.manager import Palette, generate_qss, get_palette, next_theme
from silo.ui.widgets.todo_card import TodoCard

log = logging.getLogger(__name__)


class _SignalRelay(QObject):
    """跨线程信号中转器。

    后台线程调用 :meth:`forward` (普通方法, 可在任意线程调用),
    Qt 自动把信号投递 marshal 到 ``_SignalRelay`` 所在线程 (必须是主线程),
    在主线程发射 :attr:`relayed`。

    这是修复 v1 "调度器线程直接改 widget" 崩溃的标准 Qt 做法。
    """

    relayed = Signal(object)  # 携带 RefreshResult

    def forward(self, result: RefreshResult) -> None:
        """从任意线程调用, 自动 marshal 到主线程。"""
        self.relayed.emit(result)


class MainWindow(QMainWindow):
    """主窗口。

    Signals:
        theme_changed(theme): 主题切换
        refresh_requested(): 用户请求刷新
        todo_action(todo_id, action): 待办操作 (done/dismiss/view)
    """

    theme_changed = Signal(str)
    refresh_requested = Signal()
    todo_action = Signal(int, str)

    def __init__(
        self,
        repo: Repository,
        scheduler: Scheduler,
        *,
        initial_theme: ThemeName | str = ThemeName.MIDNIGHT,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.scheduler = scheduler
        self.theme_name = ThemeName(str(initial_theme))
        self.palette: Palette = get_palette(self.theme_name)

        self.setWindowTitle("思路 Silo")
        self.setMinimumSize(380, 580)
        self.setMaximumWidth(520)

        self._todo_cards: list[TodoCard] = []
        # 启动后居中到主屏幕 (避免窗口跑到屏外/断开的显示器上看不见)
        self._center_on_screen()
        # 跨线程信号中转 (在主线程构造, 后台线程通过它 forward)
        self._refresh_relay = _SignalRelay()
        self._refresh_relay.relayed.connect(self._on_refresh_finished_main)
        # F4: 状态消息停留截止时间戳 (monotonic); 倒计时定时器在它之前不覆盖状态文案
        self._status_until: float = 0.0
        self._build_ui()
        self._apply_theme()
        self._refresh_display()

        # 定时刷新 UI (每 30 秒重渲染)
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._refresh_display)
        self._ui_timer.start(30000)

        # 倒计时定时器 (每秒)
        self._cd_timer = QTimer(self)
        self._cd_timer.timeout.connect(self._update_countdown)
        self._cd_timer.start(1000)

    def _center_on_screen(self) -> None:
        """把窗口居中到鼠标所在屏幕 (避免窗口跑到屏外/断开的副屏上)。

        修复"界面不显示": Qt 默认在 (0,0) 或上次位置创建窗口, 多显示器/缩放变化
        时可能落在不可见区域。这里主动定位到光标所在屏幕的可见中心。
        """
        try:
            from PySide6.QtGui import QCursor, QGuiApplication

            screens = QGuiApplication.screens()
            if not screens:
                return
            cursor = QCursor.pos()
            # 找光标所在的屏幕 (用户当前看着的那块)
            target = None
            for sc in screens:
                if sc.geometry().contains(cursor):
                    target = sc
                    break
            if target is None:
                target = QGuiApplication.primaryScreen()
            # availableGeometry = 去掉任务栏的可视区
            avail = target.availableGeometry()
            x = avail.x() + (avail.width() - self.width()) // 2
            y = avail.y() + (avail.height() - self.height()) // 2
            self.move(max(avail.x(), x), max(avail.y(), y))
            log.debug("窗口定位到屏幕 %s: (%d,%d)", target.name(), x, y)
        except Exception:
            log.debug("屏幕居中失败 (非致命)", exc_info=True)

    def bring_to_front(self) -> None:
        """把窗口提到最前并激活 (供托盘双击 / 单实例 SHOW 调用)。"""
        self.show()
        self.setWindowState(
            self.windowState() & ~Qt.WindowState.WindowMinimized
            if hasattr(Qt, "WindowMinimized")
            else self.windowState()
        )
        self.raise_()
        self.activateWindow()

    @property
    def refresh_callback(self) -> Callable[[RefreshResult], None]:
        """供调度器后台线程安全调用的刷新完成回调。

        返回一个普通可调用对象, 内部用 Qt 信号 marshal 回主线程。
        用法::

            scheduler.on_refreshed = window.refresh_callback
        """
        return self._refresh_relay.forward

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # 顶部工具栏
        layout.addWidget(self._build_header())

        # 滚动内容区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(6)
        self._content_layout.addStretch()  # 底部弹簧

        scroll.setWidget(self._content)
        layout.addWidget(scroll, 1)

    def _build_header(self) -> QWidget:
        header = QFrame()
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("🛡 思路 Silo")
        title.setObjectName("title")
        h_layout.addWidget(title)
        h_layout.addStretch()

        # 倒计时
        self._cd_label = QLabel("⏱")
        self._cd_label.setObjectName("dim")
        h_layout.addWidget(self._cd_label)

        # 主题切换
        theme_btn = QPushButton("🎨")
        theme_btn.setFixedWidth(32)
        theme_btn.setToolTip("切换主题")
        theme_btn.clicked.connect(self._cycle_theme)
        h_layout.addWidget(theme_btn)

        # 刷新
        refresh_btn = QPushButton("🔄")
        refresh_btn.setFixedWidth(32)
        refresh_btn.setToolTip("立即刷新")
        refresh_btn.clicked.connect(self._on_refresh_clicked)
        h_layout.addWidget(refresh_btn)

        # 设置 (R4 新增)
        settings_btn = QPushButton("⚙️")
        settings_btn.setFixedWidth(32)
        settings_btn.setToolTip("设置")
        settings_btn.setAccessibleName("设置按钮")
        settings_btn.clicked.connect(self._open_settings)
        h_layout.addWidget(settings_btn)

        return header

    def _open_settings(self) -> None:
        """打开设置对话框 (R4 新增)。"""
        try:
            from silo.core.config import load_settings, save_settings
            from silo.ui.dialogs.settings import SettingsDialog

            settings = load_settings()
            dlg = SettingsDialog(settings=settings, parent=self)
            if dlg.exec() == SettingsDialog.DialogCode.Accepted:
                new_settings = dlg.get_settings()
                if new_settings is not None:
                    save_settings(new_settings)
                    log.info("配置已保存")
                    # F4: 热重载 —— 通知事件总线, 让调度器/分析器等订阅者即时生效
                    try:
                        from silo.core.events import EventType, get_event_bus

                        get_event_bus().publish(EventType.CONFIG_CHANGED, source="settings_dialog")
                    except Exception:
                        log.debug("CONFIG_CHANGED 事件发布失败", exc_info=True)
                    # 即时应用可热重载项: 主题
                    self.theme_name = ThemeName(str(new_settings.ui.theme))
                    self.palette = get_palette(self.theme_name)
                    self._apply_theme()
                    self._refresh_display()
                    from PySide6.QtWidgets import QMessageBox

                    QMessageBox.information(
                        self,
                        "设置已保存",
                        "配置已保存并即时生效。"
                        "(LLM provider / 数据源变更如未立即生效, 请重启 Silo。)",
                    )
        except Exception:
            log.exception("打开设置对话框失败")

    def _apply_theme(self) -> None:
        """应用当前主题的 QSS。"""
        self.setStyleSheet(generate_qss(self.palette))

    def _cycle_theme(self) -> None:
        """切换到下一个主题。"""
        self.theme_name = next_theme(self.theme_name)
        self.palette = get_palette(self.theme_name)
        self._apply_theme()
        self._refresh_display()
        self.theme_changed.emit(self.theme_name.value)
        log.info("切换主题: %s", self.theme_name.value)

    def _on_refresh_clicked(self) -> None:
        """用户点击刷新按钮。"""
        self._cd_label.setText("刷新中…")
        self.refresh_requested.emit()

    def _update_countdown(self) -> None:
        """更新倒计时显示 (F4: 状态消息停留期间不覆盖)。"""
        import time

        # F4: 若状态消息 (如 "+N 待办 / ✓ 已刷新") 还在停留窗口内, 不覆盖
        if self._status_until and time.monotonic() < self._status_until:
            return
        self._status_until = 0.0
        cd = self.scheduler.format_countdown()
        self._cd_label.setText(f"⏱ {cd}")

    def _refresh_display(self) -> None:
        """重新渲染内容区 (主线程)。

        包裹 try/except: 任何一张卡的渲染异常都不应让 30s 定时器槽崩溃
        (崩溃会破坏 Qt 的定时器链)。
        """
        try:
            self._refresh_display_impl()
        except Exception:
            log.exception("刷新显示失败, 跳过本轮 (UI 保持上一帧)")

    def _refresh_display_impl(self) -> None:
        """实际重渲染逻辑。"""
        # 清空旧卡片
        while self._content_layout.count() > 1:  # 保留底部 stretch
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._todo_cards.clear()

        # 待办区
        from silo.core.models import TodoStatus

        todos = self.repo.list_todos(status=(TodoStatus.OPEN,), limit=50)
        # 防御: source_msg_ts 可能为 None/0, 排序时用 0 兜底
        todos.sort(key=lambda t: (t.priority, -(t.source_msg_ts or 0)))

        if todos:
            section = QLabel(f"✓ 待办任务 ({len(todos)})")
            section.setObjectName("section")
            self._content_layout.insertWidget(self._content_layout.count() - 1, section)

            for td in todos[:20]:
                card = TodoCard(td, self.palette)
                card.done_clicked.connect(lambda tid: self.todo_action.emit(tid, "done"))
                card.dismiss_clicked.connect(lambda tid: self.todo_action.emit(tid, "dismiss"))
                card.view_context_clicked.connect(lambda tid: self.todo_action.emit(tid, "view"))
                self._todo_cards.append(card)
                self._content_layout.insertWidget(self._content_layout.count() - 1, card)

        # 待处理文件区
        files = self.repo.list_pending_files(limit=20)
        if files:
            f_section = QLabel(f"📎 待处理文件 ({len(files)})")
            f_section.setObjectName("section")
            self._content_layout.insertWidget(self._content_layout.count() - 1, f_section)
            for f in files[:8]:
                label = QLabel(f"📄 {f.file_name[:30]}")
                label.setObjectName("dim")
                self._content_layout.insertWidget(self._content_layout.count() - 1, label)

        # 今日会话区
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        sessions = self.repo.sessions_since(today_start)
        if sessions:
            by_wxid: dict[str, object] = {}
            for s in sessions:
                wid = s.source_wxid
                if wid not in by_wxid or s.window_end > getattr(by_wxid[wid], "window_end", 0):  # type: ignore[arg-type]
                    by_wxid[wid] = s
            sorted_sessions = sorted(
                by_wxid.values(),
                key=lambda s: getattr(s, "window_end", 0),
                reverse=True,  # type: ignore[arg-type]
            )
            s_section = QLabel(f"📨 今日会话 ({len(sorted_sessions)})")
            s_section.setObjectName("section")
            self._content_layout.insertWidget(self._content_layout.count() - 1, s_section)
            for s in sorted_sessions[:10]:
                icon = "👥" if getattr(s, "is_group", False) else "💬"
                name = getattr(s, "source_chat", "") or getattr(s, "source_wxid", "")
                if len(name) > 16:
                    name = name[:16] + "…"
                label = QLabel(f"{icon} {name} · {getattr(s, 'msg_count', 0)}条")
                label.setObjectName("dim")
                self._content_layout.insertWidget(self._content_layout.count() - 1, label)

        # 空状态
        if not todos and not files and not sessions:
            empty = QLabel("✨ 暂无待办, 享受清静~")
            empty.setObjectName("dim")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._content_layout.insertWidget(self._content_layout.count() - 1, empty)

    def _on_refresh_finished_main(self, result: RefreshResult) -> None:
        """主线程槽: 由 ``_refresh_relay.relayed`` 信号触发。

        旧版 ``on_refresh_finished`` 被调度器后台线程直接调用, 会跨线程改 widget
        导致 Qt 崩溃; v2 改为通过 :class:`_SignalRelay` marshal 到主线程。
        """
        self._refresh_display()
        # 重置 "刷新中…" 提示; 即便没有新增也恢复正常倒计时显示
        if result.todos_added > 0:
            self._cd_label.setText(f"+{result.todos_added} 待办")
        elif result.error:
            self._cd_label.setText("⚠ 刷新失败")
        else:
            self._cd_label.setText("✓ 已刷新")
        # F4: 真正让提示停留 2s (原代码只写注释没实现, _update_countdown 每秒覆盖)
        import time

        self._status_until = time.monotonic() + 2.0

    # 兼容旧调用方: 仍保留公开方法名, 但内部走 relay
    def on_refresh_finished(self, result: RefreshResult) -> None:
        """线程安全的刷新完成入口 (任意线程可调用)。"""
        self._refresh_relay.forward(result)

    def closeEvent(self, event: object) -> None:  # noqa: N802
        """关闭事件 (支持最小化到托盘)。

        F4: 最小化到托盘现在同时尊重:
        1. 外层显式设置的 ``_minimize_to_tray_on_close`` (app.py 在有托盘时设)
        2. 配置项 ``ui.minimize_to_tray`` (用户在设置里勾选)
        任一为真且有关闭事件即隐藏到托盘。
        """
        minimize = getattr(self, "_minimize_to_tray_on_close", False)
        if not minimize:
            # 从配置读 (兜底: 用户开了 minimize_to_tray 即使没托盘也隐藏而非退出)
            try:
                from silo.core.config import load_settings

                minimize = load_settings().ui.minimize_to_tray
            except Exception:
                log.debug("读取 minimize_to_tray 配置失败", exc_info=True)
        if minimize:
            from PySide6.QtGui import QCloseEvent

            if isinstance(event, QCloseEvent):
                event.ignore()  # 阻止真正关闭
                self.hide()
                log.info("窗口已最小化到托盘")
                return
        super().closeEvent(event)  # type: ignore[arg-type]


__all__ = ["MainWindow"]
