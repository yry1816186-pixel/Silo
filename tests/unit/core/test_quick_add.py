"""快速新增待办测试。"""

from __future__ import annotations

import pytest

from silo.core.models import Priority, TodoStatus
from silo.core.quick_add import _clean_title, create_quick_todo
from silo.core.repository import Repository


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # 时间词位于开头 -> 干净剥离, 不留孤立前导动词
        ("周五交季度报告", "交季度报告"),
        ("明天10点交报告", "交报告"),
        ("明天交季度报告", "交季度报告"),
        ("今晚开个会", "开个会"),
        ("下周一把方案发我", "把方案发我"),
        # 客套词剥离
        ("请帮忙回复客户邮件", "回复客户邮件"),
        ("todo: 修复登录bug", "修复登录bug"),
        # 时间词 + 客套词交替/多层 -> 迭代剥离
        ("提醒我明天开会", "开会"),
        ("帮我记得明天10点发周报", "发周报"),
        # 无需清洗 (原样返回)
        ("交季度报告", "交季度报告"),
        ("", ""),
    ],
)
def test_clean_title(raw: str, expected: str) -> None:
    """标题清洗: 时间词/客套词彻底剥离, 保留核心动作。"""
    assert _clean_title(raw) == expected


@pytest.mark.unit
def test_create_quick_todo_infers_due_and_priority(repo: Repository) -> None:
    result = create_quick_todo(repo, "明天10点交报告")

    assert result.added is True
    assert result.priority == Priority.HIGH
    assert result.due_hint
    saved = repo.list_todos(status=(TodoStatus.OPEN,), limit=1)[0]
    assert "报告" in saved.title
    assert saved.due_at is not None
    assert saved.source_chat == "快速记录"


@pytest.mark.unit
def test_create_quick_todo_accepts_explicit_priority_and_detail(repo: Repository) -> None:
    result = create_quick_todo(repo, "整理资料", detail="第三章", priority="medium")

    assert result.priority == Priority.MEDIUM
    saved = repo.list_todos(status=(TodoStatus.OPEN,), limit=1)[0]
    assert saved.detail == "第三章"
    assert saved.priority == Priority.MEDIUM
