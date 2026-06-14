"""``silo.core.feedback`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.feedback import (
    DISMISS_DELTA,
    DONE_DELTA,
    extract_pattern,
    record_dismiss,
    record_done,
    record_todo_dismiss_by_id,
    record_todo_done_by_id,
)
from silo.core.models import TodoStatus
from silo.core.repository import Repository


@pytest.mark.unit
def test_extract_pattern() -> None:
    """pattern 提取: 去标点 + 小写 + 截断。"""
    assert extract_pattern("明天提交报告!!") == "明天提交报告"
    assert extract_pattern("  Hello World  ") == "helloworld"
    assert extract_pattern("") == ""
    # 超长截断
    long = "a" * 50
    assert len(extract_pattern(long)) == 12


@pytest.mark.unit
def test_record_dismiss_adjusts_weight(repo: Repository) -> None:
    """忽略待办会降低会话权重。"""
    repo.add_todo(fingerprint="fp1", title="明天提交报告", source_wxid="wxid_test")
    todo = repo.list_todos()[0]

    weight_before = repo.get_chat_weight("wxid_test")
    record_dismiss(repo, todo)
    weight_after = repo.get_chat_weight("wxid_test")

    assert weight_after == weight_before + DISMISS_DELTA
    # 状态变更
    updated = repo.get_todo(todo.id)  # type: ignore[arg-type]
    assert updated is not None
    assert updated.status == TodoStatus.DISMISSED


@pytest.mark.unit
def test_record_done_adjusts_weight(repo: Repository) -> None:
    """完成待办会提升会话权重。"""
    repo.add_todo(fingerprint="fp1", title="明天提交报告", source_wxid="wxid_test")
    todo = repo.list_todos()[0]

    weight_before = repo.get_chat_weight("wxid_test")
    record_done(repo, todo)
    weight_after = repo.get_chat_weight("wxid_test")

    assert weight_after == weight_before + DONE_DELTA
    updated = repo.get_todo(todo.id)  # type: ignore[arg-type]
    assert updated is not None
    assert updated.status == TodoStatus.DONE


@pytest.mark.unit
def test_record_dismiss_creates_pattern(repo: Repository) -> None:
    """忽略待办会在 feedback_rules 记录 dismiss pattern。"""
    repo.add_todo(fingerprint="fp1", title="转发抽奖", source_wxid="c1")
    todo = repo.list_todos()[0]
    record_dismiss(repo, todo)

    patterns = repo.get_dismiss_patterns("c1")
    assert "转发抽奖" in patterns


@pytest.mark.unit
def test_record_by_id(repo: Repository) -> None:
    """通过 id 的便捷函数。"""
    repo.add_todo(fingerprint="fp1", title="待办", source_wxid="c1")
    tid = repo.list_todos()[0].id
    assert tid is not None
    record_todo_dismiss_by_id(repo, tid)
    assert repo.get_todo(tid).status == TodoStatus.DISMISSED  # type: ignore[union-attr]

    repo.add_todo(fingerprint="fp2", title="待办2", source_wxid="c2")
    tid2 = repo.list_todos(status=TodoStatus.OPEN)[0].id
    assert tid2 is not None
    record_todo_done_by_id(repo, tid2)
    assert repo.get_todo(tid2).status == TodoStatus.DONE  # type: ignore[union-attr]


@pytest.mark.unit
def test_record_dismiss_missing_todo(repo: Repository) -> None:
    """忽略不存在的 id 不报错。"""
    record_todo_dismiss_by_id(repo, 99999)  # 不存在
    record_todo_done_by_id(repo, 99999)


@pytest.mark.unit
def test_dismiss_done_asymmetry() -> None:
    """忽略惩罚 (-5) 大于完成奖励 (+3)。"""
    assert DISMISS_DELTA < 0
    assert DONE_DELTA > 0
    assert abs(DISMISS_DELTA) > DONE_DELTA
