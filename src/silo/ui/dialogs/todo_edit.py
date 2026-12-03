"""待办编辑对话框 (Phase 4 Task 18.1)。

支持修改标题/详情/优先级/截止时间, 复用 OnboardingWizard 的字段风格。
供 ``todo_action="edit"`` 调用, 由 ``handle_todo_action`` 打开。

用法::

    from silo.ui.dialogs.todo_edit import TodoEditDialog

    dlg = TodoEditDialog(todo=todo, parent=window)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        fields = dlg.get_fields()  # dict[str, Any]
        repo.update_todo_fields(todo.id, **fields)
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Priority, Todo
from silo.ui.i18n import tr

log = logging.getLogger(__name__)

__all__ = ["TodoEditDialog"]


class TodoEditDialog(QDialog):
    """编辑单个待办的可编辑字段 (标题/详情/优先级/截止提示)。

    设计:
    - 预填当前值, 用户改后点确定返回新值
    - 不直接写库 (保持 UI/数据层分离), 由调用方用返回值调 repo
    - 截止时间用文本提示 (due_hint) 而非 QDateTimeEdit — 与 quick_add 的
      自然语言解析链路一致 (如 "明天下午3点"), 由后续 refresh 重新解析为 due_at
    """

    def __init__(self, todo: Todo, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._todo = todo
        self.setWindowTitle(tr("编辑待办"))
        self.setMinimumWidth(380)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # 标题 (只读 id 提示)
        hint = QLabel(
            tr("ID: {id}  ·  来源: {source}").format(
                id=self._todo.id, source=self._todo.source_chat or tr("(手动)")
            )
        )
        hint.setStyleSheet("color: gray; font-size: 11px;")
        layout.addWidget(hint)

        form = QFormLayout()

        self._title_edit = QLineEdit(self._todo.title)
        self._title_edit.setPlaceholderText(tr("待办标题 (必填)"))
        form.addRow(tr("标题:"), self._title_edit)

        self._detail_edit = QTextEdit(self._todo.detail or "")
        self._detail_edit.setPlaceholderText(tr("详情 (可选)"))
        self._detail_edit.setMaximumHeight(100)
        form.addRow(tr("详情:"), self._detail_edit)

        self._priority_combo = QComboBox()
        self._priority_combo.addItem(tr("高"), Priority.HIGH)
        self._priority_combo.addItem(tr("中"), Priority.MEDIUM)
        self._priority_combo.addItem(tr("低"), Priority.LOW)
        # 回填当前优先级
        idx = {Priority.HIGH: 0, Priority.MEDIUM: 1, Priority.LOW: 2}.get(self._todo.priority, 1)
        self._priority_combo.setCurrentIndex(idx)
        form.addRow(tr("优先级:"), self._priority_combo)

        self._due_edit = QLineEdit(self._todo.due_hint or "")
        self._due_edit.setPlaceholderText(tr("如 '明天下午3点' / '周五 10:00' (可选)"))
        form.addRow(tr("截止时间:"), self._due_edit)

        layout.addLayout(form)

        # 按钮
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(tr("保存"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(tr("取消"))
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _on_accept(self) -> None:
        """校验标题非空后接受。"""
        if not self._title_edit.text().strip():
            self._title_edit.setFocus()
            self._title_edit.setStyleSheet("border: 1px solid red;")
            return
        self.accept()

    def get_fields(self) -> dict[str, Any]:
        """返回用户编辑后的字段 (供 ``repo.update_todo_fields(**fields)``)。

        Returns:
            含 title / detail / priority / due_hint 的 dict。
        """
        return {
            "title": self._title_edit.text().strip(),
            "detail": self._detail_edit.toPlainText().strip(),
            "priority": self._priority_combo.currentData(),
            "due_hint": self._due_edit.text().strip(),
        }
