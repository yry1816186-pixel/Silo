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

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QScrollArea,
    QStackedWidget,
    QTabBar,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from silo.core.config import ThemeName
from silo.core.models import TodoStatus
from silo.core.repository import Repository
from silo.scheduler.engine import RefreshResult, Scheduler
from silo.ui._main_helpers import (
    DataUpdateRelay as _DataUpdateRelay,
)
from silo.ui._main_helpers import (
    LLMProbe as _LLMProbe,
)
from silo.ui._main_helpers import (
    OfflineProbe as _OfflineProbe,
)
from silo.ui._main_helpers import (
    ProgressRelay as _ProgressRelay,
)
from silo.ui._main_helpers import (
    QuickAddDialog as _QuickAddDialog,
)
from silo.ui._main_helpers import (
    SignalRelay as _SignalRelay,
)
from silo.ui._main_helpers import (
    StatusRelay as _StatusRelay,
)
from silo.ui.i18n import tr
from silo.ui.list_renderer import ListRenderer, RenderCallbacks, RenderContext
from silo.ui.themes.manager import TOKENS, Palette, generate_qss, get_palette, next_theme
from silo.ui.widgets.common import (
    ToastHost,
)
from silo.ui.widgets.fmt import format_relative

# v4: SVG 图标按钮 (替代 emoji 按钮), 别名 IconButton
from silo.ui.widgets.icon import IconButton, IconLabel

log = logging.getLogger(__name__)

# 跨线程信号中转 / 后台探测 / 快速新增对话框等辅助类已拆至 ui/_main_helpers.py,
# 这里以 _ 前缀别名导入沿用旧引用 (SignalRelay -> _SignalRelay 等)。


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
    # Phase 4 Task 18.3: 批量操作 (todo_ids, action) — action: batch_done/dismiss/postpone/export
    batch_action = Signal(list, str)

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
        # 当前生效语言 (用于检测 CONFIG_CHANGED 时 language 是否变化)
        try:
            from silo.core.config import load_settings

            self._current_language: str = load_settings().language
        except Exception:
            self._current_language = "zh-CN"

        self.setWindowTitle(tr("思路 Silo"))
        # v4: 移除 setMaximumWidth(640) 硬上限 (4K 屏窄成竖条); 改弹性尺寸
        self.setMinimumSize(440, 600)
        self.resize(520, 760)

        # 状态
        # _todo_cards 现由 ListRenderer 持有 (渲染层拆分)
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
            # Phase 4: 监听配置变更 (语言热重载)
            bus.subscribe_weak(EventType.CONFIG_CHANGED, self._on_config_changed, owner=self)
        except Exception:
            log.debug("订阅 UI 数据事件失败", exc_info=True)

        self._build_ui()
        self._apply_theme()

        # Phase 3: 系统主题实时跟随 (theme=system 时, OS 切深浅色自动重解析)
        self._connect_system_theme_follow()

        # Toast 宿主 + 列表渲染器必须在首次 _refresh_display() 之前就绪
        # (渲染层从本类拆出, 见 ui/list_renderer.py)
        self._toast_host = ToastHost.for_window(self)
        self._renderer = ListRenderer(
            stack=self._stack,
            toast_host=self._toast_host,
            todo_action=self.todo_action,
            file_action=self.file_action,
            batch_action=self.batch_action,  # Phase 4 Task 18.3
        )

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

        # LLM 可用性定时检测 (每 60 秒后台探测, 不阻塞 UI)
        # 探测在子线程跑, 结果通过信号回主线程更新 AI 按钮状态
        self._llm_probe: _LLMProbe | None = None
        self._llm_timer = QTimer(self)
        self._llm_timer.timeout.connect(self._on_llm_tick)
        self._llm_timer.start(60000)

        self._install_shortcuts()

        # 启动后立即检测一次 AI 按钮状态
        self._update_ai_button_state()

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

        # 2.3: 显式 Tab 顺序 — 顶栏按钮 → 搜索框 → 筛选下拉 → 排序下拉 → Tab 栏
        # (列表内容是 QScrollArea 内动态卡片, 由其内部 focusProxy 处理)
        from PySide6.QtWidgets import QWidget as _QWidget

        prev: _QWidget | None = None
        for w in (
            self._theme_btn,
            self._quick_add_btn,
            self._refresh_btn,
            self._ai_btn,
            self._settings_btn,
            self._search,
            self._pri_filter,
            self._sort,
            self._tabbar,
        ):
            if prev is not None:
                self.setTabOrder(prev, w)
            prev = w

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
        brand.setAccessibleName(tr("Silo 品牌图标"))
        brand.setAccessibleDescription(tr("思路 Silo 应用品牌标识"))
        h.addWidget(brand)
        title = QLabel(tr("思路 Silo"))
        title.setObjectName("pageTitle")
        title.setStyleSheet("border: none; background: transparent;")
        title.setAccessibleName(tr("应用标题"))
        title.setAccessibleDescription(tr("思路 Silo 主窗口标题"))
        # Phase 4: 保存引用供 retranslate_ui() 更新文本
        self._page_title = title
        h.addWidget(title)
        h.addStretch()

        self._theme_btn = IconButton(
            "palette", size=t.icon_md, palette=self.palette, tooltip=tr("切换主题 (Ctrl+T)")
        )
        self._theme_btn.setAccessibleName(tr("切换主题按钮"))
        self._theme_btn.setAccessibleDescription(tr("切换主题 (Ctrl+T)"))
        self._theme_btn.clicked.connect(self._cycle_theme)
        h.addWidget(self._theme_btn)

        self._quick_add_btn = IconButton(
            "plus", size=t.icon_md, palette=self.palette, tooltip=tr("新增待办")
        )
        self._quick_add_btn.setAccessibleName(tr("新增待办按钮"))
        self._quick_add_btn.setAccessibleDescription(tr("打开快速新增待办对话框"))
        self._quick_add_btn.clicked.connect(self._open_quick_add)
        h.addWidget(self._quick_add_btn)

        self._refresh_btn = IconButton(
            "refresh", size=t.icon_md, palette=self.palette, tooltip=tr("立即刷新 (Ctrl+R)")
        )
        self._refresh_btn.setAccessibleName(tr("立即刷新按钮"))
        self._refresh_btn.setAccessibleDescription(tr("立即刷新数据 (Ctrl+R)"))
        self._refresh_btn.clicked.connect(self._on_refresh_clicked)
        h.addWidget(self._refresh_btn)

        self._ai_btn = IconButton(
            "brain", size=t.icon_md, palette=self.palette, tooltip=tr("AI 助手")
        )
        self._ai_btn.setAccessibleName(tr("AI 助手按钮"))
        self._ai_btn.setAccessibleDescription(tr("打开 AI 助手对话框"))
        self._ai_btn.clicked.connect(self._on_ai_btn_clicked)
        h.addWidget(self._ai_btn)
        # LLM 可用状态 (None=未检测, True=可用, False=不可用)
        self._llm_available: bool | None = None

        self._settings_btn = IconButton(
            "settings", size=t.icon_md, palette=self.palette, tooltip=tr("设置")
        )
        self._settings_btn.setAccessibleName(tr("设置按钮"))
        self._settings_btn.setAccessibleDescription(tr("打开设置对话框"))
        self._settings_btn.clicked.connect(self._open_settings)
        h.addWidget(self._settings_btn)
        return header

    def _build_overview(self) -> QWidget:
        """首屏总览: 待办压力、到期风险、文件与数据状态。"""
        t = TOKENS
        wrap = QFrame()
        wrap.setObjectName("overview")
        wrap.setAccessibleName(tr("总览指标区"))
        wrap.setAccessibleDescription(tr("待办、逾期、今日、文件计数与数据源健康状态"))
        layout = QGridLayout(wrap)
        layout.setContentsMargins(t.sp_4, t.sp_1, t.sp_4, t.sp_2)
        layout.setHorizontalSpacing(t.sp_2)
        layout.setVerticalSpacing(t.sp_2)

        self._metric_open = QLabel("0")
        self._metric_open.setAccessibleName(tr("待办计数"))
        self._metric_overdue = QLabel("0")
        self._metric_overdue.setAccessibleName(tr("逾期计数"))
        self._metric_today = QLabel("0")
        self._metric_today.setAccessibleName(tr("今日到期计数"))
        self._metric_files = QLabel("0")
        self._metric_files.setAccessibleName(tr("待处理文件计数"))
        self._health_label = QLabel(tr("待刷新"))
        self._health_label.setAccessibleName(tr("数据源健康状态"))

        # Phase 4: 保存指标标题引用 + 源文本 key 供 retranslate_ui() 更新
        # (源文本即 tr() 的入参, zh-CN 基准下原样返回)
        self._metric_titles: dict[str, QLabel] = {}

        metrics = [
            ("待办", self._metric_open, self.palette.accent),
            ("逾期", self._metric_overdue, self.palette.red),
            ("今日", self._metric_today, self.palette.yellow),
            ("文件", self._metric_files, self.palette.pink),
        ]
        for col, (label_key, value, color) in enumerate(metrics):
            layout.addWidget(self._make_metric(label_key, value, color), 0, col)
            layout.setColumnStretch(col, 1)

        health = self._make_metric("状态", self._health_label, self.palette.green)
        layout.addWidget(health, 1, 0, 1, 4)
        self._update_overview()
        return wrap

    def _make_metric(self, label: str, value_label: QLabel, color: str) -> QWidget:
        """构造一个紧凑指标块。

        Args:
            label: 指标标题源文本 (中文, 会经 tr() 翻译)。
            value_label: 指标值标签 (复用主窗口持有的引用)。
            color: 指标值颜色。
        """
        t = TOKENS
        p = self.palette
        frame = QFrame()
        frame.setObjectName("metric")
        frame.setMinimumHeight(52)
        frame.setAccessibleName(label)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_2, t.sp_1, t.sp_2, t.sp_1)
        layout.setSpacing(0)

        title = QLabel(tr(label))
        title.setStyleSheet(
            f"color: {p.text_faint}; font-size: {t.fs_xs}px; border: none; background: transparent;"
        )
        # Phase 4: 保存引用供 retranslate_ui() 更新文本
        self._metric_titles[label] = title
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
        bar.setAccessibleName(tr("工具条"))
        bar.setAccessibleDescription(tr("搜索框、优先级筛选与排序方式"))
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(t.sp_4, t.sp_1, t.sp_4, t.sp_2)
        layout.setSpacing(t.sp_2)

        # 搜索框
        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("搜索待办标题、内容、来源"))
        self._search.setClearButtonEnabled(True)
        self._search.setAccessibleName(tr("搜索框"))
        self._search.setAccessibleDescription(tr("搜索待办标题、内容、来源"))
        self._search.textChanged.connect(self._on_search_changed)
        layout.addWidget(self._search, 1)

        # 优先级筛选
        self._pri_filter = QComboBox()
        self._pri_filter.addItem(tr("全部"), "all")
        self._pri_filter.addItem(tr("高 优先级"), "high")
        self._pri_filter.addItem(tr("中 优先级"), "medium")
        self._pri_filter.addItem(tr("低 优先级"), "low")
        self._pri_filter.currentIndexChanged.connect(self._on_filter_changed)
        self._pri_filter.setToolTip(tr("按优先级筛选"))
        self._pri_filter.setAccessibleName(tr("优先级筛选下拉"))
        self._pri_filter.setAccessibleDescription(tr("按优先级筛选待办: 全部/高/中/低"))
        layout.addWidget(self._pri_filter)

        # 排序
        self._sort = QComboBox()
        self._sort.addItem(tr("按优先级"), "priority")
        self._sort.addItem(tr("按时间"), "time")
        self._sort.addItem(tr("按截止"), "due")
        self._sort.currentIndexChanged.connect(self._on_sort_changed)
        self._sort.setToolTip(tr("排序方式"))
        self._sort.setAccessibleName(tr("排序方式下拉"))
        self._sort.setAccessibleDescription(tr("排序方式: 按优先级/时间/截止"))
        layout.addWidget(self._sort)
        return bar

    def _build_tab_bar(self) -> QWidget:
        """三 Tab: 待办 / 文件 / 会话。"""
        t = TOKENS
        wrap = QFrame()
        wrap.setObjectName("tabwrap")
        wrap.setAccessibleName(tr("标签栏容器"))
        layout = QHBoxLayout(wrap)
        layout.setContentsMargins(t.sp_4, 0, t.sp_4, 0)
        layout.setSpacing(0)

        self._tabbar = QTabBar()
        self._tabbar.setExpanding(False)
        self._tabbar.setAccessibleName(tr("主标签栏"))
        self._tabbar.setAccessibleDescription(tr("待办、文件、会话三个主标签"))
        self._tabbar.addTab(tr("待办"))
        self._tabbar.addTab(tr("文件"))
        self._tabbar.addTab(tr("会话"))
        self._tabbar.setTabToolTip(0, tr("待办列表"))
        self._tabbar.setTabToolTip(1, tr("文件列表"))
        self._tabbar.setTabToolTip(2, tr("会话列表"))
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
        bar.setAccessibleName(tr("状态栏"))
        bar.setAccessibleDescription(tr("待办计数、上次刷新时间与下次刷新倒计时"))
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(t.sp_4, 0, t.sp_4, 0)
        layout.setSpacing(t.sp_2)

        self._count_label = QLabel("●")
        self._count_label.setObjectName("dim")
        self._count_label.setAccessibleName(tr("待办计数标签"))
        layout.addWidget(self._count_label)

        self._status_label = QLabel("")
        self._status_label.setObjectName("faint")
        self._status_label.setAccessibleName(tr("状态消息标签"))
        self._status_label.setAccessibleDescription(tr("上次刷新时间或当前状态消息"))
        layout.addWidget(self._status_label, 1)

        self._cd_label = QLabel("⏱")
        self._cd_label.setObjectName("dim")
        self._cd_label.setAccessibleName(tr("倒计时标签"))
        self._cd_label.setAccessibleDescription(tr("下次自动刷新倒计时"))
        layout.addWidget(self._cd_label)
        return bar

    # ==================================================================
    # 快捷键
    # ==================================================================

    def _install_shortcuts(self) -> None:
        """注册全局快捷键。

        v4 新增 J/K/E/X vim 风格单条待办操作 (仅在待办 Tab + 搜索框未聚焦时生效,
        避免与文本输入冲突)。
        """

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

        # v4: vim 风格单条待办操作 (仅在待办 Tab + 搜索框未聚焦时)
        def _todo_kb_active() -> bool:
            """是否允许单字母待办快捷键 (避免与文本输入冲突)。"""
            if self._tabbar.currentIndex() != self._TAB_TODO:
                return False
            # 搜索框/下拉/编辑框聚焦时不触发 (否则输入字母被吞)
            focused = QApplication.focusWidget()
            if focused is None:
                return True
            return not isinstance(
                focused, (QLineEdit, QComboBox, QTextEdit, QPlainTextEdit)
            )

        _seq("J", lambda: self._renderer.move_focus(+1) if _todo_kb_active() else None)
        _seq("K", lambda: self._renderer.move_focus(-1) if _todo_kb_active() else None)
        _seq("E", lambda: self._renderer.act_on_focused("done") if _todo_kb_active() else None)
        _seq("X", lambda: self._renderer.act_on_focused("dismiss") if _todo_kb_active() else None)

    def _open_command_palette(self) -> None:
        """v4: 打开命令面板 (⌘K)。命令列表定义在 command_palette.build_main_window_actions。"""
        from silo.ui.dialogs.command_palette import CommandPalette, build_main_window_actions

        actions = build_main_window_actions(self)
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
        """应用当前主题的 QSS (Phase 3: 含密度模式)。"""
        # Phase 3: 按用户设置的 density 派生 token (compact 间距缩小 28%)
        tokens = TOKENS
        try:
            from silo.core.config import load_settings
            from silo.ui.themes.manager import tokens_for_density

            density = getattr(load_settings().ui, "density", "comfortable")
            tokens = tokens_for_density(density)
        except Exception:
            log.debug("密度 token 派生失败, 用默认 comfortable", exc_info=True)
        self.setStyleSheet(generate_qss(self.palette, tokens=tokens))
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

    def _connect_system_theme_follow(self) -> None:
        """Phase 3: 主题为 system 时, 跟随 OS 深浅色实时切换。"""
        try:
            from PySide6.QtGui import QGuiApplication

            style_hints = QGuiApplication.styleHints()
            style_hints.colorSchemeChanged.connect(self._on_system_color_scheme_changed)
        except Exception:
            log.debug("系统主题跟随连接失败 (非致命)", exc_info=True)

    def _on_system_color_scheme_changed(self) -> None:
        """OS 深浅色变化时, 若当前主题是 system 则重解析 palette。"""
        if self.theme_name.value != "system":
            return  # 用户选了固定主题, 不跟随
        try:
            self.palette = get_palette(self.theme_name)
            self._apply_theme()
            self._refresh_display()
        except Exception:
            log.debug("系统主题跟随重解析失败", exc_info=True)

    def _cycle_theme(self) -> None:
        """切换到下一个主题。"""
        self.theme_name = next_theme(self.theme_name)
        self.palette = get_palette(self.theme_name)
        self._apply_theme()
        self._refresh_display()
        self.theme_changed.emit(self.theme_name.value)
        self._toast_host.show(
            tr("主题已切换: {theme}").format(theme=self.theme_name.value), severity="info"
        )

    # ==================================================================
    # 事件处理
    # ==================================================================

    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip().lower()
        # Phase 4 Task 19.3: 搜索对所有 Tab 生效 (待办/文件/会话)
        self._refresh_display()

    def _on_filter_changed(self) -> None:
        self._priority_filter = self._pri_filter.currentData()
        self._refresh_display()

    def _on_sort_changed(self) -> None:
        self._sort_order = self._sort.currentData()
        self._refresh_display()

    def _on_tab_changed(self, idx: int) -> None:
        self._stack.setCurrentIndex(idx)
        # Phase 4 Task 19.3: 搜索对所有 Tab 启用 (文件/会话也支持关键词搜索);
        # 优先级筛选/排序仅对待办 Tab 有意义
        is_todo = idx == self._TAB_TODO
        self._search.setEnabled(True)  # 所有 Tab 都可搜
        self._pri_filter.setEnabled(is_todo)
        self._sort.setEnabled(is_todo)
        # Phase 4 Task 18.3: 切换 Tab 时清除批量选择
        if not is_todo and hasattr(self._renderer, "clear_selection"):
            self._renderer.clear_selection()
        self._refresh_display()

    def _on_refresh_clicked(self) -> None:
        """用户点击刷新按钮。"""
        self._is_refreshing = True
        self._refresh_btn.setEnabled(False)
        self._set_status(tr("刷新中…"), sticky=0)
        self._update_overview()
        self.refresh_requested.emit()

    def _launch_wechat_from_ui(self) -> None:
        """从空状态按钮后台拉起微信, 避免阻塞 UI。"""
        if self._wechat_launching:
            return
        self._wechat_launching = True
        self._set_status(tr("正在启动微信…"), sticky=3.0)

        def _run() -> None:
            try:
                from silo.core.config import load_settings
                from silo.platform.companion import ensure_wechat_running

                settings = load_settings()
                ok = ensure_wechat_running(
                    settings.wechat_companion,
                    progress=self._status_relay.forward,
                )
                self._status_relay.forward(
                    tr("微信已启动") if ok else tr("微信启动失败")
                )
            except Exception:
                log.exception("从 UI 启动微信失败")
                self._status_relay.forward(tr("微信启动失败"))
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
            return tr("刷新中 · 正在读取与分析消息"), self.palette.blue
        if self._wechat_offline:
            return tr("微信未运行 · 当前展示历史数据"), self.palette.yellow
        result = self._last_result
        if result is not None:
            if result.skipped:
                if "already in progress" in (result.error or ""):
                    return tr("刷新中 · 上一轮仍在进行"), self.palette.blue
                return tr("已跳过 · 数据源暂不可用"), self.palette.yellow
            if result.error and not result.ok:
                return tr("刷新失败 · {error}").format(error=self._short_error(result.error)), self.palette.red
            if result.error:
                return tr("已刷新 · {error}").format(error=self._short_error(result.error)), self.palette.yellow
            if result.finished_at:
                return tr("已刷新 · {time}").format(time=format_relative(result.finished_at)), self.palette.green
        if self._last_refresh_ts:
            return tr("已刷新 · {time}").format(time=format_relative(self._last_refresh_ts)), self.palette.green
        return tr("待刷新 · 点击右上角刷新"), self.palette.text_dim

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

    def show_undo_toast(self, *, message: str, on_undo: object) -> None:
        """Phase 4 Task 18.2: 显示带"撤销"按钮的 Toast (5 秒内点击恢复)。

        Args:
            message: Toast 文本 (如 "已删除: 交报告")。
            on_undo: 撤销回调 (无参 callable), 点击"撤销"时调用。
        """
        try:
            self._toast_host.show(
                message,
                severity="info",
                action_text=tr("撤销"),
                on_action=on_undo,  # type: ignore[arg-type]
            )
        except Exception:
            log.debug("撤销 Toast 显示失败", exc_info=True)

    def _refresh_display_impl(self) -> None:
        # 渲染逻辑委托给 ListRenderer (渲染层拆分, 见 ui/list_renderer.py)
        ctx = RenderContext(
            repo=self.repo,
            palette=self.palette,
            wechat_offline=bool(self._wechat_offline),
            search_text=self._search_text,
            sort_order=self._sort_order,
            priority_filter=self._priority_filter,
        )
        cb = RenderCallbacks(
            on_clear_filters=self._clear_filters,
            on_refresh_clicked=self._on_refresh_clicked,
            on_launch_wechat=self._launch_wechat_from_ui,
            on_open_quick_add=self._open_quick_add,
            on_reconnect=self._open_reconnect_wizard,
        )
        idx = self._stack.currentIndex()
        if idx == self._TAB_TODO:
            self._renderer.render_todos(ctx, cb)
        elif idx == self._TAB_FILE:
            self._renderer.render_files(ctx, cb)
        else:
            self._renderer.render_sessions(ctx, cb)
        self._update_overview()
        # 更新状态栏计数
        try:
            open_n = self.repo.count_todos(status=TodoStatus.OPEN)
            self._count_label.setText(tr("● {n} 个待办").format(n=open_n))
            color = self.palette.red if open_n > 0 else self.palette.text_faint
            self._count_label.setStyleSheet(
                f"color: {color}; font-size: {TOKENS.fs_sm}px; "
                f"border: none; background: transparent; font-weight: {TOKENS.fw_medium};"
            )
        except Exception:
            log.debug("更新计数失败", exc_info=True)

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
            self._status_label.setText(
                tr("上次刷新 {time}").format(time=format_relative(self._last_refresh_ts))
            )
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
                tr("AI 助手需要先配置模型。"),
                severity="warning",
                action_text=tr("打开设置"),
                on_action=self._open_settings,
            )
            return
        try:
            from silo.ui.dialogs.ai_assistant import AIAssistantDialog

            dlg = AIAssistantDialog(self._agent_engine, parent=self)
            dlg.exec()
        except Exception:
            log.exception("AI 助手对话框打开失败")
            self._toast_host.show(tr("AI 助手打开失败"), severity="error")

    def _on_ai_btn_clicked(self) -> None:
        """AI 助手按钮点击: LLM 不可用弹诊断对话框, 可用则打开 AI 助手。

        实现说明: 不用 setEnabled(False) (会丢失 click 信号, 用户无法触发诊断),
        而是保持 enabled, 在 click 槽里检测状态。
        """
        if self._llm_available is False:
            # LLM 不可用 → 弹诊断对话框
            self._open_llm_diagnostics()
            return
        # LLM 可用 (或未检测) → 正常打开 AI 助手
        self._open_ai_assistant()

    def _open_llm_diagnostics(self) -> None:
        """打开 LLM 诊断对话框。"""
        try:
            from silo.core.config import load_settings
            from silo.ui.dialogs.llm_diagnostics import LLMDiagnosticsDialog

            try:
                settings = load_settings()
            except Exception:  # 配置加载失败用 None (诊断对话框兜底)
                settings = None
            dlg = LLMDiagnosticsDialog(settings=settings, parent=self)
            dlg.exec()
            # 诊断对话框关闭后重新检测 AI 按钮状态 (用户可能已修复)
            self._update_ai_button_state()
        except Exception:
            log.exception("LLM 诊断对话框打开失败")
            self._toast_host.show(tr("诊断对话框打开失败"), severity="error")

    def _open_reconnect_wizard(self) -> None:
        """打开数据源重连向导对话框。

        从微信离线 banner 的"重连"按钮触发, 弹出 :class:`ReconnectWizard`
        让用户检测健康状态并尝试一键修复。
        """
        try:
            from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

            # 尝试拿到当前微信数据源实例 (从 scheduler 装配的 data_sources)
            wechat_ds = None
            try:
                for ds in getattr(self.scheduler, "data_sources", []) or []:
                    if getattr(ds, "meta", None) and ds.meta().id == "wechat":
                        wechat_ds = ds
                        break
            except Exception:
                log.debug("获取微信数据源实例失败", exc_info=True)

            dlg = ReconnectWizard(data_source=wechat_ds, parent=self)
            dlg.exec()
            # 关闭后触发一次离线状态探测 + 刷新 (用户可能已修复)
            self._refresh_offline_state()
            self.refresh_requested.emit()
        except Exception:
            log.exception("重连向导打开失败")
            self._toast_host.show(tr("重连向导打开失败"), severity="error")

    def _update_ai_button_state(self) -> None:
        """检测 LLM 可用性, 更新 AI 按钮状态 (后台线程, 非阻塞)。

        - 可用: 按钮 enabled, tooltip="AI 助手"
        - 不可用: 按钮 enabled (保持可点击以触发诊断),
                  tooltip="AI 助手不可用 — 点击诊断", 图标变灰
        - 检测中: 不改状态 (避免闪烁)

        检测在后台线程跑 (2s 超时), 结果通过信号回主线程。
        """
        # 已有探测在跑 → 不重复启动
        if self._llm_probe is not None and self._llm_probe.isRunning():
            return
        probe = _LLMProbe(self)
        probe.finished_signal.connect(self._on_llm_probe_result)
        self._llm_probe = probe
        probe.start()

    def _on_llm_probe_result(self, available: bool) -> None:
        """LLM 探测完成槽 (主线程)。"""
        self._set_llm_available(available)

    def _on_llm_tick(self) -> None:
        """LLM 状态轮询槽: 触发一次后台探测 (不阻塞主线程)。"""
        self._update_ai_button_state()

    def _set_llm_available(self, available: bool) -> None:
        """更新 LLM 可用状态 + AI 按钮视觉态。

        Args:
            available: True=可用, False=不可用
        """
        if self._llm_available == available:
            return
        self._llm_available = available
        if available:
            self._ai_btn.setToolTip(tr("AI 助手"))
            # 恢复默认色 (用 palette.text)
            with contextlib.suppress(Exception):
                self._ai_btn.update_color(self.palette.text)
        else:
            self._ai_btn.setToolTip(tr("AI 助手不可用 — 点击诊断"))
            # 灰显 (用 palette.text_faint)
            with contextlib.suppress(Exception):
                self._ai_btn.update_color(self.palette.text_faint)

    def _open_quick_add(self) -> None:
        """打开快速新增待办对话框。"""
        dlg = _QuickAddDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        title, detail, due, priority = dlg.values()
        if not title:
            self._toast_host.show(tr("待办内容不能为空"), severity="warning")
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
                self._toast_host.show(
                    tr("已新增: {title}").format(title=result.title), severity="success"
                )
            else:
                self._toast_host.show(tr("待办已存在"), severity="info")
        except Exception:
            log.exception("快速新增待办失败")
            self._toast_host.show(tr("新增待办失败"), severity="error")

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
                    self._toast_host.show(tr("设置已保存并即时生效"), severity="success")
        except Exception:
            log.exception("打开设置对话框失败")
            self._toast_host.show(tr("设置对话框打开失败"), severity="error")

    # ==================================================================
    # 刷新完成回调
    # ==================================================================

    def _on_analysis_progress(self, done: int, total: int) -> None:
        """主线程槽: 分析进度 -> 状态栏显示 "分析中 done/total"。"""
        self._last_analysis = (done, total)
        self._set_status(tr("分析中 {done}/{total}").format(done=done, total=total), sticky=3.0)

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
            self._set_status(
                tr("✨ 新增 {n} 个待办").format(n=result.todos_added), sticky=3.0
            )
            self._toast_host.show(
                tr("新增 {n} 个待办").format(n=result.todos_added), severity="success"
            )
            # 降级提示: LLM 不可用时, 待办由规则层提取, 提示用户
            if self._llm_available is False:
                self._set_status(tr("LLM 不可用, 已降级到规则层提取"), sticky=5.0)
                self._toast_host.show(
                    tr("AI 分析不可用, 已使用基础规则提取待办"),
                    severity="info",
                )
        elif result.skipped:
            if "already in progress" in (result.error or ""):
                self._set_status(tr("刷新仍在进行"), sticky=2.0)
                self._toast_host.show(tr("上一轮刷新还没结束"), severity="info")
            else:
                self._set_status(tr("已跳过 · 数据源暂不可用"), sticky=3.0)
                self._toast_host.show(
                    tr("微信未运行, 当前展示历史数据"), severity="warning"
                )
        elif result.error:
            if result.ok:
                self._set_status(tr("⚠ 已刷新, 但部分数据源异常"), sticky=3.0)
                self._toast_host.show(self._short_error(result.error, 48), severity="warning")
            else:
                self._set_status(tr("⚠ 刷新失败"), sticky=3.0)
                self._toast_host.show(self._short_error(result.error, 48), severity="error")
        else:
            self._set_status(tr("✓ 已刷新"), sticky=2.0)

    # ==================================================================
    # 语言热重载 (Phase 4)
    # ==================================================================

    def _on_config_changed(self, **_kwargs: object) -> None:
        """配置变更事件槽: 检测 language 是否变化, 变化则热重载。

        通过 ``EventType.CONFIG_CHANGED`` 订阅, 在主线程执行 (事件总线同步分发,
        设置对话框本身在主线程 publish)。
        """
        try:
            from silo.core.config import load_settings

            new_lang = load_settings().language
        except Exception:
            log.debug("CONFIG_CHANGED: 读取 language 失败", exc_info=True)
            return
        if new_lang == self._current_language:
            return
        log.info("语言切换: %s -> %s, 触发热重载", self._current_language, new_lang)
        self._current_language = new_lang
        try:
            from PySide6.QtWidgets import QApplication

            from silo.ui.i18n import reload_translator

            app = QApplication.instance()
            if app is not None:
                reload_translator(app, new_lang)
        except Exception:
            log.debug("reload_translator 失败", exc_info=True)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        """热重载: 切换语言后重新设置所有 UI 文本 (不重建控件)。

        Qt 不支持运行时自动刷新已显示控件的文本, 必须手动 setText/setToolTip
        每个用 tr() 包裹过的字符串。本方法集中处理主窗口所有静态文本,
        动态文本 (列表卡片) 通过 ``_refresh_display()`` 重渲染更新。

        线程安全: 必须在主线程调用 (Qt widget 操作限制)。
        """
        # 窗口标题
        self.setWindowTitle(tr("思路 Silo"))

        # 页面标题
        if hasattr(self, "_page_title"):
            self._page_title.setText(tr("思路 Silo"))

        # 指标标题 (待办/逾期/今日/文件/状态)
        for key, label in getattr(self, "_metric_titles", {}).items():
            label.setText(tr(key))

        # 按钮 tooltip + accessible 名
        if hasattr(self, "_theme_btn"):
            self._theme_btn.setToolTip(tr("切换主题 (Ctrl+T)"))
        if hasattr(self, "_quick_add_btn"):
            self._quick_add_btn.setToolTip(tr("新增待办"))
        if hasattr(self, "_refresh_btn"):
            self._refresh_btn.setToolTip(tr("立即刷新 (Ctrl+R)"))
        if hasattr(self, "_ai_btn"):
            # AI 按钮 tooltip 取决于 LLM 可用状态
            if getattr(self, "_llm_available", None) is False:
                self._ai_btn.setToolTip(tr("AI 助手不可用 — 点击诊断"))
            else:
                self._ai_btn.setToolTip(tr("AI 助手"))
        if hasattr(self, "_settings_btn"):
            self._settings_btn.setToolTip(tr("设置"))
            self._settings_btn.setAccessibleName(tr("设置按钮"))

        # 搜索框 placeholder
        if hasattr(self, "_search"):
            self._search.setPlaceholderText(tr("搜索待办标题、内容、来源"))

        # 筛选下拉框 (保持当前选中项, 只更新 itemText)
        if hasattr(self, "_pri_filter"):
            pri_items = [tr("全部"), tr("高 优先级"), tr("中 优先级"), tr("低 优先级")]
            cur_data = self._pri_filter.currentData()
            for i, text in enumerate(pri_items):
                if i < self._pri_filter.count():
                    self._pri_filter.setItemText(i, text)
            # 保持选中
            if cur_data:
                idx = self._pri_filter.findData(cur_data)
                if idx >= 0:
                    self._pri_filter.setCurrentIndex(idx)
            self._pri_filter.setToolTip(tr("按优先级筛选"))

        # 排序下拉框
        if hasattr(self, "_sort"):
            sort_items = [tr("按优先级"), tr("按时间"), tr("按截止")]
            cur_data = self._sort.currentData()
            for i, text in enumerate(sort_items):
                if i < self._sort.count():
                    self._sort.setItemText(i, text)
            if cur_data:
                idx = self._sort.findData(cur_data)
                if idx >= 0:
                    self._sort.setCurrentIndex(idx)
            self._sort.setToolTip(tr("排序方式"))

        # Tab 标题
        if hasattr(self, "_tabbar"):
            self._tabbar.setTabText(self._TAB_TODO, tr("待办"))
            self._tabbar.setTabText(self._TAB_FILE, tr("文件"))
            self._tabbar.setTabText(self._TAB_SESSION, tr("会话"))

        # 触发列表重渲染 (更新卡片文本)
        self._refresh_display()

        # 托盘菜单重建 (如果有)
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                tray = app.property("_tray")
                if tray is not None and hasattr(tray, "retranslate_ui"):
                    tray.retranslate_ui()
        except Exception:
            log.debug("托盘菜单重建失败", exc_info=True)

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
