"""``silo.core.importance`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.importance import (
    CHAT_ANALYZE_THRESHOLD,
    MSG_ANALYZE_THRESHOLD,
    filter_messages,
    score_message,
    should_analyze_chat,
)
from silo.core.repository import Repository
from silo.datasources.base import MessageType, RawMessage


@pytest.mark.unit
def test_empty_text_zero_score() -> None:
    """空文本 0 分。"""
    assert score_message("", "张三", False, "me") == 0.0
    assert score_message("   ", "张三", False, "me") == 0.0


@pytest.mark.unit
def test_fragment_zero_score() -> None:
    """碎片消息 0 分。"""
    for text in ["好的", "嗯嗯", "收到", "ok", "明白"]:
        assert score_message(text, "张三", False, "me") == 0.0


@pytest.mark.unit
def test_self_message_zero_score() -> None:
    """自己发的消息 0 分。"""
    assert score_message("明天提交报告", "me", False, "me") == 0.0


@pytest.mark.unit
def test_too_short_zero_score() -> None:
    """1-2 字 0 分。"""
    assert score_message("啊", "张三", False, "me") == 0.0
    assert score_message("好", "张三", False, "me") == 0.0


@pytest.mark.unit
def test_ad_zero_score() -> None:
    """短文本含广告词 0 分。"""
    assert score_message("双十一狂欢秒杀", "商家", False, "me") == 0.0


@pytest.mark.unit
def test_authority_bonus() -> None:
    """老师/领导发的消息有加分。"""
    score_normal = score_message("下周交作业", "同学", False, "me")
    score_authority = score_message("下周交作业", "王老师", False, "me")
    assert score_authority > score_normal
    assert score_authority >= score_normal + 20  # 至少 +25 的权威加分


@pytest.mark.unit
def test_at_mention_bonus() -> None:
    """群聊 @我 有加分。"""
    # @我的 wxid
    s1 = score_message("@me_abc 这件事你处理下", "张三", True, "me_abc")
    # 普通文本
    s2 = score_message("这件事你处理下", "张三", True, "me_abc")
    assert s1 > s2
    assert s1 >= s2 + 30  # +40 的 @加分


@pytest.mark.unit
def test_deadline_bonus() -> None:
    """含截止时间有加分。"""
    s1 = score_message("明天把这个做了", "张三", False, "me")
    s2 = score_message("把这个做了", "张三", False, "me")
    assert s1 > s2


@pytest.mark.unit
def test_action_bonus() -> None:
    """含动作动词有加分。"""
    s1 = score_message("请提交一下报告", "张三", False, "me")
    # s1 含 "提交" 加分
    assert s1 > 0


@pytest.mark.unit
def test_link_penalty() -> None:
    """纯链接被惩罚。"""
    s = score_message("https://example.com/article/12345", "张三", False, "me")
    assert s < 30  # 纯链接通常分很低


@pytest.mark.unit
def test_dismiss_pattern_penalty() -> None:
    """被忽略过的 pattern 有惩罚。"""
    # 用不含广告词的文本 (避免触发 AD_RE 提前返回 0)
    text = "记得明天交一下季度总结"
    s1 = score_message(text, "张三", False, "me", dismiss_patterns={text})
    s2 = score_message(text, "张三", False, "me", dismiss_patterns=None)
    assert s1 < s2, f"{s1} should < {s2}"


@pytest.mark.unit
def test_score_bounds() -> None:
    """分数在 0-100。"""
    # 多种文本
    for text in ["明天10点前提交报告", "好的", "@me_abc 来一下", "广告狂欢", "正常聊天"]:
        s = score_message(text, "张三", True, "me_abc")
        assert 0 <= s <= 100


@pytest.mark.unit
def test_should_analyze_chat(repo: Repository) -> None:
    """低权重会话不分析。"""
    # 默认私聊 60, 群 20
    ok, w = should_analyze_chat("wxid_normal", False, repo)
    assert ok is True
    assert w == 60.0

    # 调到很低
    repo.adjust_chat_weight("wxid_low", -100)
    ok2, w2 = should_analyze_chat("wxid_low", False, repo)
    assert ok2 is False
    assert w2 < CHAT_ANALYZE_THRESHOLD


@pytest.mark.unit
def test_filter_messages_returns_scored(repo: Repository) -> None:
    """filter_messages 只返回通过门槛的消息 + 分数。"""
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c",
            chat_display="x",
            msg_type=MessageType.TEXT,
            text="好的",  # 碎片, 0 分
        ),
        RawMessage(
            source_id="2",
            fingerprint="f2",
            timestamp=100,
            chat_id="c",
            chat_display="x",
            msg_type=MessageType.TEXT,
            text="王老师说明天10点前提交季度报告",
        ),
        RawMessage(
            source_id="3",
            fingerprint="f3",
            timestamp=100,
            chat_id="c",
            chat_display="x",
            msg_type=MessageType.IMAGE,
            text="[图片]",  # 非文本/文件, 跳过
        ),
    ]
    kept = filter_messages(
        msgs, is_group=False, self_username="me", chat_weight=60.0, repo=repo, source_wxid="c"
    )
    # 只有第 2 条通过 (含老师 + 截止 + 动作)
    assert len(kept) == 1
    assert kept[0][0].source_id == "2"
    assert kept[0][1] >= MSG_ANALYZE_THRESHOLD
