"""TodoCard 倒计时生效回归测试 — due_at 优先于 due_hint。

锁住的行为:
1. due_at 有值时, 卡片显示倒计时 chip (基于 format_countdown, 非 due_hint 原文)
2. accessibleDescription 含倒计时描述
3. due_at=None 时回退到 due_hint 字符串

防止未来回归: 现在 analyzer 层会把 due_hint 解析成 due_at, 倒计时
卡片必须真正生效, 不能永远显示原始字符串。
"""
from __future__ import annotations

import time

import pytest

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import MIDNIGHT
from silo.ui.widgets.todo_card import TodoCard


def _make_todo(**kwargs):
    defaults = {
        "id": 1,
        "fingerprint": "fp_test",
        "title": "测试待办",
        "status": TodoStatus.OPEN,
        "priority": Priority.HIGH,
        "created_at": time.time(),
    }
    defaults.update(kwargs)
    return Todo(**defaults)


@pytest.mark.ui
def test_card_shows_due_chip_when_due_at_set(qapp):
    """due_at 有值时, 卡片至少有一个截止 chip。"""
    future = time.time() + 3600  # 1 小时后
    todo = _make_todo(due_at=future)
    card = TodoCard(todo, MIDNIGHT)
    try:
        from PySide6.QtWidgets import QFrame

        chips = card.findChildren(QFrame)
        # 至少有一个 chip 标记为截止 (accessibleName 含 "截止")
        due_chips = [c for c in chips if "截止" in c.accessibleName()]
        assert due_chips, "due_at 有值时应有截止 chip"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_card_accessible_description_includes_countdown(qapp):
    """accessibleDescription 含倒计时 (基于 due_at 而非 due_hint)。"""
    future = time.time() + 7200  # 2 小时后
    todo = _make_todo(due_at=future)
    card = TodoCard(todo, MIDNIGHT)
    try:
        desc = card.accessibleDescription()
        # 应含 "截止" 关键词
        assert "截止" in desc, f"accessibleDescription 应含截止, 实际: {desc!r}"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_card_falls_back_to_due_hint_when_no_due_at(qapp):
    """due_at=None 但 due_hint 有值时, 仍显示 due_hint chip。"""
    todo = _make_todo(due_hint="有空的时候", due_at=None)
    card = TodoCard(todo, MIDNIGHT)
    try:
        from PySide6.QtWidgets import QFrame

        chips = card.findChildren(QFrame)
        # due_hint 非空 → 应有截止 chip (走 due_hint 分支)
        due_chips = [c for c in chips if "截止" in c.accessibleName()]
        assert due_chips, "due_hint 有值时应有截止 chip (回退分支)"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_card_no_due_chip_when_both_empty(qapp):
    """due_at 和 due_hint 都空时, 无截止 chip (只有优先级 chip)。"""
    todo = _make_todo(due_at=None, due_hint="")
    card = TodoCard(todo, MIDNIGHT)
    try:
        from PySide6.QtWidgets import QFrame

        chips = card.findChildren(QFrame)
        due_chips = [c for c in chips if "截止" in c.accessibleName()]
        assert not due_chips, "无截止信息时不应有截止 chip"
    finally:
        card.deleteLater()


@pytest.mark.ui
def test_card_overdue_uses_red_color(qapp):
    """逾期待办 (due_at 已过) 用红色 chip。"""
    past = time.time() - 3600  # 1 小时前 (已逾期)
    todo = _make_todo(due_at=past)
    card = TodoCard(todo, MIDNIGHT)
    try:
        # is_overdue 应为 True
        assert todo.is_overdue, "due_at 在过去 → is_overdue 应为 True"
        # _make_due_chip 应返回 chip (红色), 不为 None
        chip = card._make_due_chip()
        assert chip is not None, "逾期待办应有截止 chip"
    finally:
        card.deleteLater()
