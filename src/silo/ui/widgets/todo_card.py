"""待办卡片组件 (自绘 QWidget)。

每张卡片:
- 左侧 3px 优先级色条 (红/黄/绿)
- 标题 + 来源/截止/时间 元数据
- 底部行内按钮: ✓完成 / ✕忽略 / 💬原文

设计参考原项目 widget.py 的 _render_todo_card, 用 PySide6 重写。
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Priority, Todo
from silo.ui.themes.manager import Palette


class TodoCard(QFrame):
    """单张待办卡片。

    Signals:
        done_clicked(todo_id): 用户点"完成"
        dismiss_clicked(todo_id): 用户点"忽略"
        view_context_clicked(todo_id): 用户点"看原文"
    """

    done_clicked = Signal(int)
    dismiss_clicked = Signal(int)
    view_context_clicked = Signal(int)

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
        self._build_ui()

    def _build_ui(self) -> None:
        p = self.palette
        pri = self.todo.priority

        # 左侧色条
        stripe_color = {
            Priority.HIGH: p.red,
            Priority.MEDIUM: p.yellow,
            Priority.LOW: p.green,
        }.get(pri, p.green)

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 色条
        stripe = QFrame()
        stripe.setFixedWidth(3)
        stripe.setStyleSheet(f"background-color: {stripe_color}; border: none;")
        main_layout.addWidget(stripe)

        # 内容区
        body = QFrame()
        body.setStyleSheet(f"QFrame {{ background-color: {p.bg_card}; border: none; }}")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(10, 8, 10, 8)
        body_layout.setSpacing(3)

        # 标题行
        dot = {Priority.HIGH: "🔴", Priority.MEDIUM: "🟡", Priority.LOW: "🟢"}.get(pri, "⚪")
        title_label = QLabel(f"{dot} {self.todo.title}")
        title_label.setStyleSheet(
            f"color: {p.text}; font-size: 13px; font-weight: bold; border: none;"
        )
        title_label.setWordWrap(True)
        body_layout.addWidget(title_label)

        # 元数据行
        meta_parts: list[str] = []
        if self.todo.due_hint:
            meta_parts.append(f"⏰ {self.todo.due_hint}")
        if self.todo.source_chat:
            meta_parts.append(self.todo.source_chat[:16])
        if self.todo.source_msg_ts:
            ts_str = datetime.fromtimestamp(self.todo.source_msg_ts).strftime("%m-%d %H:%M")
            meta_parts.append(ts_str)
        if meta_parts:
            meta_label = QLabel(" · ".join(meta_parts))
            meta_label.setStyleSheet(f"color: {p.text_dim}; font-size: 11px; border: none;")
            body_layout.addWidget(meta_label)

        # 详情 (如果有且不同于标题)
        if self.todo.detail and self.todo.detail != self.todo.title:
            detail_text = self.todo.detail
            if len(detail_text) > 60:
                detail_text = detail_text[:60] + "…"
            detail_label = QLabel(f"💬 {detail_text}")
            detail_label.setStyleSheet(f"color: {p.text_faint}; font-size: 11px; border: none;")
            detail_label.setWordWrap(True)
            body_layout.addWidget(detail_label)

        # 按钮行
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch()

        todo_id = self.todo.id or 0

        done_btn = QPushButton("✓ 完成")
        done_btn.setStyleSheet(
            f"QPushButton {{ color: {p.green}; border: none; background: transparent; "
            f"font-size: 12px; padding: 2px 8px; }} "
            f"QPushButton:hover {{ background: {p.bg_hover}; border-radius: 4px; }}"
        )
        done_btn.clicked.connect(lambda: self.done_clicked.emit(todo_id))
        btn_row.addWidget(done_btn)

        dismiss_btn = QPushButton("✕ 忽略")
        dismiss_btn.setStyleSheet(
            f"QPushButton {{ color: {p.text_faint}; border: none; background: transparent; "
            f"font-size: 12px; padding: 2px 8px; }} "
            f"QPushButton:hover {{ color: {p.red}; background: {p.bg_hover}; border-radius: 4px; }}"
        )
        dismiss_btn.clicked.connect(lambda: self.dismiss_clicked.emit(todo_id))
        btn_row.addWidget(dismiss_btn)

        view_btn = QPushButton("💬 原文")
        view_btn.setStyleSheet(
            f"QPushButton {{ color: {p.accent}; border: none; background: transparent; "
            f"font-size: 12px; padding: 2px 8px; }} "
            f"QPushButton:hover {{ background: {p.bg_hover}; border-radius: 4px; }}"
        )
        view_btn.clicked.connect(lambda: self.view_context_clicked.emit(todo_id))
        btn_row.addWidget(view_btn)

        body_layout.addLayout(btn_row)
        main_layout.addWidget(body, 1)


__all__ = ["TodoCard"]
