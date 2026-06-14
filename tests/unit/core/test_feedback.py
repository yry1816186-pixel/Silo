"""``silo.core.feedback`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.feedback import (
    DISMISS_DELTA,
    DONE_DELTA,
    SenderStats,
    extract_pattern,
    feedback_weight,
    record_dismiss,
    record_done,
    record_todo_dismiss_by_id,
    record_todo_done_by_id,
    undo_dismiss,
    undo_done,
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


# ===========================================================================
# R1 新增: undo / 时间衰减 / 返回值 / 可信度
# ===========================================================================


@pytest.mark.unit
def test_undo_dismiss_restores_state_and_weight(repo: Repository) -> None:
    """R1 新增: undo_dismiss 恢复 OPEN + 反向调权重。

    v1 缺这个 API: 误点忽略后权重永久 -5, 无法恢复。
    """
    repo.add_todo(fingerprint="fp1", title="报告", source_wxid="wxid_test")
    todo = repo.list_todos()[0]
    tid = todo.id
    assert tid is not None

    weight_before = repo.get_chat_weight("wxid_test")
    record_dismiss(repo, todo, emit_events=False)
    weight_after_dismiss = repo.get_chat_weight("wxid_test")
    assert weight_after_dismiss == weight_before + DISMISS_DELTA
    assert repo.get_todo(tid).status == TodoStatus.DISMISSED

    # 撤销
    assert undo_dismiss(repo, tid) is True
    assert repo.get_todo(tid).status == TodoStatus.OPEN
    weight_after_undo = repo.get_chat_weight("wxid_test")
    # 撤销后权重应恢复到接近原始值 (反向调整)
    assert abs(weight_after_undo - weight_before) < 1.0


@pytest.mark.unit
def test_undo_done_restores_state(repo: Repository) -> None:
    """R1 新增: undo_done 恢复 OPEN + 反向调权重。"""
    repo.add_todo(fingerprint="fp1", title="报告", source_wxid="wxid_test")
    todo = repo.list_todos()[0]
    tid = todo.id
    assert tid is not None

    record_done(repo, todo, emit_events=False)
    assert repo.get_todo(tid).status == TodoStatus.DONE
    weight_after_done = repo.get_chat_weight("wxid_test")

    assert undo_done(repo, tid) is True
    assert repo.get_todo(tid).status == TodoStatus.OPEN
    weight_after_undo = repo.get_chat_weight("wxid_test")
    # 撤销后权重应回到 done 之前
    assert abs(weight_after_undo - (weight_after_done - DONE_DELTA)) < 1.0


@pytest.mark.unit
def test_undo_returns_false_on_wrong_state(repo: Repository) -> None:
    """R1: 对非 DISMISSED 的 todo 调 undo_dismiss 返回 False。"""
    repo.add_todo(fingerprint="fp1", title="报告", source_wxid="wxid_test")
    todo = repo.list_todos()[0]
    tid = todo.id
    assert tid is not None
    # todo 还是 OPEN, undo_dismiss 应失败
    assert undo_dismiss(repo, tid) is False
    assert undo_done(repo, tid) is False


@pytest.mark.unit
def test_undo_returns_false_on_missing_todo(repo: Repository) -> None:
    """R1: undo 不存在的 id 返回 False, 不抛异常。"""
    assert undo_dismiss(repo, 99999) is False
    assert undo_done(repo, 99999) is False


@pytest.mark.unit
def test_record_by_id_returns_success_bool(repo: Repository) -> None:
    """R1 修复: record_todo_dismiss_by_id 返回 bool, 不再静默 no-op。

    v1 对不存在 id 静默返回 None, UI 误以为成功。
    """
    repo.add_todo(fingerprint="fp1", title="待办", source_wxid="c1")
    tid = repo.list_todos()[0].id
    assert tid is not None
    # 存在 → True
    assert record_todo_dismiss_by_id(repo, tid) is True
    # 不存在 → False
    assert record_todo_dismiss_by_id(repo, 99999) is False
    assert record_todo_done_by_id(repo, 99999) is False


@pytest.mark.unit
def test_feedback_weight_time_decay() -> None:
    """R1 新增: 反馈权重随时间衰减 (30 天半衰期)。"""
    # 刚记录: count=1, age=0
    fresh = feedback_weight(rule_count=1, age_seconds=0)
    # 30 天前
    aged_30d = feedback_weight(rule_count=1, age_seconds=30 * 86400)
    # 60 天前
    aged_60d = feedback_weight(rule_count=1, age_seconds=60 * 86400)

    assert fresh > aged_30d > aged_60d
    # 30 天衰减约一半
    assert 0.4 <= aged_30d / fresh <= 0.6


@pytest.mark.unit
def test_feedback_weight_count_scaling() -> None:
    """R1 新增: 反馈次数越多, 权重越高 (count 缩放)。"""
    age = 0.0
    once = feedback_weight(rule_count=1, age_seconds=age)
    fifty_times = feedback_weight(rule_count=50, age_seconds=age)
    assert fifty_times > once


@pytest.mark.unit
def test_sender_stats_trust_score() -> None:
    """R1 新增: SenderStats.trust_score 按 done/dismiss 比例。"""
    unknown = SenderStats(sender_id="x")
    assert unknown.trust_score == 0.5  # 中性

    trusted = SenderStats(sender_id="x", done_count=9, dismiss_count=1)
    assert trusted.trust_score == pytest.approx(0.9)

    spammy = SenderStats(sender_id="x", done_count=1, dismiss_count=9)
    assert spammy.trust_score == pytest.approx(0.1)


@pytest.mark.unit
def test_extract_pattern_handles_cjk_punctuation() -> None:
    """R1 修复: extract_pattern 覆盖 CJK 全角标点。

    v1 的 _PUNCT 集合缺《》「」等, 导致标题里的引号没被去掉。
    """
    # 含 CJK 全角标点
    assert extract_pattern("《季度报告》") == "《季度报告》".replace("《", "").replace("》", "")
    # 「...」也应去掉
    p = extract_pattern("「紧急」提交")
    assert "「" not in p
    assert "」" not in p
