"""发送人画像查询单测 — feedback_rules.sender_id 维度。"""
from __future__ import annotations

import pytest

from silo.core.models import TodoStatus


def _add_and_get(repo, *, todo_id, title="测试待办", source_wxid="chat_456",
                 source_sender_id="sender_123", source_sender="张三"):
    """插入一个 todo 并查回 (用于 record_dismiss/done 需要 todo 对象)。"""
    fp = f"fp_{todo_id}"
    repo.add_todo(
        fingerprint=fp,
        title=title,
        source_wxid=source_wxid,
        source_sender_id=source_sender_id,
        source_sender=source_sender,
        status=TodoStatus.OPEN,
    )
    return repo.get_todo(todo_id)


# ---------------------------------------------------------------------------
# get_sender_feedback_stats (repository 层)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_empty(repo):
    """无反馈记录时返回全 0。"""
    stats = repo.get_sender_feedback_stats("sender_123", "chat_456")
    assert stats == {"dismiss": 0, "done": 0}


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_with_dismiss(repo):
    """3 次 dismiss → dismiss=3, done=0。"""
    from silo.core.feedback import record_dismiss

    for i in range(3):
        todo = _add_and_get(repo, todo_id=i + 1, title=f"测试待办 {i}")
        record_dismiss(repo, todo, emit_events=False)

    stats = repo.get_sender_feedback_stats("sender_123", "chat_456")
    assert stats["dismiss"] == 3
    assert stats["done"] == 0


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_mixed(repo):
    """2 done + 1 dismiss。"""
    from silo.core.feedback import record_dismiss, record_done

    for i, action in enumerate(["done", "done", "dismiss"]):
        todo = _add_and_get(repo, todo_id=i + 1, title=f"测试 {i}")
        if action == "done":
            record_done(repo, todo, emit_events=False)
        else:
            record_dismiss(repo, todo, emit_events=False)

    stats = repo.get_sender_feedback_stats("sender_123", "chat_456")
    assert stats["done"] == 2
    assert stats["dismiss"] == 1


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_isolated_per_chat(repo):
    """会话 A 的 dismiss 不影响会话 B。"""
    from silo.core.feedback import record_dismiss

    todo = _add_and_get(repo, todo_id=1, source_wxid="chat_A", source_sender_id="sender_X")
    record_dismiss(repo, todo, emit_events=False)

    stats_a = repo.get_sender_feedback_stats("sender_X", "chat_A")
    stats_b = repo.get_sender_feedback_stats("sender_X", "chat_B")
    assert stats_a["dismiss"] == 1
    assert stats_b["dismiss"] == 0


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_empty_sender_returns_zero(repo):
    """空 sender_id 返回全 0 (防御)。"""
    stats = repo.get_sender_feedback_stats("", "chat_456")
    assert stats == {"dismiss": 0, "done": 0}


@pytest.mark.unit
def test_repo_get_sender_feedback_stats_cross_chat_when_no_wxid(repo):
    """source_wxid 为空时跨所有会话聚合。"""
    from silo.core.feedback import record_dismiss

    # 同一发送人在两个会话各 dismiss 一次
    for i, wxid in enumerate(["chat_A", "chat_B"]):
        todo = _add_and_get(repo, todo_id=i + 1, source_wxid=wxid, source_sender_id="sender_X")
        record_dismiss(repo, todo, emit_events=False)

    stats = repo.get_sender_feedback_stats("sender_X", "")
    assert stats["dismiss"] == 2


# ---------------------------------------------------------------------------
# get_sender_stats (feedback 层, 聚合为 SenderStats)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_sender_stats_empty(repo):
    """无反馈 → trust_score=0.5 (中性默认)。"""
    from silo.core.feedback import get_sender_stats

    stats = get_sender_stats(repo, "sender_123", "chat_456")
    assert stats.sender_id == "sender_123"
    assert stats.dismiss_count == 0
    assert stats.done_count == 0
    assert stats.trust_score == 0.5


@pytest.mark.unit
def test_get_sender_stats_all_dismiss(repo):
    """3 dismiss 0 done → trust_score=0.0。"""
    from silo.core.feedback import get_sender_stats, record_dismiss

    for i in range(3):
        todo = _add_and_get(repo, todo_id=i + 1)
        record_dismiss(repo, todo, emit_events=False)

    stats = get_sender_stats(repo, "sender_123", "chat_456")
    assert stats.dismiss_count == 3
    assert stats.done_count == 0
    assert stats.trust_score == 0.0


@pytest.mark.unit
def test_get_sender_stats_mixed_trust(repo):
    """2 done + 1 dismiss → trust_score ≈ 0.67。"""
    from silo.core.feedback import get_sender_stats, record_dismiss, record_done

    for i, action in enumerate(["done", "done", "dismiss"]):
        todo = _add_and_get(repo, todo_id=i + 1)
        if action == "done":
            record_done(repo, todo, emit_events=False)
        else:
            record_dismiss(repo, todo, emit_events=False)

    stats = get_sender_stats(repo, "sender_123", "chat_456")
    assert stats.done_count == 2
    assert stats.dismiss_count == 1
    assert abs(stats.trust_score - 2 / 3) < 0.01


@pytest.mark.unit
def test_get_sender_stats_empty_sender_id(repo):
    """空 sender_id → 返回中性默认画像。"""
    from silo.core.feedback import get_sender_stats

    stats = get_sender_stats(repo, "", "chat_456")
    assert stats.sender_id == ""
    assert stats.trust_score == 0.5
