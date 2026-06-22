"""ListRenderer 键盘导航 (J/K/E/X) 单测 — v4 vim 风格单条待办操作。

锁住的行为:
1. move_focus(+1/-1) 移动 _focused_idx 并夹紧边界
2. focused_todo_id() 返回当前聚焦卡片 todo.id
3. act_on_focused("done"/"dismiss") 发 todo_action 信号
4. 无卡片时所有操作安全 no-op
5. 重渲染后焦点清除 (索引失效)
"""
from __future__ import annotations

import time
from unittest.mock import MagicMock

import pytest

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import MIDNIGHT
from silo.ui.widgets.todo_card import TodoCard


def _make_todo(todo_id, title="测试"):
    return Todo(
        id=todo_id, fingerprint=f"fp_{todo_id}", title=f"{title}{todo_id}",
        status=TodoStatus.OPEN, priority=Priority.HIGH, created_at=time.time(),
    )


def _make_renderer_with_cards(qapp, card_todos):
    """造一个 ListRenderer + 手动塞入 _todo_cards (不走完整 render)。"""
    from PySide6.QtWidgets import QScrollArea, QStackedWidget, QVBoxLayout, QWidget

    from silo.ui.list_renderer import ListRenderer

    stack = QStackedWidget()
    for _ in range(3):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        scroll.content_layout = content_layout  # type: ignore[attr-defined]
        stack.addWidget(scroll)
    stack.setCurrentIndex(0)

    renderer = ListRenderer(
        stack=stack, toast_host=MagicMock(),
        todo_action=MagicMock(), file_action=MagicMock(),
        batch_action=MagicMock(),
    )
    # 手动造卡片 (不走 render_todos 的 repo 调用)
    renderer._todo_cards = [TodoCard(todo, MIDNIGHT) for todo in card_todos]
    return renderer


@pytest.mark.ui
def test_focused_todo_id_none_initially(qapp):
    """初始无聚焦 → focused_todo_id 返回 None。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1), _make_todo(2)])
    assert renderer.focused_todo_id() is None


@pytest.mark.ui
def test_move_focus_down_sets_index(qapp):
    """move_focus(+1) 聚焦到第一张卡片。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1), _make_todo(2), _make_todo(3)])
    renderer.move_focus(+1)
    assert renderer._focused_idx == 0
    assert renderer.focused_todo_id() == 1


@pytest.mark.ui
def test_move_focus_clamps_at_boundaries(qapp):
    """越界时夹紧到首/末。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1), _make_todo(2)])
    # 从 -1 下移 → 0
    renderer.move_focus(+1)
    assert renderer._focused_idx == 0
    # 继续下移 → 1
    renderer.move_focus(+1)
    assert renderer._focused_idx == 1
    # 再下移 → 夹紧到 1 (不超)
    renderer.move_focus(+1)
    assert renderer._focused_idx == 1
    # 上移到顶 → 0
    renderer.move_focus(-1)
    assert renderer._focused_idx == 0
    # 再上移 → 夹紧到 0
    renderer.move_focus(-1)
    assert renderer._focused_idx == 0


@pytest.mark.ui
def test_move_focus_empty_list_noop(qapp):
    """无卡片时 move_focus 不抛异常。"""
    renderer = _make_renderer_with_cards(qapp, [])
    renderer.move_focus(+1)
    assert renderer._focused_idx == -1
    renderer.move_focus(-1)
    assert renderer._focused_idx == -1


@pytest.mark.ui
def test_act_on_focused_done_emits_signal(qapp):
    """act_on_focused('done') 发 todo_action.emit(id, 'done')。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(42)])
    renderer.move_focus(+1)  # 聚焦第一张
    assert renderer.focused_todo_id() == 42

    # 用 MagicMock 替换信号, 检查 emit 被调用
    renderer._todo_action = MagicMock()
    ok = renderer.act_on_focused("done")
    assert ok is True
    renderer._todo_action.emit.assert_called_once_with(42, "done")


@pytest.mark.ui
def test_act_on_focused_dismiss_emits_signal(qapp):
    """act_on_focused('dismiss') 发 todo_action.emit(id, 'dismiss')。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(7)])
    renderer.move_focus(+1)

    renderer._todo_action = MagicMock()
    ok = renderer.act_on_focused("dismiss")
    assert ok is True
    renderer._todo_action.emit.assert_called_once_with(7, "dismiss")


@pytest.mark.ui
def test_act_on_focused_no_focus_returns_false(qapp):
    """无聚焦时 act_on_focused 返回 False, 不发信号。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1)])
    # 不 move_focus, 保持 -1
    renderer._todo_action = MagicMock()
    ok = renderer.act_on_focused("done")
    assert ok is False
    renderer._todo_action.emit.assert_not_called()


@pytest.mark.ui
def test_act_on_focused_unknown_action_returns_false(qapp):
    """未知 action 返回 False。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1)])
    renderer.move_focus(+1)
    ok = renderer.act_on_focused("unknown")
    assert ok is False


@pytest.mark.ui
def test_clear_focus_resets_index(qapp):
    """clear_focus 重置 _focused_idx 到 -1。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1)])
    renderer.move_focus(+1)
    assert renderer._focused_idx == 0
    renderer.clear_focus()
    assert renderer._focused_idx == -1
    assert renderer.focused_todo_id() is None


@pytest.mark.ui
def test_kb_focused_property_set_on_card(qapp):
    """move_focus 后, 聚焦卡片有 kb_focused=true property。"""
    renderer = _make_renderer_with_cards(qapp, [_make_todo(1), _make_todo(2)])
    renderer.move_focus(+1)  # 聚焦 idx=0
    assert renderer._todo_cards[0].property("kb_focused") is True
    assert renderer._todo_cards[1].property("kb_focused") is False

    renderer.move_focus(+1)  # 聚焦 idx=1
    assert renderer._todo_cards[0].property("kb_focused") is False
    assert renderer._todo_cards[1].property("kb_focused") is True
