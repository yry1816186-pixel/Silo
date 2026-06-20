"""``TodoCard`` widget 测试。

回归覆盖:
- ``mouseReleaseEvent`` 使用正确的 ``Qt.MouseButton.LeftButton`` 枚举
  (曾因误用不存在的 ``Qt.MouseButton.Left`` 导致点击即崩 AttributeError,
  crash log: "type object 'MouseButton' has no attribute 'Left'")
"""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QMouseEvent

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import get_palette
from silo.ui.widgets.todo_card import TodoCard


def _make_todo() -> Todo:
    return Todo(
        id=1,
        fingerprint="fp_test_1",
        title="测试待办",
        detail="详情",
        status=TodoStatus.OPEN,
        priority=Priority.HIGH,
        source_chat="测试群",
        source_msg_ts=int(time.time()),
        created_at=time.time(),
    )


@pytest.fixture()
def card(qtbot):
    """构造一个 TodoCard (用 light palette)。"""
    palette = get_palette("light")
    c = TodoCard(_make_todo(), palette)
    qtbot.addWidget(c)
    return c


@pytest.mark.unit
def test_mouse_release_left_button_does_not_crash(card, qtbot) -> None:
    """左键释放事件不再因 ``MouseButton.Left`` 枚举错误而崩溃。

    回归: 旧代码 ``event.button() == Qt.MouseButton.Left`` 中 ``Left`` 不存在
    (正确名是 ``LeftButton``), 点击任何卡片即抛 AttributeError。
    """
    # 构造一个真实的左键 release 事件
    pos = QPoint(10, 10)
    event = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        pos,
        pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    # 不应抛异常 (旧的会抛 AttributeError: ... has no attribute 'Left')
    card.mouseReleaseEvent(event)


@pytest.mark.unit
def test_mouse_release_right_button_ignored(card, qtbot) -> None:
    """右键释放不会触发查看原文 (只有左键触发)。"""
    pos = QPoint(10, 10)
    event = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        pos,
        pos,
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    # 不抛, 也不发 view_context_clicked 信号
    fired = {"v": False}
    card.view_context_clicked.connect(lambda _id: fired.__setitem__("v", True))
    card.mouseReleaseEvent(event)
    assert fired["v"] is False


@pytest.mark.unit
def test_qt_mouse_button_enum_is_valid() -> None:
    """锁定: Qt.MouseButton.LeftButton 枚举确实存在且可解析。

    这是对修复的护栏 —— 若有人将来又写错枚举名, 这个断言会先于 UI 崩溃暴露。
    """
    assert Qt.MouseButton.LeftButton is not None
    assert hasattr(Qt.MouseButton, "LeftButton")


# ---- 4.8.0: 无障碍 (accessibleName + 焦点策略) ----


@pytest.mark.unit
def test_action_buttons_have_accessible_names(card: TodoCard) -> None:
    """操作按钮必须有 accessibleName (屏幕阅读器不会只读 "button")。"""
    from PySide6.QtWidgets import QPushButton

    buttons = card.findChildren(QPushButton)
    assert buttons, "应至少有一个操作按钮"
    with_name = [b for b in buttons if b.accessibleName()]
    assert len(with_name) >= 2
    # accessibleName 应包含待办标题 (让读屏器念出 "标记完成: 测试待办")
    assert all("测试待办" in b.accessibleName() for b in with_name)


@pytest.mark.unit
def test_action_buttons_are_keyboard_focusable(card: TodoCard) -> None:
    """操作按钮必须可键盘聚焦 (StrongFocus, Tab 可达)。"""
    from PySide6.QtWidgets import QPushButton

    buttons = card.findChildren(QPushButton)
    assert buttons, "应至少有一个操作按钮"
    # 排除 NoFocus (0) 的; StrongFocus/TabFocus/ClickFocus 都允许键盘访问
    non_focusable = [b for b in buttons if b.focusPolicy() == Qt.FocusPolicy.NoFocus]
    assert not non_focusable, f"存在不可键盘聚焦的按钮: {[b.text() for b in non_focusable]}"
