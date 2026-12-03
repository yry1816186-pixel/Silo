"""待办卡片组件 (自绘 QWidget)。

v3 设计目标:
    - 清晰的视觉层次: 优先级 chip + 截止倒计时 + 标题 + 元数据 + 操作
    - 逾期待办用红色 chip 警告, 而非仅一个小图标
    - 操作收敛为 "完成" 主按钮 + "更多" 菜单, 避免三按钮挤一行误点
    - 整张卡可点击(查看原文), 右键也能弹菜单 (符合桌面直觉)
    - 复用 :mod:`silo.ui.widgets.common` 的 Chip, 跨主题正确

设计参考原项目 widget.py 的 _render_todo_card, 用 PySide6 重写。
"""

from __future__ import annotations

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Priority, Todo
from silo.ui.i18n import tr
from silo.ui.themes.manager import TOKENS, Palette
from silo.ui.widgets.common import Chip
from silo.ui.widgets.fmt import format_countdown, format_relative


class TodoCard(QFrame):
    """单张待办卡片。

    Signals:
        done_clicked(todo_id): 用户点 "完成"
        dismiss_clicked(todo_id): 用户点 "忽略"
        view_context_clicked(todo_id): 用户点 "查看原文" / 点卡片主体
        postpone_clicked(todo_id, hours): 推迟 N 小时 (1/4/24)
        copy_clicked(todo_id): 复制标题到剪贴板
    """

    done_clicked = Signal(int)
    dismiss_clicked = Signal(int)
    view_context_clicked = Signal(int)
    postpone_clicked = Signal(int, int)
    copy_clicked = Signal(int)
    edit_clicked = Signal(int)  # Phase 4 Task 18.1: 编辑待办
    delete_clicked = Signal(int)  # Phase 4 Task 18.2: 删除待办 (软删除)
    # Phase 4 Task 18.3: 批量选择
    selection_toggled = Signal(int, bool)  # (todo_id, selected)

    def __init__(
        self,
        todo: Todo,
        palette: Palette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.todo = todo
        self.palette = palette
        self.setObjectName("card")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        # Phase 4 Task 18.3: 选中状态 (Ctrl+click 切换)
        self._selected = False
        # 2.1: 卡片整体无障碍属性 (屏幕阅读器念出 "待办卡片: <标题>")
        self.setAccessibleName(tr("待办卡片: {title}").format(title=todo.title))
        self._build_ui()
        # _build_ui 完成后, 用具体元数据补全 description
        self._update_accessible_description()

    def _update_accessible_description(self) -> None:
        """根据待办元数据生成无障碍描述 (优先级 + 截止 + 来源)。"""
        parts: list[str] = []
        pri_text = self._priority_style(self.todo.priority)[1]
        parts.append(tr("优先级 {priority}").format(priority=pri_text))
        if self.todo.due_at:
            parts.append(tr("截止 {due}").format(due=format_countdown(self.todo.due_at)))
        elif self.todo.due_hint:
            parts.append(tr("截止 {due}").format(due=self.todo.due_hint))
        if self.todo.source_chat:
            parts.append(tr("来源 {source}").format(source=self.todo.source_chat))
        self.setAccessibleDescription(" · ".join(parts))

    # ------------------------------------------------------------------
    # 构建
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        p = self.palette
        t = TOKENS
        pri = self.todo.priority

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(t.sp_3, t.sp_2 + 1, t.sp_3, t.sp_2)
        main_layout.setSpacing(t.sp_1 + 2)

        # ---- 第 1 行: chip 标签 (优先级 + 截止 + 来源) ----
        chip_row = QHBoxLayout()
        chip_row.setContentsMargins(0, 0, 0, 0)
        chip_row.setSpacing(6)

        # 优先级 chip
        pri_color, pri_text = self._priority_style(pri)
        pri_chip = Chip(pri_text, color=pri_color)
        pri_chip.setAccessibleName(tr("优先级标签"))
        pri_chip.setAccessibleDescription(tr("优先级: {priority}").format(priority=pri_text))
        chip_row.addWidget(pri_chip)

        # 截止时间 chip (有截止才显示; 逾期用红色)
        due_chip = self._make_due_chip()
        if due_chip is not None:
            due_chip.setAccessibleName(tr("截止时间标签"))
            chip_row.addWidget(due_chip)

        chip_row.addStretch()

        # 置信度 (低置信时显示, 提示用户可能是误判)
        if self.todo.confidence < 0.5:
            doubt_chip = Chip(tr("存疑"), color=p.text_faint, soft=True)
            doubt_chip.setAccessibleName(tr("置信度标签"))
            doubt_chip.setAccessibleDescription(tr("AI 提取置信度较低, 可能是误判"))
            chip_row.addWidget(doubt_chip)

        main_layout.addLayout(chip_row)

        # ---- 第 2 行: 标题 ----
        title_label = QLabel(self.todo.title)
        title_label.setWordWrap(True)
        title_label.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_md}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        title_label.setAccessibleName(tr("待办标题: {title}").format(title=self.todo.title))
        main_layout.addWidget(title_label)

        # ---- 第 3 行: 详情 (有且不重复时) ----
        if self.todo.detail and self.todo.detail != self.todo.title:
            detail_text = self.todo.detail
            if len(detail_text) > 80:
                detail_text = detail_text[:80] + "…"
            detail_label = QLabel(detail_text)
            detail_label.setWordWrap(True)
            detail_label.setStyleSheet(
                f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
                f"border: none; background: transparent;"
            )
            detail_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            detail_label.setAccessibleName(tr("待办详情"))
            main_layout.addWidget(detail_label)

        # ---- 第 4 行: 来源元信息 ----
        meta_parts: list[str] = []
        if self.todo.source_chat:
            name = self.todo.source_chat
            if len(name) > 20:
                name = name[:20] + "…"
            meta_parts.append(name)
        if self.todo.source_msg_ts:
            meta_parts.append(format_relative(self.todo.source_msg_ts))
        if meta_parts:
            meta_label = QLabel("  ·  ".join(meta_parts))
            meta_label.setStyleSheet(
                f"color: {p.text_faint}; font-size: {t.fs_xs}px; "
                f"border: none; background: transparent; padding-top: 2px;"
            )
            meta_label.setAccessibleName(tr("来源元信息"))
            main_layout.addWidget(meta_label)

        # ---- 第 5 行: 操作 ----
        main_layout.addLayout(self._build_action_row())

    def _build_action_row(self) -> QHBoxLayout:
        """底部操作行: 完成 (主) + 忽略 (次, v4 外露) + 原文 + 更多 (菜单)。

        v4 信息架构重做: 把"忽略"从 ⋯ 菜单提到外露按钮 (与完成并排)。
        忽略是第二高频操作 (误报处理), 藏菜单里要点两下, 违背桌面 todo
        应用标准模式 (Todoist/TickTick/Things 都是完成+忽略并排)。
        低频操作 (复制/推迟/编辑/删除) 仍留在 ⋯ 菜单。
        """
        p = self.palette
        t = TOKENS
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(6)
        todo_id = self.todo.id or 0

        # 完成按钮 (主, 绿色)
        done_btn = QPushButton(tr("✓ 完成"))
        done_btn.setObjectName("primary")
        done_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        done_btn.setAccessibleName(tr("标记完成: {title}").format(title=self.todo.title))
        done_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        done_btn.setStyleSheet(
            f"QPushButton#primary {{ background-color: {p.green}; color: {p.text_on_accent}; "
            f"border: none; border-radius: {t.r_xs}; padding: 5px 14px; "
            f"font-weight: {t.fw_semibold}; font-size: {t.fs_sm}px; min-width: 72px; }} "
            f"QPushButton#primary:hover {{ background-color: {_lighten(p.green)}; }}"
        )
        done_btn.clicked.connect(lambda: self.done_clicked.emit(todo_id))
        row.addWidget(done_btn)

        # 忽略按钮 (次, 幽灵 + 红色 hover) — v4 从 ⋯ 菜单外露
        dismiss_btn = QPushButton(tr("✕ 忽略"))
        dismiss_btn.setObjectName("ghost")
        dismiss_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        dismiss_btn.setAccessibleName(tr("忽略此待办: {title}").format(title=self.todo.title))
        dismiss_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        dismiss_btn.setToolTip(tr("不再提醒 (误报点这个)"))
        dismiss_btn.setStyleSheet(
            f"QPushButton#ghost {{ background-color: transparent; color: {p.text_dim}; "
            f"border: 1px solid {p.border}; border-radius: {t.r_xs}; "
            f"padding: 5px 12px; font-size: {t.fs_sm}px; }} "
            f"QPushButton#ghost:hover {{ color: {p.red}; border-color: {p.red}; "
            f"background-color: {_soften_for_btn(p.red)}; }}"
        )
        dismiss_btn.clicked.connect(lambda: self.dismiss_clicked.emit(todo_id))
        row.addWidget(dismiss_btn)

        row.addStretch()

        # 查看原文 (幽灵按钮, 仅在有原文时显示)
        if self.todo.source_msg_ts or self.todo.extracted_from_msg_fp:
            view_btn = QPushButton(tr("💬 原文"))
            view_btn.setObjectName("ghost")
            view_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            view_btn.setAccessibleName(
                tr("查看原文上下文: {title}").format(title=self.todo.title)
            )
            view_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            view_btn.clicked.connect(lambda: self.view_context_clicked.emit(todo_id))
            row.addWidget(view_btn)

        # 更多 (⋯) — 低频操作: 复制/推迟/编辑/删除 (忽略已外露)
        more_btn = QPushButton("⋯")
        more_btn.setObjectName("ghost")
        more_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        more_btn.setFixedWidth(32)
        more_btn.setToolTip(tr("更多操作 (复制 / 推迟 / 编辑 / 删除)"))
        more_btn.setAccessibleName(tr("更多操作: {title}").format(title=self.todo.title))
        more_btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        more_btn.clicked.connect(
            lambda checked: self._show_menu_at(more_btn.mapToGlobal(QPoint(0, more_btn.height())))
        )
        row.addWidget(more_btn)
        return row

    # ------------------------------------------------------------------
    # chip 辅助
    # ------------------------------------------------------------------

    def _priority_style(self, pri: Priority) -> tuple[str, str]:
        """返回 (颜色, 文本)。"""
        p = self.palette
        return {
            Priority.HIGH: (p.red, tr("🔴 高")),
            Priority.MEDIUM: (p.yellow, tr("🟡 中")),
            Priority.LOW: (p.green, tr("🟢 低")),
        }.get(pri, (p.text_faint, tr("⚪ 未分类")))

    def _make_due_chip(self) -> QWidget | None:
        """构造截止时间 chip。有截止才返回。"""
        p = self.palette
        if self.todo.due_at:
            text = format_countdown(self.todo.due_at)
            # 逾期用红色, 紧迫 (<4h) 用黄色, 否则用蓝色
            if self.todo.is_overdue:
                color = p.red
            elif self.todo.due_at - _now() < 4 * 3600:
                color = p.yellow
            else:
                color = p.blue
            return Chip(f"⏰ {text}", color=color, soft=True)
        if self.todo.due_hint:
            return Chip(f"⏰ {self.todo.due_hint}", color=p.text_dim, soft=True)
        return None

    # ------------------------------------------------------------------
    # 菜单
    # ------------------------------------------------------------------

    def _show_menu_at(self, pos) -> None:  # type: ignore[no-untyped-def]
        """在指定全局位置弹出操作菜单。"""
        menu = self._build_menu()
        menu.exec(pos)

    def _show_context_menu(self, pos: QPoint) -> None:
        """右键菜单。"""
        menu = self._build_menu()
        menu.exec(self.mapToGlobal(pos))

    def _build_menu(self) -> QMenu:
        p = self.palette
        t = TOKENS
        menu = QMenu(self)
        menu.setStyleSheet(
            f"QMenu {{ background-color: {p.bg_elevated}; color: {p.text}; "
            f"border: 1px solid {p.border_strong}; border-radius: {t.r_sm}; padding: 4px; }}"
        )
        todo_id = self.todo.id or 0

        act_done = QAction(tr("✓  标记完成"), menu)
        act_done.triggered.connect(lambda: self.done_clicked.emit(todo_id))
        menu.addAction(act_done)

        act_view = QAction(tr("💬  查看原文"), menu)
        act_view.triggered.connect(lambda: self.view_context_clicked.emit(todo_id))
        menu.addAction(act_view)

        act_copy = QAction(tr("📋  复制标题"), menu)
        act_copy.triggered.connect(lambda: self.copy_clicked.emit(todo_id))
        menu.addAction(act_copy)

        # Phase 4 Task 18.1: 编辑待办
        act_edit = QAction(tr("✏️  编辑"), menu)
        act_edit.triggered.connect(lambda: self.edit_clicked.emit(todo_id))
        menu.addAction(act_edit)

        menu.addSeparator()

        # 推迟子菜单
        postpone_menu = menu.addMenu(tr("⏰  推迟"))
        for hours, label in [
            (1, tr("1 小时")),
            (4, tr("4 小时")),
            (24, tr("明天")),
        ]:
            act = QAction(label, postpone_menu)
            act.triggered.connect(lambda checked, h=hours: self.postpone_clicked.emit(todo_id, h))
            postpone_menu.addAction(act)

        menu.addSeparator()

        act_dismiss = QAction(tr("✕  忽略此待办"), menu)
        act_dismiss.triggered.connect(lambda: self.dismiss_clicked.emit(todo_id))
        menu.addAction(act_dismiss)

        # Phase 4 Task 18.2: 删除待办 (软删除, 可撤销)
        act_delete = QAction(tr("🗑  删除"), menu)
        act_delete.triggered.connect(lambda: self.delete_clicked.emit(todo_id))
        menu.addAction(act_delete)
        return menu

    # ------------------------------------------------------------------
    # 鼠标
    # ------------------------------------------------------------------

    def mouseReleaseEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        """点卡片主体 = 查看原文 (避开按钮区域); Ctrl+click = 切换多选。

        Phase 4 Task 18.3: Ctrl+click 优先级最高 (即使点在按钮上也切换选中),
        避免按钮区域无法多选。
        """
        if event.button() == Qt.MouseButton.LeftButton:
            # Phase 4 Task 18.3: Ctrl+click 切换选中 (优先于按钮/查看原文)
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.set_selected(not self._selected)
                super().mouseReleaseEvent(event)
                return
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            child = self.childAt(pos)
            while child is not None:
                if isinstance(child, QPushButton):
                    super().mouseReleaseEvent(event)
                    return
                child = child.parentWidget()
            self.view_context_clicked.emit(self.todo.id or 0)
        super().mouseReleaseEvent(event)

    # ------------------------------------------------------------------
    # Phase 4 Task 18.3: 批量选择
    # ------------------------------------------------------------------

    @property
    def selected(self) -> bool:
        """是否处于选中态 (用于批量操作)。"""
        return self._selected

    def set_selected(self, selected: bool) -> None:
        """设置选中态并刷新视觉 (边框高亮)。"""
        if self._selected == selected:
            return
        self._selected = selected
        # 选中时加高亮边框
        p = self.palette
        if selected:
            self.setStyleSheet(
                f"QFrame#card {{ border: 2px solid {p.accent}; border-radius: 8px; }}"
            )
        else:
            self.setStyleSheet("")
        self.selection_toggled.emit(self.todo.id or 0, selected)


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _now() -> float:
    import time

    return time.time()


def _lighten(color: str) -> str:
    """把 #RRGGBB 提亮 ~12%, 用于 hover 态。"""
    h = color.lstrip("#")
    if len(h) != 6:
        return color
    r = min(255, int(h[0:2], 16) + 25)
    g = min(255, int(h[2:4], 16) + 25)
    b = min(255, int(h[4:6], 16) + 25)
    return f"#{r:02x}{g:02x}{b:02x}"


def _soften_for_btn(color: str, alpha: float = 0.12) -> str:
    """把 #RRGGBB 转 rgba(r,g,b,alpha), 用于按钮 hover 的极淡背景。

    比 _lighten 更适合"危险色 hover" (红色 hover 用提亮会变粉, 用半透明
    红叠加在透明背景上才是正确的"淡红警示"效果)。
    """
    h = color.lstrip("#")
    if len(h) != 6:
        return color
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


__all__ = ["TodoCard"]
