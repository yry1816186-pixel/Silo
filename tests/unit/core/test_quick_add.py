"""快速新增待办测试。"""

from __future__ import annotations

import pytest

from silo.core.models import Priority, TodoStatus
from silo.core.quick_add import create_quick_todo
from silo.core.repository import Repository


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
