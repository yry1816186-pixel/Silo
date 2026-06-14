"""``silo.core.models`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.models import (
    ChatWeight,
    Contact,
    FileItem,
    FileStatus,
    Priority,
    RunRecord,
    RunStatus,
    Todo,
    TodoStatus,
)


@pytest.mark.unit
def test_todo_defaults() -> None:
    """Todo 默认值合理。"""
    t = Todo(fingerprint="fp1", title="买牛奶")
    assert t.priority == Priority.LOW
    assert t.status == TodoStatus.OPEN
    assert t.is_open is True
    assert t.is_terminal is False
    assert t.created_at > 0


@pytest.mark.unit
def test_todo_priority_coerce() -> None:
    """priority 接受 int/str/枚举。"""
    assert Todo(fingerprint="fp", title="x", priority=1).priority == Priority.HIGH
    assert Todo(fingerprint="fp", title="x", priority="2").priority == Priority.MEDIUM
    assert Todo(fingerprint="fp", title="x", priority=Priority.HIGH).priority == Priority.HIGH
    # 无效值降级 LOW
    assert Todo(fingerprint="fp", title="x", priority=99).priority == Priority.LOW


@pytest.mark.unit
def test_priority_emoji() -> None:
    """优先级 emoji 正确。"""
    assert Priority.HIGH.emoji == "🔴"
    assert Priority.MEDIUM.emoji == "🟡"
    assert Priority.LOW.emoji == "🟢"


@pytest.mark.unit
def test_todo_status_transitions() -> None:
    """is_terminal 判断正确。"""
    t = Todo(fingerprint="fp", title="x")
    assert not t.is_terminal
    t.status = TodoStatus.DONE
    assert t.is_terminal
    t.status = TodoStatus.DISMISSED
    assert t.is_terminal
    t.status = TodoStatus.STALE
    assert not t.is_terminal


@pytest.mark.unit
def test_file_item_size_human() -> None:
    """size_human 格式化正确。"""
    assert FileItem(fingerprint="fp", file_size=0).size_human == ""
    assert FileItem(fingerprint="fp", file_size=512).size_human == "512B"
    assert FileItem(fingerprint="fp", file_size=1536).size_human == "1.5KB"
    assert FileItem(fingerprint="fp", file_size=1_572_864).size_human == "1.5MB"


@pytest.mark.unit
def test_file_status() -> None:
    """is_pending 判断正确。"""
    f = FileItem(fingerprint="fp", file_name="x.pdf")
    assert f.is_pending is True
    f.status = FileStatus.HANDLED
    assert f.is_pending is False


@pytest.mark.unit
def test_contact_best_display() -> None:
    """best_display 优先级: remark > nickname > display > username。"""
    c = Contact(username="u1", remark="备注", nickname="昵称", display="显示")
    assert c.best_display == "备注"
    c2 = Contact(username="u1", nickname="昵称", display="显示")
    assert c2.best_display == "昵称"
    c3 = Contact(username="u1")
    assert c3.best_display == "u1"


@pytest.mark.unit
def test_chat_weight_bounds() -> None:
    """weight 在 0-100 之间。"""
    w = ChatWeight(username="u", weight=50)
    assert 0 <= w.weight <= 100


@pytest.mark.unit
def test_run_record_defaults() -> None:
    """RunRecord 默认 status=FAILED。"""
    r = RunRecord(started_at=1000.0)
    assert r.ok is False
    assert r.status == RunStatus.FAILED


@pytest.mark.unit
def test_todo_title_validation() -> None:
    """title 不能为空。"""
    with pytest.raises(ValueError):
        Todo(fingerprint="fp", title="")


@pytest.mark.unit
def test_todo_assignment_validation() -> None:
    """validate_assignment 开启: 赋值也校验。"""
    t = Todo(fingerprint="fp", title="x")
    t.priority = 1
    assert t.priority == Priority.HIGH
