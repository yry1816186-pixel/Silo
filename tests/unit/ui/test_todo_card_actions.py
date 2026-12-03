"""TodoCard 信息架构回归测试 — v4 动作外露。

锁住的行为:
1. 忽略按钮外露在 action row (不再藏在 ⋯ 菜单里)
2. 完成按钮仍在 (主位)
3. 忽略按钮有语义化 accessibleName
4. 点忽略发 dismiss_clicked 信号

背景: 忽略是第二高频操作 (误报处理), 藏菜单里要点两下。
v4 把它提到外露按钮, 与完成并排 (Todoist/TickTick/Things 标准模式)。
"""
from __future__ import annotations

import time

import pytest

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import MIDNIGHT
from silo.ui.widgets.todo_card import TodoCard


def _make_todo(**kwargs):
    defaults = {
        "id": 1, "fingerprint": "fp_test", "title": "测试待办", "status": TodoStatus.OPEN,
        "priority": Priority.HIGH, "created_at": time.time(),
    }
    defaults.update(kwargs)
    return Todo(**defaults)


def _find_buttons_by_text(card, text_substring):
    """找卡片里文本含 text_substring 的所有 QPushButton。"""
    from PySide6.QtWidgets import QPushButton

    return [
        btn for btn in card.findChildren(QPushButton)
        if text_substring in btn.text()
    ]


@pytest.mark.ui
def test_dismiss_button_is_external(qapp):
    """忽略按钮外露在 action row (不只在 ⋯ 菜单里)。"""
    card = TodoCard(_make_todo(), MIDNIGHT)
    try:
        dismiss_btns = _find_buttons_by_text(card, "忽略")
        assert dismiss_btns, "应有外露的'忽略'按钮"
        # 应该是独立的按钮 (不是只在菜单里)
        assert len(dismiss_btns) >= 1
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_done_button_still_present(qapp):
    """完成按钮仍在 (主位, 绿色)。"""
    card = TodoCard(_make_todo(), MIDNIGHT)
    try:
        done_btns = _find_buttons_by_text(card, "完成")
        assert done_btns, "应有'完成'按钮"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_dismiss_button_has_accessible_name(qapp):
    """忽略按钮有语义化 accessibleName (含标题)。"""
    todo = _make_todo(title="交季度报告")
    card = TodoCard(todo, MIDNIGHT)
    try:
        dismiss_btns = _find_buttons_by_text(card, "忽略")
        assert dismiss_btns
        btn = dismiss_btns[0]
        name = btn.accessibleName()
        assert name, "忽略按钮缺 accessibleName"
        assert "交季度报告" in name, f"accessibleName 应含标题, 实际: {name!r}"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_dismiss_button_emits_signal(qapp):
    """点忽略按钮发 dismiss_clicked 信号 (todo_id 正确)。"""
    card = TodoCard(_make_todo(id=42), MIDNIGHT)
    try:
        received = []
        card.dismiss_clicked.connect(received.append)
        dismiss_btns = _find_buttons_by_text(card, "忽略")
        assert dismiss_btns
        dismiss_btns[0].click()
        # Qt 信号同步投递, click 后应已收到
        assert 42 in received, f"点忽略应发 dismiss_clicked(42), 收到: {received}"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_dismiss_and_done_buttons_both_visible(qapp):
    """完成和忽略按钮同时可见 (并排, 非互斥)。"""
    card = TodoCard(_make_todo(), MIDNIGHT)
    try:
        done_btns = _find_buttons_by_text(card, "完成")
        dismiss_btns = _find_buttons_by_text(card, "忽略")
        assert done_btns, "完成按钮应外露"
        assert dismiss_btns, "忽略按钮应外露"
        # 两者都应可见
        assert done_btns[0].isVisible() or not done_btns[0].isHidden()
        assert dismiss_btns[0].isVisible() or not dismiss_btns[0].isHidden()
    finally:
        card.deleteLater()
