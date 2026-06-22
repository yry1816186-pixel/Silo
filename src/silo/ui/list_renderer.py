"""列表区渲染器 — 从 :mod:`silo.ui.main_window` 拆出的渲染逻辑集中点。

把"待办 / 文件 / 会话"三个 tab 的列表渲染 (~400 行) 从 1522 行的
:class:`~silo.ui.main_window.MainWindow` 上帝对象里剥离出来, 通过显式的
:data:`RenderContext` (纯数据) + :data:`RenderCallbacks` (用户操作回调) +
两个信号引用解耦。MainWindow 不再持有渲染细节, 只负责装配和事件路由。

设计约束
    - 列表区是 :class:`QStackedWidget` (每 tab 一页, 每页是带 ``content_layout``
      的 scroll area), 故 renderer 持有 ``stack`` 引用而非单个 layout。
    - ``todo_action`` / ``file_action`` 信号由 MainWindow 定义并被
      :mod:`silo.app` 连接, 故 renderer 只持有信号引用并 emit, 不自行声明。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from PySide6.QtCore import Qt, SignalInstance
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Priority, Todo, TodoStatus
from silo.core.repository import Repository
from silo.ui.i18n import tr
from silo.ui.themes.manager import TOKENS, Palette, get_palette
from silo.ui.widgets.common import EmptyState, SectionHeader, Skeleton, ToastHost
from silo.ui.widgets.fmt import format_relative, format_size
from silo.ui.widgets.todo_card import TodoCard

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RenderContext:
    """一次渲染所需的全部纯数据输入。"""

    repo: Repository
    palette: Palette
    wechat_offline: bool
    search_text: str
    sort_order: str
    priority_filter: str


@dataclass(frozen=True, slots=True)
class RenderCallbacks:
    """用户在渲染出来的 widget 上的操作回调用, 由 MainWindow 实现。

    渲染层不直接操作数据源或弹 dialog, 只把"用户想做某事"转回主窗口。
    """

    on_clear_filters: Callable[[], None]
    on_refresh_clicked: Callable[[], None]
    on_launch_wechat: Callable[[], None]
    on_open_quick_add: Callable[[], None]
    on_reconnect: Callable[[], None] | None = None


class ListRenderer:
    """列表区渲染器: 待办 / 文件 / 会话三 tab 的渲染逻辑集中点。

    Usage::

        renderer = ListRenderer(stack=self._stack, toast_host=self._toast_host,
                                todo_action=self.todo_action, file_action=self.file_action)
        renderer.render_todos(ctx, cb)
    """

    # P1-6: 主列表分页 — 移除静默硬截断, 超量时尾部置"加载更多"按钮逐批追加。
    _TODO_INITIAL_PAGE = 30  # 单组模式初始渲染数
    _GROUP_INITIAL_PAGE = 15  # 分组模式 (priority + 有 overdue) 每组初始数, 保留高亮 UX
    _TODO_MORE_PAGE = 30  # "加载更多"每次追加的条数

    def __init__(
        self,
        *,
        stack: QStackedWidget,
        toast_host: ToastHost,
        todo_action: SignalInstance,
        file_action: SignalInstance,
        batch_action: SignalInstance | None = None,
    ) -> None:
        self._stack = stack
        self._toast = toast_host
        self._todo_action = todo_action
        self._file_action = file_action
        self._batch_action = batch_action
        self._todo_cards: list[TodoCard] = []
        # Phase 4 Task 18.3: 批量选择状态
        self._selected_ids: set[int] = set()
        self._batch_bar: QWidget | None = None
        # 缓存最近一次 render 的 palette, 供 _make_batch_bar 等异步触发的
        # 渲染使用 (selection_toggled 时无 ctx, 但需用当前主题色, 不能硬编码)
        self._last_palette: Palette = get_palette("midnight")
        # v4: 键盘导航焦点索引 (J/K 移动, E/X 操作); -1 = 无聚焦
        self._focused_idx: int = -1
        # P1-6: 分页状态 (render_todos 时重置; load_more 时追加)
        self._todo_sections: list[tuple[str, str, list[Todo]]] = []
        self._section_shown: list[int] = []
        self._last_todo_ctx: RenderContext | None = None

    # ------------------------------------------------------------------
    # 三个 tab 的公开入口
    # ------------------------------------------------------------------

    # v4: 键盘导航 (J/K/E/X) — 高效用户 vim 风格操作单条待办
    def focused_todo_id(self) -> int | None:
        """当前键盘聚焦的待办 id (无聚焦或卡片不存在返回 None)。"""
        if 0 <= self._focused_idx < len(self._todo_cards):
            card = self._todo_cards[self._focused_idx]
            return card.todo.id
        return None

    def move_focus(self, delta: int) -> None:
        """移动键盘焦点 (delta = +1 下移 / -1 上移), 并滚动到可见。

        越界时夹紧到首/末。无卡片时不操作。
        """
        if not self._todo_cards:
            return
        old = self._focused_idx
        self._focused_idx = max(0, min(len(self._todo_cards) - 1, self._focused_idx + delta))
        if old == self._focused_idx:
            return
        self._apply_focus_visual()

    def _apply_focus_visual(self) -> None:
        """把焦点框应用到当前 _focused_idx 指向的卡片 (其余清除)。"""
        from PySide6.QtWidgets import QScrollArea

        for i, card in enumerate(self._todo_cards):
            card.setProperty("kb_focused", i == self._focused_idx)
            # 触发样式刷新 (property 选择器需 polish)
            card.style().unpolish(card)
            card.style().polish(card)
        # 滚动到聚焦卡片
        if 0 <= self._focused_idx < len(self._todo_cards):
            target = self._todo_cards[self._focused_idx]
            try:
                scroll = self._stack.currentWidget()
                if isinstance(scroll, QScrollArea):
                    scroll.ensureWidgetVisible(target)
            except Exception:
                log.debug("键盘导航滚动失败 (非致命)", exc_info=True)
            # 把键盘焦点也给卡片 (让 Tab 能进到按钮)
            target.setFocus()

    def clear_focus(self) -> None:
        """清除键盘焦点 (切换 Tab / 重渲染后调用)。"""
        if self._focused_idx == -1:
            return
        self._focused_idx = -1
        self._apply_focus_visual()

    def act_on_focused(self, action: str) -> bool:
        """对聚焦的待办执行操作 (E=完成 / X=忽略)。

        Returns:
            True 如果有聚焦卡片且发了信号; False 无聚焦。
        """
        tid = self.focused_todo_id()
        if tid is None:
            return False
        if action == "done":
            self._todo_action.emit(tid, "done")
        elif action == "dismiss":
            self._todo_action.emit(tid, "dismiss")
        else:
            return False
        return True

    def render_todos(self, ctx: RenderContext, cb: RenderCallbacks) -> None:
        self._clear_list()
        # v4: 重渲染后清除键盘焦点 (卡片索引已失效)
        self.clear_focus()
        # 缓存当前 palette, 供 _make_batch_bar 等异步渲染用 (修硬编码 bug)
        self._last_palette = ctx.palette
        # Bug 修复: 微信离线时顶部置顶离线 banner (提示以下为历史数据)
        if ctx.wechat_offline:
            self._add_offline_banner(ctx.palette, cb)
        todos = ctx.repo.list_todos(status=(TodoStatus.OPEN,), limit=100)

        # 筛选
        if ctx.priority_filter != "all":
            pri_map = {
                "high": Priority.HIGH,
                "medium": Priority.MEDIUM,
                "low": Priority.LOW,
            }
            want = pri_map.get(ctx.priority_filter)
            if want is not None:
                todos = [t for t in todos if t.priority == want]

        # 搜索
        if ctx.search_text:
            q = ctx.search_text
            todos = [
                t
                for t in todos
                if q in t.title.lower()
                or q in (t.detail or "").lower()
                or q in (t.source_chat or "").lower()
            ]

        # 排序
        if ctx.sort_order == "time":
            todos.sort(key=lambda t: -(t.source_msg_ts or 0))
        elif ctx.sort_order == "due":
            todos.sort(key=lambda t: t.due_at if t.due_at else float("inf"))
        else:  # priority
            todos.sort(key=lambda t: (t.priority, -(t.source_msg_ts or 0), t.due_at or 0))

        if not todos:
            if ctx.search_text or ctx.priority_filter != "all":
                self._add_empty_state(
                    ctx.palette,
                    "empty-search",
                    tr("没有匹配的待办"),
                    tr("当前筛选下没有结果。"),
                    action_text=tr("清除筛选"),
                    on_action=cb.on_clear_filters,
                )
            elif ctx.wechat_offline:
                self._add_empty_state(
                    ctx.palette,
                    "empty-error",
                    tr("微信未运行"),
                    tr("以下列表不会继续更新。"),
                    action_text=tr("启动微信"),
                    on_action=cb.on_launch_wechat,
                )
            else:
                self._add_empty_state(
                    ctx.palette,
                    "empty-todos",
                    tr("暂无待办"),
                    tr("当前没有需要处理的事项。"),
                    action_text=tr("新增待办"),
                    on_action=cb.on_open_quick_add,
                )
            return

        # P1-6: 分节 + 分页渲染 (移除静默硬截断, 超量尾部置"加载更多"按钮)
        overdue = [t for t in todos if t.is_overdue]
        if overdue and ctx.sort_order == "priority":
            rest = [t for t in todos if not t.is_overdue]
            sections: list[tuple[str, str, list[Todo]]] = [
                (tr("逾期 / 紧急"), "alert-triangle", overdue)
            ]
            if rest:
                # Bug 修复: 微信离线时标注'历史', 让用户清楚这不是实时数据
                rest_label = tr("历史待办") if ctx.wechat_offline else tr("其他待办")
                sections.append((rest_label, "list-checks", rest))
            initial_page = self._GROUP_INITIAL_PAGE
        else:
            label = tr("历史待办") if ctx.wechat_offline else tr("待办任务")
            sections = [(label, "list-checks", todos)]
            initial_page = self._TODO_INITIAL_PAGE

        # 缓存分页上下文, 供"加载更多"追加; 重置每节已渲染计数
        self._last_todo_ctx = ctx
        self._todo_sections = sections
        self._section_shown = [0] * len(sections)
        for i in range(len(sections)):
            self._render_todo_section(i, initial_page, append_header=True)

    def _render_todo_section(
        self, section_idx: int, count: int, *, append_header: bool
    ) -> None:
        """P1-6: 渲染某一分节的下一批卡片 (初始或"加载更多"追加)。

        ``append_header=True`` 时先加 SectionHeader (首次渲染); 追加时不重复加。
        超量时在本节末尾置"加载更多"按钮 (objectName 标记节序号, 供点击时定位)。
        """
        if self._last_todo_ctx is None:
            return
        ctx = self._last_todo_ctx
        title, icon, items = self._todo_sections[section_idx]
        start = self._section_shown[section_idx]
        end = min(start + count, len(items))
        if append_header:
            self._add_section(ctx.palette, title, icon=icon, count=len(items))
        for td in items[start:end]:
            self._add_todo_card(ctx, td)
        self._section_shown[section_idx] = end
        remaining = len(items) - end
        if remaining > 0:
            self._add_load_more_button(section_idx, remaining)

    def _add_load_more_button(self, section_idx: int, remaining: int) -> None:
        """在本节末尾置"加载更多"按钮 (显示剩余条数, 点击追加下一批)。"""
        btn = QPushButton(tr("加载更多 (还有 {n} 项)").format(n=remaining))
        btn.setObjectName(f"load_more_{section_idx}")
        btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        btn.setAccessibleName(tr("加载更多待办 (剩余 {n} 项)").format(n=remaining))
        btn.clicked.connect(lambda checked=False, idx=section_idx: self._on_load_more(idx))
        self._add_widget_to_list(btn)

    def _on_load_more(self, section_idx: int) -> None:
        """点击"加载更多": 移除本节旧按钮, 追加下一批卡片 (可能再置新按钮)。"""
        self._remove_load_more_button(section_idx)
        self._render_todo_section(section_idx, self._TODO_MORE_PAGE, append_header=False)

    def _remove_load_more_button(self, section_idx: int) -> None:
        """从 layout 中移除指定节的"加载更多"按钮 (追加前清理, 避免重复按钮)。"""
        layout = self._current_content_layout()
        target = f"load_more_{section_idx}"
        for i in range(layout.count()):
            item = layout.itemAt(i)
            widget = item.widget() if item is not None else None
            if isinstance(widget, QPushButton) and widget.objectName() == target:
                layout.takeAt(i)
                widget.setParent(None)
                widget.deleteLater()
                return

    def render_files(self, ctx: RenderContext, cb: RenderCallbacks) -> None:
        self._clear_list()
        files = ctx.repo.list_pending_files(limit=50)
        # Phase 4 Task 19.3: 关键词搜索 (文件名/发送者/来源聊天)
        if ctx.search_text:
            q = ctx.search_text
            files = [
                f
                for f in files
                if q in (f.file_name or "").lower()
                or q in (f.sender or "").lower()
                or q in (f.source_chat or "").lower()
            ]
        if not files:
            self._add_empty_state(
                ctx.palette,
                "empty-files",
                tr("暂无待处理文件"),
                tr("当前没有待处理文件。"),
                action_text=tr("立即刷新"),
                on_action=cb.on_refresh_clicked,
            )
            return
        total = ctx.repo.count_pending_files()
        self._add_section(ctx.palette, tr("待处理文件"), icon="paperclip", count=total)

        for f in files[:20]:
            self._add_widget_to_list(self._make_file_row(ctx.palette, f))

    def render_sessions(self, ctx: RenderContext, cb: RenderCallbacks) -> None:
        self._clear_list()
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        sessions = ctx.repo.sessions_since(today_start)
        if not sessions:
            self._add_empty_state(
                ctx.palette,
                "empty-sessions",
                tr("今天还没有会话"),
                tr("今天还没有可展示的会话摘要。"),
                action_text=tr("立即刷新"),
                on_action=cb.on_refresh_clicked,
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
        # Phase 4 Task 19.3: 关键词搜索 (聊天名/wxid/摘要)
        if ctx.search_text:
            q = ctx.search_text
            sorted_sessions = [
                s
                for s in sorted_sessions
                if q in (getattr(s, "source_chat", "") or "").lower()
                or q in (getattr(s, "source_wxid", "") or "").lower()
                or q in (getattr(s, "summary", "") or "").lower()
            ]

        self._add_section(
            ctx.palette, tr("今日会话"), icon="message-square", count=len(sorted_sessions)
        )
        for s in sorted_sessions[:15]:
            icon = "👥" if getattr(s, "is_group", False) else "💬"
            name = getattr(s, "source_chat", "") or getattr(s, "source_wxid", "")
            if len(name) > 20:
                name = name[:20] + "…"
            subtitle_parts = [
                tr("{n} 条消息").format(n=getattr(s, "msg_count", 0)),
                tr("{n} 人发言").format(n=getattr(s, "sender_count", 0)),
            ]
            snippet = getattr(s, "snippet", "")
            row = self._make_meta_row(
                ctx.palette,
                icon=icon,
                title=name,
                subtitle=" · ".join(subtitle_parts),
                extra=snippet,
            )
            self._add_widget_to_list(row)

    # ------------------------------------------------------------------
    # 卡片 / 行构造
    # ------------------------------------------------------------------

    def _add_todo_card(self, ctx: RenderContext, td: Todo) -> None:
        card = TodoCard(td, ctx.palette)
        # Bug 修复: 微信离线时灰显历史卡片 (透明度降到 55%)
        if ctx.wechat_offline:
            eff = QGraphicsOpacityEffect(card)
            eff.setOpacity(0.55)
            card.setGraphicsEffect(eff)
        card.done_clicked.connect(lambda tid: self._todo_action.emit(tid, "done"))
        card.dismiss_clicked.connect(lambda tid: self._todo_action.emit(tid, "dismiss"))
        card.view_context_clicked.connect(lambda tid: self._todo_action.emit(tid, "view"))
        card.copy_clicked.connect(lambda tid: self._todo_action.emit(tid, "copy"))
        # Phase 4 Task 18: 编辑 / 删除接线
        card.edit_clicked.connect(lambda tid: self._todo_action.emit(tid, "edit"))
        card.delete_clicked.connect(lambda tid: self._todo_action.emit(tid, "delete"))
        # Phase 4 Task 18.3: 批量选择
        card.selection_toggled.connect(self._on_selection_toggled)
        card.postpone_clicked.connect(self._on_postpone)
        self._todo_cards.append(card)
        self._add_widget_to_list(card)

    def _on_selection_toggled(self, todo_id: int, selected: bool) -> None:
        """Phase 4 Task 18.3: 卡片选中态变化时更新选中集合 + 批量工具栏。"""
        if selected:
            self._selected_ids.add(todo_id)
        else:
            self._selected_ids.discard(todo_id)
        self._update_batch_bar()

    def _update_batch_bar(self) -> None:
        """根据选中数量显示/隐藏批量操作工具栏。"""
        # 先移除旧的 batch bar
        if self._batch_bar is not None:
            self._batch_bar.setParent(None)
            self._batch_bar.deleteLater()
            self._batch_bar = None

        if not self._selected_ids or self._batch_action is None:
            return
        if self._stack.currentIndex() != 0:  # 仅待办 Tab 显示
            return

        self._batch_bar = self._make_batch_bar()
        # 插到列表最顶部 (offline banner 之后, section 之前)
        layout = self._current_content_layout()
        layout.insertWidget(0, self._batch_bar)

    def _make_batch_bar(self) -> QWidget:
        """构造批量操作工具栏 (完成/忽略/推迟/导出)。

        用 ``self._last_palette`` (最近一次 render_todos 缓存的主题色),
        保证非 midnight 主题下颜色正确。修硬编码 ``get_palette("midnight")`` bug。
        """
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

        p = self._last_palette  # 修: 用当前主题色, 不再硬编码 midnight
        bar = QFrame()
        bar.setObjectName("batchBar")
        bar.setAccessibleName(tr("批量操作工具栏"))
        bar.setAccessibleDescription(tr("对选中的待办执行批量操作"))
        bar.setStyleSheet(
            f"QFrame#batchBar {{ background-color: {p.accent}; border-radius: 6px; padding: 6px; }}"
        )
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        count_lbl = QLabel(tr("已选 {n} 项").format(n=len(self._selected_ids)))
        count_lbl.setStyleSheet("color: white; font-weight: bold;")
        count_lbl.setAccessibleName(tr("已选计数"))
        layout.addWidget(count_lbl)
        layout.addStretch()

        # 2.1: 批量按钮的 accessibleName (语义化, 不只是 "完成")
        batch_acc_names = {
            "batch_done": tr("批量标记完成"),
            "batch_dismiss": tr("批量忽略"),
            "batch_postpone": tr("批量推迟 1 小时"),
            "batch_export": tr("批量导出"),
            "batch_clear": tr("取消选择"),
        }
        for action, label in [
            ("batch_done", tr("✓ 完成")),
            ("batch_dismiss", tr("✕ 忽略")),
            ("batch_postpone", tr("⏰ 推迟 1h")),
            ("batch_export", tr("📋 导出")),
            ("batch_clear", tr("取消选择")),
        ]:
            btn = QPushButton(label)
            btn.setObjectName("ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setAccessibleName(batch_acc_names.get(action, label))
            btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            btn.clicked.connect(lambda checked=False, a=action: self._emit_batch(a))
            layout.addWidget(btn)
        return bar

    def _emit_batch(self, action: str) -> None:
        """发出批量操作信号 (带选中 id 列表); 'batch_clear' 清除选择。"""
        if action == "batch_clear":
            self.clear_selection()
            return
        if self._batch_action is not None:
            ids = sorted(self._selected_ids)
            self._batch_action.emit(ids, action)

    def clear_selection(self) -> None:
        """清除所有卡片选中态 (批量操作后或切换 Tab 时调用)。"""
        for card in self._todo_cards:
            if card.selected:
                card.set_selected(False)
        self._selected_ids.clear()
        self._update_batch_bar()

    def _on_postpone(self, todo_id: int, hours: int) -> None:
        """推迟待办: 通过 todo_action 信号传出, app.py 负责落库。"""
        self._todo_action.emit(todo_id, f"postpone:{hours}")

    def _make_file_row(self, palette: Palette, file_item) -> QWidget:  # type: ignore[no-untyped-def]
        """文件列表行: 元信息 + 快速处理操作。"""
        p = palette
        t = TOKENS
        frame = QFrame()
        frame.setObjectName("card")
        frame.setAccessibleName(
            tr("文件卡片: {name}").format(name=file_item.file_name or tr("未命名文件"))
        )
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        layout.setSpacing(t.sp_2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(t.sp_2)

        icon_lbl = QLabel("📄")
        icon_lbl.setStyleSheet("border: none; background: transparent; font-size: 16px;")
        icon_lbl.setAccessibleName(tr("文件图标"))
        top.addWidget(icon_lbl)

        title_lbl = QLabel(file_item.file_name or tr("(未命名文件)"))
        title_lbl.setWordWrap(True)
        title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_base}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        title_lbl.setAccessibleName(tr("文件名: {name}").format(name=file_item.file_name or tr("未命名文件")))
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
        handled_btn = QPushButton(tr("✓ 已处理"))
        handled_btn.setObjectName("primary")
        handled_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        handled_btn.setAccessibleName(
            tr("标记已处理: {name}").format(name=file_item.file_name or tr("文件"))
        )
        handled_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        handled_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "handled")
        )
        actions.addWidget(handled_btn)

        dismiss_btn = QPushButton(tr("忽略"))
        dismiss_btn.setObjectName("ghost")
        dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        dismiss_btn.setAccessibleName(
            tr("忽略文件提醒: {name}").format(name=file_item.file_name or tr("文件"))
        )
        dismiss_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        dismiss_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "dismissed")
        )
        actions.addWidget(dismiss_btn)

        # Phase 4 Task 19.2: 打开文件 / 在文件夹中显示
        open_btn = QPushButton(tr("📂 打开"))
        open_btn.setObjectName("ghost")
        open_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        open_btn.setAccessibleName(
            tr("打开文件: {name}").format(name=file_item.file_name or tr("文件"))
        )
        open_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        open_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "open")
        )
        actions.addWidget(open_btn)

        reveal_btn = QPushButton(tr("📁 文件夹"))
        reveal_btn.setObjectName("ghost")
        reveal_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        reveal_btn.setAccessibleName(
            tr("在文件夹中显示: {name}").format(name=file_item.file_name or tr("文件"))
        )
        reveal_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        reveal_btn.clicked.connect(
            lambda checked=False, fid=file_item.id or 0: self._on_file_action(fid, "reveal")
        )
        actions.addWidget(reveal_btn)
        layout.addLayout(actions)
        return frame

    def _on_file_action(self, file_id: int, action: str) -> None:
        """文件快速操作: 写库交给 app.py, 渲染层负责反馈 toast。"""
        if file_id <= 0:
            return
        self._file_action.emit(file_id, action)
        if action == "handled":
            self._toast.show(tr("文件已标记处理"), severity="success")
        else:
            self._toast.show(tr("文件提醒已忽略"), severity="info")

    def _make_meta_row(
        self,
        palette: Palette,
        *,
        icon: str,
        title: str,
        subtitle: str = "",
        extra: str = "",
    ) -> QWidget:
        """构造一个简洁的列表行 (图标 + 标题 + 副标题)。"""
        p = palette
        t = TOKENS
        frame = QFrame()
        frame.setObjectName("card")
        frame.setAccessibleName(tr("会话: {title}").format(title=title))
        if subtitle:
            frame.setAccessibleDescription(subtitle)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        layout.setSpacing(2)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(t.sp_2)
        icon_lbl = QLabel(icon)
        icon_lbl.setStyleSheet("border: none; background: transparent; font-size: 16px;")
        icon_lbl.setAccessibleName(tr("会话图标"))
        top.addWidget(icon_lbl)
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_base}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        title_lbl.setWordWrap(True)
        title_lbl.setAccessibleName(tr("会话名: {title}").format(title=title))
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

    # ------------------------------------------------------------------
    # 列表 layout 操作 helper
    # ------------------------------------------------------------------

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

    def _add_section(
        self, palette: Palette, title: str, *, icon: str = "", count: int | None = None
    ) -> None:
        self._add_widget_to_list(SectionHeader(title, icon=icon, count=count, palette=palette))

    def _add_empty_state(
        self,
        palette: Palette,
        icon: str,
        title: str,
        subtitle: str = "",
        *,
        action_text: str = "",
        on_action: Callable[[], None] | None = None,
    ) -> None:
        state = EmptyState(icon, title, subtitle, action_text=action_text, palette=palette)
        if on_action is not None:
            state.action_clicked.connect(on_action)
        self._add_widget_to_list(state)

    def _add_skeletons(self, palette: Palette, n: int = 3) -> None:
        for _ in range(n):
            self._add_widget_to_list(Skeleton(72))

    def _add_offline_banner(self, palette: Palette, cb: RenderCallbacks | None = None) -> None:
        """Bug 修复: 微信离线时置顶的醒目提示条 (含"重连"按钮)。"""
        p = palette
        t = TOKENS
        banner = QFrame()
        banner.setObjectName("offline_banner")
        layout = QHBoxLayout(banner)
        layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        layout.setSpacing(t.sp_2)
        banner.setStyleSheet(
            f"QFrame#offline_banner {{ background-color: {p.bg_elevated}; "
            f"border: 1px solid {p.border_strong}; border-radius: {t.r_sm}; }}"
        )

        label = QLabel(tr("⚠ 微信未运行 · 以下为历史数据 (不会更新)"))
        label.setStyleSheet(
            f"color: {p.yellow}; font-size: {t.fs_sm}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        layout.addWidget(label, 1)

        # 重连按钮 (仅当回调提供时显示)
        if cb is not None and cb.on_reconnect is not None:
            reconnect_btn = QPushButton(tr("重连"))
            reconnect_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            reconnect_btn.setStyleSheet(
                f"QPushButton {{ background-color: {p.accent}; color: {p.bg_elevated}; "
                f"border: none; border-radius: {t.r_sm}; "
                f"padding: 4px 12px; font-size: {t.fs_xs}px; font-weight: {t.fw_medium}; }}"
                f"QPushButton:hover {{ background-color: {p.accent_hover}; }}"
            )
            reconnect_btn.clicked.connect(cb.on_reconnect)
            layout.addWidget(reconnect_btn)

        self._add_widget_to_list(banner)


__all__ = ["ListRenderer", "RenderCallbacks", "RenderContext"]
