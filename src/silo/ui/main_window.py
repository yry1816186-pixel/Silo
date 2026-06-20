"""主窗口 (替代原项目 tkinter widget)。

PySide6 实现 (v3 设计):

信息架构
    ┌──────────────────────────────────────────────┐
    │  🛡 思路 Silo        ⏱ 倒计时   🎨🔄🤖⚙️   │  顶栏
    ├──────────────────────────────────────────────┤
    │  🔍 搜索...                  全部 ▾  排序 ▾  │  工具条
    ├──────────────────────────────────────────────┤
    │  [ 待办 ]  [ 文件 ]  [ 会话 ]                 │  Tab 导航
    ├──────────────────────────────────────────────┤
    │                                              │
    │  (滚动内容区 - 当前 Tab 的卡片列表)            │
    │                                              │
    ├──────────────────────────────────────────────┤
    │  ● 12 个待办 · 上次刷新 2 分钟前   [立即刷新]  │  状态栏
    └──────────────────────────────────────────────┘

线程模型 (v2 修复, v3 保留):
    UI 严格只在主线程操作。后台线程 (如调度器) **绝不**直接调用 widget 方法。
    通过 :class:`_SignalRelay` 中转对象暴露 ``Signal``,
    调度器线程调用 ``relay.forward(result)`` (普通 Python 方法),
    Qt 自动以 :class:`Qt.ConnectionType.QueuedConnection` 跨线程
    把投递 marshal 回主线程。
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTabBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from silo.core.config import ThemeName
from silo.core.models import Priority, TodoStatus
from silo.core.repository import Repository
from silo.scheduler.engine import RefreshResult, Scheduler
from silo.ui.themes.manager import TOKENS, Palette, generate_qss, get_palette, next_theme
from silo.ui.widgets.common import (
    EmptyState,
    SectionHeader,
    Skeleton,
    ToastHost,
)
from silo.ui.widgets.fmt import format_relative

# v4: SVG 图标按钮 (替代 emoji 按钮), 别名 IconButton
from silo.ui.widgets.icon import IconButton, IconLabel
from silo.ui.widgets.todo_card import TodoCard

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 跨线程信号中转
# ---------------------------------------------------------------------------


class _SignalRelay(QObject):
    """跨线程信号中转器。

    后台线程调用 :meth:`forward` (普通方法, 可在任意线程调用),
    Qt 自动把信号投递 marshal 到 ``_SignalRelay`` 所在线程 (必须是主线程)。
    """

    relayed = Signal(object)  # 携带 RefreshResult

    def forward(self, result: RefreshResult) -> None:
        """从任意线程调用, 自动 marshal 到主线程。"""
        self.relayed.emit(result)


class _ProgressRelay(QObject):
    """跨线程分析进度中转 (done, total) -> 主线程信号。"""

    progressed = Signal(int, int)

    def forward(self, done: int, total: int) -> None:
        self.progressed.emit(done, total)


class _DataUpdateRelay(QObject):
    """跨线程数据更新中转 -> 主线程刷新 UI。"""

    updated = Signal()

    def forward(self, **_payload: object) -> None:
        self.updated.emit()


class _StatusRelay(QObject):
    """跨线程状态栏文案中转。"""

    changed = Signal(str)
    wechat_launch_finished = Signal()

    def forward(self, message: str) -> None:
        self.changed.emit(message)

    def forward_wechat_launch_finished(self) -> None:
        self.wechat_launch_finished.emit()


# ---------------------------------------------------------------------------
# 主窗口
# ---------------------------------------------------------------------------


class _OfflineProbe(QThread):
    """后台探测微信是否在运行 (避免主线程阻塞)。

    Bug 修复: is_wechat_running_fast 内部用 psutil 枚举进程, 虽然单次很快,
    但仍可能在进程数极多时耗时几十 ms; 放到子线程可保证 UI 主线程零阻塞,
    即使 psutil 偶发慢也不影响交互。
    """

    finished_signal = Signal(bool)  # running: True/False

    def run(self) -> None:
        try:
            from silo.platform.companion import is_wechat_running_fast

            running = is_wechat_running_fast()
        except Exception:
            log.debug("后台微信状态探测异常", exc_info=True)
            running = False
        # Signal 发射是线程安全的, Qt 会队列到主线程
        self.finished_signal.emit(bool(running))


class _QuickAddDialog(QDialog):
    """快速新增待办对话框。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("新增待办")
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self._title = QLineEdit()
        self._title.setPlaceholderText("例如: 明天10点交报告")
        form.addRow("内容:", self._title)

        self._due = QLineEdit()
        self._due.setPlaceholderText("留空则从内容自动识别")
        form.addRow("截止:", self._due)

        self._priority = QComboBox()
        self._priority.addItem("自动", "")
        self._priority.addItem("高", "high")
        self._priority.addItem("中", "medium")
        self._priority.addItem("低", "low")
        form.addRow("优先级:", self._priority)

        self._detail = QTextEdit()
        self._detail.setPlaceholderText("补充说明")
        self._detail.setFixedHeight(84)
        form.addRow("说明:", self._detail)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def values(self) -> tuple[str, str, str, str]:
        return (
            self._title.text().strip(),
            self._detail.toPlainText().strip(),
            self._due.text().strip(),
            str(self._priority.currentData() or ""),
        )


class MainWindow(QMainWindow):
    """主窗口。

    Signals:
        theme_changed(theme): 主题切换
        refresh_requested(): 用户请求刷新
        todo_action(todo_id, action): 待办操作 (done/dismiss/view/copy/postpone)
    """

    theme_changed = Signal(str)
    refresh_requested = Signal()
    todo_action = Signal(int, str)
    file_action = Signal(int, str)

    # Tab 索引
    _TAB_TODO = 0
    _TAB_FILE = 1
    _TAB_SESSION = 2

    def __init__(
        self,
        repo: Repository,
        scheduler: Scheduler,
        *,
        initial_theme: ThemeName | str = ThemeName.MIDNIGHT,
        agent_engine: object | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo = repo
        self.scheduler = scheduler
        self._agent_engine = agent_engine
        self.theme_name = ThemeName(str(initial_theme))
        self.palette: Palette = get_palette(self.theme_name)

        self.setWindowTitle("思路 Silo")
        # v4: 移除 setMaximumWidth(640) 硬上限 (4K 屏窄成竖条); 改弹性尺寸
        self.setMinimumSize(440, 600)
        self.resize(520, 760)

        # 状态
        self._todo_cards: list[TodoCard] = []
        # Bug 修复: 微信离线状态 (灰显历史 + 顶部 banner)
        # None = 探测中 (首次结果未回); True = 离线; False = 在线
        self._wechat_offline: bool | None = None
        # 后台探测线程引用 (防止被 GC)
        self._offline_probe: _OfflineProbe | None = None
        self._status_until: float = 0.0
        self._status_message: str = ""
        self._last_refresh_ts: float = 0.0
        self._last_analysis: tuple[int, int] = (0, 0)
        self._last_result: RefreshResult | None = None
        self._is_refreshing = False
        self._wechat_launching = False
        # 筛选 / 搜索
        self._search_text: str = ""
        self._priority_filter: str = "all"  # all / high / medium / low
        self._sort_order: str = "priority"  # priority / time / due

        self._center_on_screen()

        # 跨线程信号中转
        self._refresh_relay = _SignalRelay()
        self._refresh_relay.relayed.connect(self._on_refresh_finished_main)
        self._progress_relay = _ProgressRelay()
        self._progress_relay.progressed.connect(self._on_analysis_progress)
        self._data_update_relay = _DataUpdateRelay()
        self._data_update_relay.updated.connect(self._on_data_changed)
        self._status_relay = _StatusRelay()
        self._status_relay.changed.connect(lambda msg: self._set_status(msg, sticky=3.0))
        self._status_relay.wechat_launch_finished.connect(self._on_wechat_launch_finished)

        # 订阅分析进度事件 (weak, 窗口销毁自动取消)
        try:
            from silo.core.events import EventType, get_event_bus

            bus = get_event_bus()
            bus.subscribe_weak(
                EventType.LLM_ANALYSIS_PROGRESS,
                self._progress_relay.forward,
                owner=self,
            )
            for event_type in (
                EventType.TODOS_ADDED,
                EventType.TODOS_UPDATED,
                EventType.FILES_ADDED,
                EventType.FILES_UPDATED,
                EventType.SESSIONS_ADDED,
            ):
                bus.subscribe_weak(event_type, self._data_update_relay.forward, owner=self)
        except Exception:
            log.debug("订阅 UI 数据事件失败", exc_info=True)

        self._build_ui()
        self._apply_theme()
        # Bug 修复: 订阅数据源健康事件 + 探测初始微信离线状态 (灰显历史)
        self._subscribe_offline_events()
        self._refresh_offline_state()
        self._refresh_display()

        # 定时刷新 UI (每 30 秒重渲染, 主要是为了更新相对时间)
        self._ui_timer = QTimer(self)
        self._ui_timer.timeout.connect(self._refresh_display)
        self._ui_timer.start(30000)

        # Bug 修复: 离线状态轮询 (每 15 秒触发一次后台探测; 探测在子线程跑,
        # 不阻塞主线程。用户手动开/关微信后 banner 会翻转, 不依赖 scheduler tick)
        self._offline_timer = QTimer(self)
        self._offline_timer.timeout.connect(self._on_offline_tick)
        self._offline_timer.start(15000)

        # 倒计时定时器 (每秒)
        self._cd_timer = QTimer(self)
        self._cd_timer.timeout.connect(self._update_countdown)
        self._cd_timer.start(1000)

        # Toast 宿主
        self._toast_host = ToastHost.for_window(self)

        self._install_shortcuts()

    # ==================================================================
    # Bug 修复: 微信离线探测 + UI 联动
    # ==================================================================

    def _subscribe_offline_events(self) -> None:
        """订阅数据源健康事件, 收到 wechat offline 时刷新离线状态。"""
        try:
            from silo.core.events import EventType, get_event_bus

            def _on_health(source_id: object = "", status: object = "", **_kw: object) -> None:
                if str(source_id) == "wechat":
                    self._set_offline(str(status) == "offline")

            get_event_bus().subscribe(EventType.DATASOURCE_HEALTH_CHANGED, _on_health)
        except Exception:
            log.debug("订阅 DATASOURCE_HEALTH_CHANGED 失败", exc_info=True)

    def _refresh_offline_state(self) -> None:
        """异步探测微信运行状态 (后台线程, 不阻塞主线程)。

        Bug 修复: 原实现直接在主线程调 is_wechat_running() (内部起 tasklist
        子进程, 阻塞数秒), 导致 UI 卡死。现在启动一个一次性 QThread 做检测,
        结果通过信号回到主线程更新状态。
        """
        # 已有探测在跑 → 不重复启动 (避免线程堆积)
        if self._offline_probe is not None and self._offline_probe.isRunning():
            return
        probe = _OfflineProbe(self)
        probe.finished_signal.connect(self._on_probe_result)
        self._offline_probe = probe
        probe.start()

    def _on_offline_tick(self) -> None:
        """轮询槽: 触发一次后台探测 (不阻塞主线程)。"""
        self._refresh_offline_state()

    def _on_probe_result(self, running: bool) -> None:
        """后台探测完成槽 (在主线程执行, Qt 信号保证)。"""
        self._set_offline(not running)

    def _set_offline(self, offline: bool) -> None:
        """更新离线状态, 变化时触发重渲染。"""
        if self._wechat_offline == offline:
            return
        self._wechat_offline = offline
        log.info("微信状态: %s", "离线 (灰显历史)" if offline else "在线")
        self._refresh_display()

    # ==================================================================
    # 窗口几何
    # ==================================================================

    def _center_on_screen(self) -> None:
        """把窗口居中到鼠标所在屏幕 (避免窗口跑到屏外/断开的副屏上)。"""
        try:
            from PySide6.QtGui import QCursor, QGuiApplication

            screens = QGuiApplication.screens()
            if not screens:
                return
            cursor = QCursor.pos()
            target = None
            for sc in screens:
                if sc.geometry().contains(cursor):
                    target = sc
                    break
            if target is None:
                target = QGuiApplication.primaryScreen()
            avail = target.availableGeometry()
            x = avail.x() + (avail.width() - self.width()) // 2
            y = avail.y() + (avail.height() - self.height()) // 2
            self.move(max(avail.x(), x), max(avail.y(), y))
        except Exception:
            log.debug("屏幕居中失败 (非致命)", exc_info=True)

    def bring_to_front(self) -> None:
        """把窗口提到最前并激活。"""
        self.show()
        self.setWindowState(
            self.windowState() & ~Qt.WindowState.WindowMinimized
            if hasattr(Qt, "WindowMinimized")
            else self.windowState()
        )
        self.raise_()
        self.activateWindow()

    # ==================================================================
    # 对外接口 (供 app.py 连接)
    # ==================================================================

    @property
    def refresh_callback(self) -> Callable[[RefreshResult], None]:
        """供调度器后台线程安全调用的刷新完成回调。"""
        return self._refresh_relay.forward

    def on_refresh_finished(self, result: RefreshResult) -> None:
        """线程安全的刷新完成入口 (任意线程可调用)。"""
        self._refresh_relay.forward(result)

    # ==================================================================
    # 构建 UI
    # ==================================================================

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_header())
        root.addWidget(self._build_overview())
        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_tab_bar())

        # 内容区 (三个 stack)
        self._stack = QStackedWidget()
        self._stack.setContentsMargins(0, 0, 0, 0)
        self._stack.addWidget(self._build_list_view())  # 待办
        self._stack.addWidget(self._build_list_view())  # 文件
        self._stack.addWidget(self._build_list_view())  # 会话
        self._stack.setCurrentIndex(self._TAB_TODO)
        root.addWidget(self._stack, 1)

        root.addWidget(self._build_status_bar())

    def _build_header(self) -> QWidget:
        """顶部标题栏 + 工具按钮。"""
        t = TOKENS
        header = QFrame()
        header.setObjectName("header")
        h = QHBoxLayout(header)
        h.setContentsMargins(t.sp_4, t.sp_3, t.sp_3, t.sp_2)
        h.setSpacing(t.sp_2)

        # v4: 品牌 logo 用 SVG 图标替代 emoji
        brand = IconLabel("brand", size=t.icon_md, palette=self.palette)
        h.addWidget(brand)
        title = QLabel("思路 Silo")
        title.setObjectName("pageTitle")
        title.setStyleSheet("border: none; background: transparent;")
        h.addWidget(title)
        h.addStretch()

        self._theme_btn = IconButton(
            "palette", size=t.icon_md, palette=self.palette, tooltip="切换主题 (Ctrl+T)"
        )
        self._theme_btn.clicked.connect(self._cycle_theme)
        h.addWidget(self._theme_btn)

        self._quick_add_btn = IconButton(
            "plus", size=t.icon_md, palette=self.palette, tooltip="新增待办"
        )
        self._quick_add_btn.clicked.connect(self._open_quick_add)
        h.addWidget(self._quick_add_btn)

        self._refresh_btn = IconButton(
            "refresh", size=t.icon_md, palette=self.palette, tooltip="立即刷新 (Ctrl+R)"
        )
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        h.addWidget(self._refresh_btn)

        self._ai_btn = IconButton("brain", size=t.icon_md, palette=self.palette, tooltip="AI 助手")
        self._ai_btn.clicked.connect(self._open_ai_assistant)
        h.addWidget(self._ai_btn)

        self._settings_btn = IconButton(
            "settings", size=t.icon_md, palette=self.palette, tooltip="设置"
        )
        self._settings_btn.setAccessibleName("设置按钮")
        self._settings_btn.clicked.connect(self._open_settings)
        h.addWidget(self._settings_btn)
        return header

    def _build_overview(self) -> QWidget:
        """首屏总览: 待办压力、到期风险、文件与数据状态。"""
        t = TOKENS
        wrap = QFrame()
        wrap.setObjectName("overview")
        layout = QGridLayout(wrap)
        layout.setContentsMargins(t.sp_4, t.sp_1, t.sp_4, t.sp_2)
        layout.setHorizontalSpacing(t.sp_2)
        layout.setVerticalSpacing(t.sp_2)

        self._metric_open = QLabel("0")
        self._metric_overdue = QLabel("0")
        self._metric_today = QLabel("0")
        self._metric_files = QLabel("0")
        self._health_label = QLabel("待刷新")

        metrics = [
            ("待办", self._metric_open, self.palette.accent),
            ("逾期", self._metric_overdue, self.palette.red),
            ("今日", self._metric_today, self.palette.yellow),
            ("文件", self._metric_files, self.palette.pink),
        ]
        for col, (label, value, color) in enumerate(metrics):
            layout.addWidget(self._make_metric(label, value, color), 0, col)
            layout.setColumnStretch(col, 1)

        health = self._make_metric("状态", self._health_label, self.palette.green)
        layout.addWidget(health, 1, 0, 1, 4)
        self._update_overview()
        return wrap

    def _make_metric(self, label: str, value_label: QLabel, color: str) -> QWidget:
        """构造一个紧凑指标块。"""
        t = TOKENS
        p = self.palette
        frame = QFrame()
        frame.setObjectName("metric")
        frame.setMinimumHeight(52)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_2, t.sp_1, t.sp_2, t.sp_1)
        layout.setSpacing(0)

        title = QLabel(label)
        title.setStyleSheet(
            f"color: {p.text_faint}; font-size: {t.fs_xs}px; border: none; background: transparent;"
        )
        value_label.setAlignment(Qt.AlignmentFlag.AlignLeft)
        self._style_metric_value(value_label, color, large=True)
        value_label.setMinimumWidth(48)
        value_label.setWordWrap(False)

        layout.addWidget(title)
        layout.addWidget(value_label)
        return frame

    @staticmethod
    def _style_metric_value(label: QLabel, color: str, *, large: bool) -> None:
        size = TOKENS.fs_lg if large else TOKENS.fs_sm
        label.setStyleSheet(
            f"color: {color}; font-size: {size}px; font-weight: {TOKENS.fw_bold}; "
            "border: none; background: transparent;"
        )

    def _build_toolbar(self) -> QWidget:
        """搜索 + 筛选 + 排序工具条。"""
        t = TOKENS
        bar = QFrame()
        bar.setObjectName("toolbar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(t.sp_4, t.sp_1, t.sp_4, t.sp_2)
        layout.setSpacing(t.sp_2)

        # 搜索框
        self._search = QLineEdit()
        self._search.setPlaceholderText("搜索待办标题、内容、来源")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._on_search_changed)
        layout.addWidget(self._search, 1)

        # 优先级筛选
        self._pri_filter = QComboBox()
        self._pri_filter.addItem("全部", "all")
        self._pri_filter.addItem("高 优先级", "high")
        self._pri_filter.addItem("中 优先级", "medium")
        self._pri_filter.addItem("低 优先级", "low")
        self._pri_filter.currentIndexChanged.connect(self._on_filter_changed)
        self._pri_filter.setToolTip("按优先级筛选")
        layout.addWidget(self._pri_filter)

        # 排序
        self._sort = QComboBox()
        self._sort.addItem("按优先级", "priority")
        self._sort.addItem("按时间", "time")
        self._sort.addItem("按截止", "due")
        self._sort.currentIndexChanged.connect(self._on_sort_changed)
        self._sort.setToolTip("排序方式")
        layout.addWidget(self._sort)
        return bar

    def _build_tab_bar(self) -> QWidget:
        """三 Tab: 待办 / 文件 / 会话。"""
        t = TOKENS
        wrap = QFrame()
        wrap.setObjectName("tabwrap")
        layout = QHBoxLayout(wrap)
        layout.setContentsMargins(t.sp_4, 0, t.sp_4, 0)
        layout.setSpacing(0)

        self._tabbar = QTabBar()
        self._tabbar.setExpanding(False)
        self._tabbar.addTab("待办")
        self._tabbar.addTab("文件")
        self._tabbar.addTab("会话")
        self._tabbar.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self._tabbar)
        layout.addStretch()
        return wrap

    def _build_list_view(self) -> QWidget:
        """构造一个滚动列表容器 (待办 / 文件 / 会话 复用)。"""
        t = TOKENS
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(t.sp_4, t.sp_2, t.sp_4, t.sp_4)
        content_layout.setSpacing(t.sp_2)
        content_layout.addStretch()  # 底部弹簧

        scroll.setWidget(content)
        # 标记 content_layout 便于后续填充
        scroll.content_layout = content_layout  # type: ignore[attr-defined]
        return scroll

    def _build_status_bar(self) -> QWidget:
        """底部状态栏: 计数 · 上次刷新 · 倒计时。"""
        t = TOKENS
        bar = QFrame()
        bar.setObjectName("statusbar")
        bar.setFixedHeight(TOKENS.h_md)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(t.sp_4, 0, t.sp_4, 0)
        layout.setSpacing(t.sp_2)

        self._count_label = QLabel("●")
        self._count_label.setObjectName("dim")
        layout.addWidget(self._count_label)

        self._status_label = QLabel("")
        self._status_label.setObjectName("faint")
        layout.addWidget(self._status_label, 1)

        self._cd_label = QLabel("⏱")
        self._cd_label.setObjectName("dim")
        layout.addWidget(self._cd_label)
        return bar

    # ==================================================================
    # 快捷键
    # ==================================================================

    def _install_shortcuts(self) -> None:
        """注册全局快捷键。"""

        def _seq(seq: str, handler: Callable[[], None]) -> None:
            sc = QShortcut(QKeySequence(seq), self)
            sc.activated.connect(handler)

        _seq("Ctrl+F", self._search.setFocus)
        _seq("Ctrl+R", self._on_refresh_clicked)
        _seq("Ctrl+T", self._cycle_theme)
        _seq("Ctrl+1", lambda: self._tabbar.setCurrentIndex(self._TAB_TODO))
        _seq("Ctrl+2", lambda: self._tabbar.setCurrentIndex(self._TAB_FILE))
        _seq("Ctrl+3", lambda: self._tabbar.setCurrentIndex(self._TAB_SESSION))
        _seq("Ctrl+K", self._open_command_palette)  # v4: 命令面板
        _seq("Escape", self._clear_search)

    def _open_command_palette(self) -> None:
        """v4: 打开命令面板 (⌘K)。"""
        from silo.ui.dialogs.command_palette import CommandAction, CommandPalette

        actions = [
            CommandAction(
                id="quick-add",
                title="新增待办",
                hint="手动记录一条事项",
                group="操作",
                icon="plus",
                run=self._open_quick_add,
            ),
            CommandAction(
                id="refresh",
                title="立即刷新",
                hint="重新拉取消息并分析",
                group="操作",
                icon="refresh",
                shortcut="Ctrl+R",
                run=self._on_refresh_clicked,
            ),
            CommandAction(
                id="cycle-theme",
                title="切换主题",
                hint="在深色/浅色/午夜之间循环",
                group="操作",
                icon="palette",
                shortcut="Ctrl+T",
                run=self._cycle_theme,
            ),
            CommandAction(
                id="open-settings",
                title="打开设置",
                group="操作",
                icon="settings",
                run=self._open_settings,
            ),
            CommandAction(
                id="open-ai",
                title="打开 AI 助手",
                group="操作",
                icon="brain",
                run=self._open_ai_assistant,
            ),
            CommandAction(
                id="goto-todos",
                title="待办",
                hint="切换到待办标签页",
                group="导航",
                icon="list-checks",
                shortcut="Ctrl+1",
                run=lambda: self._tabbar.setCurrentIndex(self._TAB_TODO),
            ),
            CommandAction(
                id="goto-files",
                title="文件",
                hint="切换到文件标签页",
                group="导航",
                icon="paperclip",
                shortcut="Ctrl+2",
                run=lambda: self._tabbar.setCurrentIndex(self._TAB_FILE),
            ),
            CommandAction(
                id="goto-sessions",
                title="会话",
                hint="切换到会话标签页",
                group="导航",
                icon="message-square",
                shortcut="Ctrl+3",
                run=lambda: self._tabbar.setCurrentIndex(self._TAB_SESSION),
            ),
            CommandAction(
                id="focus-search",
                title="搜索待办",
                hint="聚焦搜索框",
                group="导航",
                icon="search",
                shortcut="Ctrl+F",
                run=self._search.setFocus,
            ),
        ]
        palette_dlg = CommandPalette(self, actions, palette=self.palette)
        palette_dlg.exec()

    def _clear_search(self) -> None:
        self._search.clear()
        self._search.clearFocus()

    def _clear_filters(self) -> None:
        """清除待办搜索与筛选条件。"""
        self._search.clear()
        self._pri_filter.setCurrentIndex(0)
        self._sort.setCurrentIndex(0)
        self._search_text = ""
        self._priority_filter = "all"
        self._sort_order = "priority"
        self._refresh_display()

    # ==================================================================
    # 主题
    # ==================================================================

    def _apply_theme(self) -> None:
        """应用当前主题的 QSS。"""
        self.setStyleSheet(generate_qss(self.palette))
        # v4: SVG 图标按钮随主题重着色
        for btn in (
            self._theme_btn,
            self._quick_add_btn,
            self._refresh_btn,
            self._ai_btn,
            self._settings_btn,
        ):
            with contextlib.suppress(Exception):  # 主题重着色失败不影响 QSS 应用
                btn.update_palette(self.palette)

    def _cycle_theme(self) -> None:
        """切换到下一个主题。"""
        self.theme_name = next_theme(self.theme_name)
        self.palette = get_palette(self.theme_name)
        self._apply_theme()
        self._refresh_display()
        self.theme_changed.emit(self.theme_name.value)
        self._toast_host.show(f"主题已切换: {self.theme_name.value}", severity="info")

    # ==================================================================
    # 事件处理
    # ==================================================================

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip().lower()
        if self._stack.currentIndex() == self._TAB_TODO:
            self._refresh_display()

    def _on_filter_changed(self) -> None:
        self._priority_filter = self._pri_filter.currentData()
        self._refresh_display()

    def _on_sort_changed(self) -> None:
        self._sort_order = self._sort.currentData()
        self._refresh_display()

    def _on_tab_changed(self, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        # 搜索/筛选仅在待办 Tab 有意义
        is_todo = idx == self._TAB_TODO
        self._search.setEnabled(is_todo)
        self._pri_filter.setEnabled(is_todo)
        self._sort.setEnabled(is_todo)
        self._refresh_display()

    def _on_refresh_clicked(self) -> None:
        """用户点击刷新按钮。"""
        self._is_refreshing = True
        self._refresh_btn.setEnabled(False)
        self._set_status("刷新中…", sticky=0)
        self._update_overview()
        self.refresh_requested.emit()

    def _launch_wechat_from_ui(self) -> None:
        """从空状态按钮后台拉起微信, 避免阻塞 UI。"""
        if self._wechat_launching:
            return
        self._wechat_launching = True
        self._set_status("正在启动微信…", sticky=3.0)

        def _run() -> None:
            try:
                from silo.core.config import load_settings
                from silo.platform.companion import ensure_wechat_running

                settings = load_settings()
                ok = ensure_wechat_running(
                    settings.wechat_companion,
                    progress=self._status_relay.forward,
                )
                self._status_relay.forward("微信已启动" if ok else "微信启动失败")
            except Exception:
                log.exception("从 UI 启动微信失败")
                self._status_relay.forward("微信启动失败")
            finally:
                self._status_relay.forward_wechat_launch_finished()

        threading.Thread(target=_run, name="silo-launch-wechat", daemon=True).start()

    def _on_wechat_launch_finished(self) -> None:
        """微信后台启动流程结束后回到主线程刷新状态。"""
        self._wechat_launching = False
        self._refresh_offline_state()
        self.refresh_requested.emit()

    # ==================================================================
    # 渲染
    # ==================================================================

    def _update_overview(self) -> None:
        """更新首屏总览指标。"""
        try:
            open_n = self.repo.count_todos(status=TodoStatus.OPEN)
            overdue_n = self.repo.count_overdue_todos()
            seconds_today = self._seconds_until_day_end()
            today_n = self.repo.count_upcoming_due_todos(within_seconds=seconds_today)
            files_n = self.repo.count_pending_files()
        except Exception:
            log.debug("更新总览指标失败", exc_info=True)
            return

        self._metric_open.setText(str(open_n))
        self._metric_overdue.setText(str(overdue_n))
        self._metric_today.setText(str(today_n))
        self._metric_files.setText(str(files_n))
        self._style_metric_value(self._metric_open, self.palette.accent, large=True)
        self._style_metric_value(self._metric_overdue, self.palette.red, large=True)
        self._style_metric_value(self._metric_today, self.palette.yellow, large=True)
        self._style_metric_value(self._metric_files, self.palette.pink, large=True)

        health, color = self._overview_health()
        self._health_label.setText(health)
        self._style_metric_value(self._health_label, color, large=False)

    @staticmethod
    def _seconds_until_day_end() -> float:
        now = datetime.now()
        end = now.replace(hour=23, minute=59, second=59, microsecond=0)
        return max(60.0, end.timestamp() - now.timestamp())

    def _overview_health(self) -> tuple[str, str]:
        """生成总览状态文案与颜色。"""
        if self._is_refreshing:
            return "刷新中 · 正在读取与分析消息", self.palette.blue
        if self._wechat_offline:
            return "微信未运行 · 当前展示历史数据", self.palette.yellow
        result = self._last_result
        if result is not None:
            if result.skipped:
                if "already in progress" in (result.error or ""):
                    return "刷新中 · 上一轮仍在进行", self.palette.blue
                return "已跳过 · 数据源暂不可用", self.palette.yellow
            if result.error and not result.ok:
                return f"刷新失败 · {self._short_error(result.error)}", self.palette.red
            if result.error:
                return f"已刷新 · {self._short_error(result.error)}", self.palette.yellow
            if result.finished_at:
                return f"已刷新 · {format_relative(result.finished_at)}", self.palette.green
        if self._last_refresh_ts:
            return f"已刷新 · {format_relative(self._last_refresh_ts)}", self.palette.green
        return "待刷新 · 点击右上角刷新", self.palette.text_dim

    @staticmethod
    def _short_error(text: str, max_len: int = 34) -> str:
        text = " ".join((text or "").split())
        if len(text) <= max_len:
            return text
        return text[: max_len - 1] + "…"

    def _refresh_display(self) -> None:
        """重新渲染当前 Tab 的内容区 (主线程)。"""
        try:
            self._refresh_display_impl()
        except Exception:
            log.exception("刷新显示失败, 跳过本轮 (UI 保持上一帧)")

    def _refresh_display_impl(self) -> None:
        idx = self._stack.currentIndex()
        if idx == self._TAB_TODO:
            self._render_todos()
        elif idx == self._TAB_FILE:
            self._render_files()
        else:
            self._render_sessions()
        self._update_overview()
        # 更新状态栏计数
        try:
            open_n = self.repo.count_todos(status=TodoStatus.OPEN)
            self._count_label.setText(f"● {open_n} 个待办")
            color = self.palette.red if open_n > 0 else self.palette.text_faint
            self._count_label.setStyleSheet(
                f"color: {color}; font-size: {TOKENS.fs_sm}px; "
                f"border: none; background: transparent; font-weight: {TOKENS.fw_medium};"
            )
        except Exception:
            log.debug("更新计数失败", exc_info=True)

    def _current_content_layout(self) -> QVBoxLayout:
        scroll = self._stack.currentWidget()
        return scroll.content_layout  # type: ignore[attr-defined]

    def _clear_list(self) -> None:
        layout = self._current_content_layout()
        while layout.count() > 1:  # 保留底部 stretch
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._delete_sublayout(item.layout())
        self._todo_cards.clear()

    def _delete_sublayout(self, layout) -> None:  # type: ignore[no-untyped-def]
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._delete_sublayout(item.layout())

    def _add_widget_to_list(self, widget: QWidget) -> None:
        layout = self._current_content_layout()
        layout.insertWidget(layout.count() - 1, widget)

    def _add_section(self, title: str, *, icon: str = "", count: int | None = None) -> None:
        self._add_widget_to_list(SectionHeader(title, icon=icon, count=count, palette=self.palette))

    def _add_empty_state(
        self,
        icon: str,
        title: str,
        subtitle: str = "",
        *,
        action_text: str = "",
        on_action: Callable[[], None] | None = None,
    ) -> None:
        state = EmptyState(icon, title, subtitle, action_text=action_text, palette=self.palette)
        if on_action is not None:
            state.action_clicked.connect(on_action)
        self._add_widget_to_list(state)

    def _add_skeletons(self, n: int = 3) -> None:
        for _ in range(n):
            self._add_widget_to_list(Skeleton(72))

    def _add_offline_banner(self) -> None:
        """Bug 修复: 微信离线时置顶的醒目提示条。"""
        p = self.palette
        t = TOKENS
        banner = QLabel("⚠ 微信未运行 · 以下为历史数据 (不会更新)")
        banner.setObjectName("offline_banner")
        banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        banner.setStyleSheet(
            f"QLabel#offline_banner {{ background-color: {p.bg_elevated}; "
            f"color: {p.yellow}; border: 1px solid {p.border_strong}; "
            f"border-radius: {t.r_sm}; padding: 8px; font-size: {t.fs_sm}px; "
            f"font-weight: {t.fw_medium}; }}"
        )
        self._add_widget_to_list(banner)

    # ---- 待办 ----

    def _render_todos(self) -> None:
        self._clear_list()
        # Bug 修复: 微信离线时顶部置顶离线 banner (提示以下为历史数据)
        if self._wechat_offline:
            self._add_offline_banner()
        todos = self.repo.list_todos(status=(TodoStatus.OPEN,), limit=100)

        # 筛选
        if self._priority_filter != "all":
            pri_map = {
                "high": Priority.HIGH,
                "medium": Priority.MEDIUM,
                "low": Priority.LOW,
            }
            want = pri_map.get(self._priority_filter)
            if want is not None:
                todos = [t for t in todos if t.priority == want]

        # 搜索
        if self._search_text:
            q = self._search_text
            todos = [
                t
                for t in todos
                if q in t.title.lower()
                or q in (t.detail or "").lower()
                or q in (t.source_chat or "").lower()
            ]

        # 排序
        if self._sort_order == "time":
            todos.sort(key=lambda t: -(t.source_msg_ts or 0))
        elif self._sort_order == "due":
            todos.sort(key=lambda t: t.due_at if t.due_at else float("inf"))
        else:  # priority
            todos.sort(key=lambda t: (t.priority, -(t.source_msg_ts or 0), t.due_at or 0))

        if not todos:
            if self._search_text or self._priority_filter != "all":
                self._add_empty_state(
                    "empty-search",
                    "没有匹配的待办",
                    "当前筛选下没有结果。",
                    action_text="清除筛选",
                    on_action=self._clear_filters,
                )
            elif self._wechat_offline:
                self._add_empty_state(
                    "empty-error",
                    "微信未运行",
                    "以下列表不会继续更新。",
                    action_text="启动微信",
                    on_action=self._launch_wechat_from_ui,
                )
            else:
                self._add_empty_state(
                    "empty-todos",
                    "暂无待办",
                    "当前没有需要处理的事项。",
                    action_text="新增待办",
                    on_action=self._open_quick_add,
                )
            return

        # 把"逾期/紧迫"单独分组提示
        overdue = [t for t in todos if t.is_overdue]
        if overdue and self._sort_order == "priority":
            self._add_section("逾期 / 紧急", icon="alert-triangle", count=len(overdue))
            for td in overdue[:15]:
                if td in todos:
                    self._add_todo_card(td)
            rest = [t for t in todos if not t.is_overdue]
            if rest:
                # Bug 修复: 微信离线时标注'历史', 让用户清楚这不是实时数据
                label = "历史待办" if self._wechat_offline else "其他待办"
                self._add_section(label, icon="list-checks", count=len(rest))
                for td in rest[:15]:
                    self._add_todo_card(td)
        else:
            label = "历史待办" if self._wechat_offline else "待办任务"
            self._add_section(label, icon="list-checks", count=len(todos))
            for td in todos[:30]:
                self._add_todo_card(td)

    def _add_todo_card(self, td) -> None:  # type: ignore[no-untyped-def]
        card = TodoCard(td, self.palette)
        # Bug 修复: 微信离线时灰显历史卡片 (透明度降到 55%)
        if self._wechat_offline:
            from PySide6.QtWidgets import QGraphicsOpacityEffect

            eff = QGraphicsOpacityEffect(card)
            eff.setOpacity(0.55)
            card.setGraphicsEffect(eff)
        card.done_clicked.connect(lambda tid: self.todo_action.emit(tid, "done"))
        card.dismiss_clicked.connect(lambda tid: self.todo_action.emit(tid, "dismiss"))
        card.view_context_clicked.connect(lambda tid: self.todo_action.emit(tid, "view"))
        card.copy_clicked.connect(lambda tid: self.todo_action.emit(tid, "copy"))
        card.postpone_clicked.connect(self._on_postpone)
        self._todo_cards.append(card)
        self._add_widget_to_list(card)

    def _on_postpone(self, todo_id: int, hours: int) -> None:
        """推迟待办: 通过 todo_action 信号传出, app.py 负责落库。"""
        self.todo_action.emit(todo_id, f"postpone:{hours}")

    # ---- 文件 ----

    def _render_files(self) -> None:
        self._clear_list()
        files = self.repo.list_pending_files(limit=50)
        if not files:
            self._add_empty_state(
                "empty-files",
                "暂无待处理文件",
                "当前没有待处理文件。",
                action_text="立即刷新",
                on_action=self._on_refresh_clicked,
            )
            return
        total = self.repo.count_pending_files()
        self._add_section("待处理文件", icon="paperclip", count=total)

        for f in files[:20]:
            self._add_widget_to_list(self._make_file_row(f))

    def _make_file_row(self, file_item) -> QWidget:  # type: ignore[no-untyped-def]
        """文件列表行: 元信息 + 快速处理操作。"""
        from silo.ui.widgets.fmt import format_relative, format_size

        p = self.palette
        t = TOKENS
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        layout.setSpacing(t.sp_2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(t.sp_2)

        icon_lbl = QLabel("📄")
        icon_lbl.setStyleSheet("border: none; background: transparent; font-size: 16px;")
        top.addWidget(icon_lbl)

        title_lbl = QLabel(file_item.file_name or "(未命名文件)")
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_base}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        top.addWidget(title_lbl, 1)
        layout.addLayout(top)

        subtitle = " · ".join(
            self._filter_meta(
                [
                    file_item.sender,
                    file_item.source_chat,
                    format_size(file_item.file_size) if file_item.file_size else "",
                    format_relative(file_item.source_msg_ts) if file_item.source_msg_ts else "",
                ]
            )
        )
        if subtitle:
            sub_lbl = QLabel(subtitle)
            sub_lbl.setStyleSheet(
                f"color: {p.text_dim}; font-size: {t.fs_xs}px; "
                f"border: none; background: transparent; padding-left: 24px;"
            )
            sub_lbl.setWordWrap(True)
            layout.addWidget(sub_lbl)

        actions = QHBoxLayout()
        actions.setContentsMargins(24, 2, 0, 0)
        actions.setSpacing(6)
        actions.addStretch()
        handled_btn = QPushButton("✓ 已处理")
        handled_btn.setObjectName("primary")
        handled_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        handled_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "handled")
        )
        actions.addWidget(handled_btn)

        dismiss_btn = QPushButton("忽略")
        dismiss_btn.setObjectName("ghost")
        dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        dismiss_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "dismissed")
        )
        actions.addWidget(dismiss_btn)
        layout.addLayout(actions)
        return frame

    def _on_file_action(self, file_id: int, action: str) -> None:
        """文件快速操作: 写库交给 app.py, 主窗口负责反馈与重渲染。"""
        if file_id <= 0:
            return
        self.file_action.emit(file_id, action)
        if action == "handled":
            self._toast_host.show("文件已标记处理", severity="success")
        else:
            self._toast_host.show("文件提醒已忽略", severity="info")

    # ---- 会话 ----

    def _render_sessions(self) -> None:
        self._clear_list()
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        sessions = self.repo.sessions_since(today_start)
        if not sessions:
            self._add_empty_state(
                "empty-sessions",
                "今天还没有会话",
                "今天还没有可展示的会话摘要。",
                action_text="立即刷新",
                on_action=self._on_refresh_clicked,
            )
            return

        by_wxid: dict[str, object] = {}
        for s in sessions:
            wid = s.source_wxid
            if wid not in by_wxid or s.window_end > getattr(by_wxid[wid], "window_end", 0):
                by_wxid[wid] = s
        sorted_sessions = sorted(
            by_wxid.values(),
            key=lambda s: getattr(s, "window_end", 0),
            reverse=True,
        )

        self._add_section("今日会话", icon="message-square", count=len(sorted_sessions))
        for s in sorted_sessions[:15]:
            icon = "👥" if getattr(s, "is_group", False) else "💬"
            name = getattr(s, "source_chat", "") or getattr(s, "source_wxid", "")
            if len(name) > 20:
                name = name[:20] + "…"
            subtitle_parts = [
                f"{getattr(s, 'msg_count', 0)} 条消息",
                f"{getattr(s, 'sender_count', 0)} 人发言",
            ]
            snippet = getattr(s, "snippet", "")
            row = self._make_meta_row(
                icon=icon,
                title=name,
                subtitle=" · ".join(subtitle_parts),
                extra=snippet,
            )
            self._add_widget_to_list(row)

    # ---- 元信息行 (文件 / 会话共用) ----

    def _make_meta_row(
        self,
        *,
        icon: str,
        title: str,
        subtitle: str = "",
        extra: str = "",
    ) -> QWidget:
        """构造一个简洁的列表行 (图标 + 标题 + 副标题)。"""
        p = self.palette
        t = TOKENS
        frame = QFrame()
        frame.setObjectName("card")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        layout.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(t.sp_2)
        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet("border: none; background: transparent; font-size: 16px;")
        top.addWidget(icon_lbl)
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_base}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        title_lbl.setWordWrap(True)
        top.addWidget(title_lbl, 1)
        layout.addLayout(top)

        if subtitle:
            sub_lbl = QLabel(subtitle)
            sub_lbl.setStyleSheet(
                f"color: {p.text_dim}; font-size: {t.fs_xs}px; "
                f"border: none; background: transparent; padding-left: 24px;"
            )
            layout.addWidget(sub_lbl)
        if extra:
            extra = extra.strip()
            if len(extra) > 60:
                extra = extra[:60] + "…"
            ex_lbl = QLabel(extra)
            ex_lbl.setStyleSheet(
                f"color: {p.text_faint}; font-size: {t.fs_xs}px; "
                f"border: none; background: transparent; padding-left: 24px;"
            )
            ex_lbl.setWordWrap(True)
            layout.addWidget(ex_lbl)
        return frame

    @staticmethod
    def _filter_meta(parts: list[str]) -> list[str]:
        return [p for p in parts if p]

    # ==================================================================
    # 状态栏 / 倒计时
    # ==================================================================

    def _set_status(self, message: str, *, sticky: float = 2.0) -> None:
        """设置状态栏文案, sticky 秒内不被倒计时覆盖。0=瞬时。"""
        self._status_message = message
        self._status_label.setText(message)
        if sticky > 0:
            self._status_until = time.monotonic() + sticky
        else:
            self._status_until = 0.0

    def _update_countdown(self) -> None:
        """每秒更新状态栏 (倒计时 / 上次刷新)。"""
        if self._status_until and time.monotonic() < self._status_until:
            return
        self._status_until = 0.0

        # 左侧: 上次刷新时间
        if self._last_refresh_ts:
            self._status_label.setText(f"上次刷新 {format_relative(self._last_refresh_ts)}")
        else:
            self._status_label.setText("")

        # 右侧: 倒计时
        try:
            cd = self.scheduler.format_countdown()
            self._cd_label.setText(f"⏱ {cd}")
        except Exception:
            self._cd_label.setText("⏱")

    # ==================================================================
    # 对话框入口
    # ==================================================================

    def _open_ai_assistant(self) -> None:
        """打开 AI 助手对话框。"""
        if self._agent_engine is None:
            self._toast_host.show(
                "AI 助手需要先配置模型。",
                severity="warning",
                action_text="打开设置",
                on_action=self._open_settings,
            )
            return
        try:
            from silo.ui.dialogs.ai_assistant import AIAssistantDialog

            dlg = AIAssistantDialog(self._agent_engine, parent=self)
            dlg.exec()
        except Exception:
            log.exception("AI 助手对话框打开失败")
            self._toast_host.show("AI 助手打开失败", severity="error")

    def _open_quick_add(self) -> None:
        """打开快速新增待办对话框。"""
        dlg = _QuickAddDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        title, detail, due, priority = dlg.values()
        if not title:
            self._toast_host.show("待办内容不能为空", severity="warning")
            return
        try:
            from silo.core.quick_add import create_quick_todo

            result = create_quick_todo(
                self.repo,
                title,
                detail=detail,
                due_hint=due,
                priority=priority or None,
            )
            if result.added:
                self._refresh_display()
                self._toast_host.show(f"已新增: {result.title}", severity="success")
            else:
                self._toast_host.show("待办已存在", severity="info")
        except Exception:
            log.exception("快速新增待办失败")
            self._toast_host.show("新增待办失败", severity="error")

    def _open_settings(self) -> None:
        """打开设置对话框。"""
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
                    try:
                        from silo.core.events import EventType, get_event_bus

                        get_event_bus().publish(EventType.CONFIG_CHANGED, source="settings_dialog")
                    except Exception:
                        log.debug("CONFIG_CHANGED 事件发布失败", exc_info=True)
                    self.theme_name = ThemeName(str(new_settings.ui.theme))
                    self.palette = get_palette(self.theme_name)
                    self._apply_theme()
                    self._refresh_display()
                    self._toast_host.show("设置已保存并即时生效", severity="success")
        except Exception:
            log.exception("打开设置对话框失败")
            self._toast_host.show("设置对话框打开失败", severity="error")

    # ==================================================================
    # 刷新完成回调
    # ==================================================================

    def _on_analysis_progress(self, done: int, total: int) -> None:
        """主线程槽: 分析进度 -> 状态栏显示 "分析中 done/total"。"""
        self._last_analysis = (done, total)
        self._set_status(f"分析中 {done}/{total}", sticky=3.0)

    def _on_data_changed(self) -> None:
        """主线程槽: 待办/文件/会话变更后即时重绘。"""
        if not hasattr(self, "_stack"):
            return
        self._refresh_display()

    def _on_refresh_finished_main(self, result: RefreshResult) -> None:
        """主线程槽: 由 ``_refresh_relay.relayed`` 信号触发。"""
        self._is_refreshing = False
        self._last_result = result
        self._refresh_btn.setEnabled(True)
        self._last_refresh_ts = time.time()
        self._refresh_display()
        if result.todos_added > 0:
            self._set_status(f"✨ 新增 {result.todos_added} 个待办", sticky=3.0)
            self._toast_host.show(f"新增 {result.todos_added} 个待办", severity="success")
        elif result.skipped:
            if "already in progress" in (result.error or ""):
                self._set_status("刷新仍在进行", sticky=2.0)
                self._toast_host.show("上一轮刷新还没结束", severity="info")
            else:
                self._set_status("已跳过 · 数据源暂不可用", sticky=3.0)
                self._toast_host.show("微信未运行, 当前展示历史数据", severity="warning")
        elif result.error:
            if result.ok:
                self._set_status("⚠ 已刷新, 但部分数据源异常", sticky=3.0)
                self._toast_host.show(self._short_error(result.error, 48), severity="warning")
            else:
                self._set_status("⚠ 刷新失败", sticky=3.0)
                self._toast_host.show(self._short_error(result.error, 48), severity="error")
        else:
            self._set_status("✓ 已刷新", sticky=2.0)

    # ==================================================================
    # 关闭事件
    # ==================================================================

    def closeEvent(self, event: object) -> None:  # noqa: N802
        """关闭事件 (支持最小化到托盘)。"""
        minimize = getattr(self, "_minimize_to_tray_on_close", False)
        if not minimize:
            try:
                from silo.core.config import load_settings

                minimize = load_settings().ui.minimize_to_tray
            except Exception:
                log.debug("读取 minimize_to_tray 配置失败", exc_info=True)
        if minimize:
            from PySide6.QtGui import QCloseEvent

            if isinstance(event, QCloseEvent):
                event.ignore()
                self.hide()
                log.info("窗口已最小化到托盘")
                return
        super().closeEvent(event)  # type: ignore[arg-type]


__all__ = ["MainWindow"]

# <<PATCH-UI-V2-MARKER>>

# <<PATCH-UI-V3-MARKER>>

# <<PATCH-UI-LABEL-MARKER>>
