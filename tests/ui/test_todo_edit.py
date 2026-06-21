"""``silo.ui.dialogs.todo_edit.TodoEditDialog`` 测试 (Phase 4 Task 18.1)。

覆盖:
- 预填当前 todo 的字段
- get_fields 返回编辑后的值
- 标题非空校验 (空标题不 accept)
- 优先级回填正确
- 编辑/删除信号在 TodoCard 菜单中存在
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.dialogs.todo_edit import TodoEditDialog
from silo.ui.themes.manager import get_palette
from silo.ui.widgets.todo_card import TodoCard


def _make_todo(
    *,
    title: str = "交季度报告",
    detail: str = "Q3 财报 + 总结",
    priority: Priority = Priority.MEDIUM,
    due_hint: str = "周五下班前",
) -> Todo:
    return Todo(
        id=42,
        fingerprint="fp_42",
        title=title,
        detail=detail,
        priority=priority,
        due_hint=due_hint,
        status=TodoStatus.OPEN,
        source_msg_ts=1000,
    )


class TestTodoEditDialog:
    def test_prefills_current_fields(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        assert dlg._title_edit.text() == "交季度报告"
        assert dlg._detail_edit.toPlainText() == "Q3 财报 + 总结"
        assert dlg._due_edit.text() == "周五下班前"
        # 优先级 MEDIUM → index 1
        assert dlg._priority_combo.currentIndex() == 1

    def test_priority_high_index_0(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo(priority=Priority.HIGH)
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        assert dlg._priority_combo.currentIndex() == 0

    def test_priority_low_index_2(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo(priority=Priority.LOW)
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        assert dlg._priority_combo.currentIndex() == 2

    def test_get_fields_returns_edited_values(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        # 修改字段
        dlg._title_edit.setText("新标题")
        dlg._detail_edit.setPlainText("新详情")
        dlg._priority_combo.setCurrentIndex(0)  # HIGH
        dlg._due_edit.setText("明天上午")

        fields = dlg.get_fields()
        assert fields["title"] == "新标题"
        assert fields["detail"] == "新详情"
        assert fields["priority"] == Priority.HIGH
        assert fields["due_hint"] == "明天上午"

    def test_empty_title_does_not_accept(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        dlg._title_edit.setText("   ")  # 空白
        dlg._on_accept()
        # 不应 accept (标题空)
        assert dlg.result() != QDialog.DialogCode.Accepted

    def test_non_empty_title_accepts(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        dlg._title_edit.setText("有效标题")
        dlg._on_accept()
        assert dlg.result() == QDialog.DialogCode.Accepted

    def test_window_title_and_minimum_width(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        dlg = TodoEditDialog(todo=todo)
        qtbot.addWidget(dlg)
        assert dlg.windowTitle() == "编辑待办"
        assert dlg.minimumWidth() >= 380


class TestTodoCardEditDeleteSignals:
    """Phase 4 Task 18.1/18.2: TodoCard 暴露 edit_clicked / delete_clicked 信号。"""

    def test_card_has_edit_and_delete_signals(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        assert hasattr(card, "edit_clicked")
        assert hasattr(card, "delete_clicked")

    def test_edit_signal_emits_todo_id(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        captured: list[int] = []
        card.edit_clicked.connect(captured.append)
        card.edit_clicked.emit(42)
        assert captured == [42]

    def test_delete_signal_emits_todo_id(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        captured: list[int] = []
        card.delete_clicked.connect(captured.append)
        card.delete_clicked.emit(42)
        assert captured == [42]

    def test_menu_has_edit_and_delete_actions(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """菜单构建包含"编辑"和"删除"项。"""
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        menu = card._build_menu()
        texts = [a.text() for a in menu.actions() if a.text()]
        assert any("编辑" in t for t in texts)
        assert any("删除" in t for t in texts)


class TestTodoCardSelection:
    """Phase 4 Task 18.3: TodoCard 批量选择 (Ctrl+click)。"""

    def test_card_has_selection_toggled_signal(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        assert hasattr(card, "selection_toggled")

    def test_default_not_selected(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        assert card.selected is False

    def test_set_selected_true_emits_signal(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        captured: list[tuple[int, bool]] = []
        card.selection_toggled.connect(lambda tid, sel: captured.append((tid, sel)))
        card.set_selected(True)
        assert card.selected is True
        assert captured == [(42, True)]

    def test_set_selected_false_emits_signal(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        card.set_selected(True)
        captured: list[tuple[int, bool]] = []
        card.selection_toggled.connect(lambda tid, sel: captured.append((tid, sel)))
        card.set_selected(False)
        assert card.selected is False
        assert captured == [(42, False)]

    def test_set_selected_idempotent(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """重复设同值不发信号。"""
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        card.set_selected(True)
        count = {"n": 0}
        card.selection_toggled.connect(lambda *a: count.__setitem__("n", count["n"] + 1))
        card.set_selected(True)  # 同值
        assert count["n"] == 0

    def test_selected_has_highlight_border(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """选中后 stylesheet 含 border (视觉指示)。"""
        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        card.set_selected(True)
        style = card.styleSheet()
        assert "border" in style

    def test_ctrl_click_toggles_selection(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """Ctrl+左键点击卡片主体切换选中态。"""
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtGui import QMouseEvent

        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        pos = QPoint(10, 10)
        # 构造带 ControlModifier 的左键释放事件 (点在卡片非按钮区)
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            pos,
            pos,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier,
        )
        card.mouseReleaseEvent(event)
        assert card.selected is True
        # 再 Ctrl+click 取消
        event2 = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            pos,
            pos,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.ControlModifier,
        )
        card.mouseReleaseEvent(event2)
        assert card.selected is False

    def test_plain_click_does_not_select(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """无修饰键的左键点击不切换选中 (无论点哪里)。"""
        from PySide6.QtCore import QEvent, QPoint
        from PySide6.QtGui import QMouseEvent

        todo = _make_todo()
        card = TodoCard(todo=todo, palette=get_palette("midnight"))
        qtbot.addWidget(card)
        pos = QPoint(10, 10)
        event = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            pos,
            pos,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        card.mouseReleaseEvent(event)
        # 无 Ctrl 修饰 → 不切换选中
        assert card.selected is False
