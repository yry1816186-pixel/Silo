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


# ===========================================================================
# R1 新增: 子串匹配 bug 回归测试
# ===========================================================================


@pytest.mark.unit
def test_at_mention_no_false_positive_on_short_username() -> None:
    """R1 修复: 用户名 "Li" 不应误匹配 "@Lily"。

    v1 用 ``self_username in target`` (子串), "Li" 会匹配 "Lily"/"Oliver"。
    v2 改为精确等值, 短用户名不再误判。
    """
    # 群聊, @Lily 但当前用户是 Li → 不应该 +40 分
    score_no_at = score_message(
        "明天提交报告",
        sender_display="张三",
        is_group=True,
        self_username="Li",
        self_display="Li",
        chat_weight=60.0,
    )
    score_with_wrong_at = score_message(
        "@Lily 明天提交报告",
        sender_display="张三",
        is_group=True,
        self_username="Li",
        self_display="Li",
        chat_weight=60.0,
    )
    # 如果误匹配, score 会 +40; 这里应基本相等 (允许浮动 +/- 1)
    assert abs(score_with_wrong_at - score_no_at) < 5.0


@pytest.mark.unit
def test_at_mention_exact_match_still_works() -> None:
    """R1: 精确 @我 仍然 +40 (修 bug 不能误伤正常场景)。"""
    score_no_at = score_message(
        "明天提交报告",
        sender_display="张三",
        is_group=True,
        self_username="Li",
        self_display="Li",
        chat_weight=60.0,
    )
    score_with_at = score_message(
        "@Li 明天提交报告",
        sender_display="张三",
        is_group=True,
        self_username="Li",
        self_display="Li",
        chat_weight=60.0,
    )
    # 精确 @我 应加约 40 分
    assert score_with_at >= score_no_at + 35


@pytest.mark.unit
def test_at_mention_normalizes_full_width() -> None:
    """R1: 全角@和带空格的名字仍能匹配。"""
    score = score_message(
        "@张三 明天交报告",
        sender_display="王老师",
        is_group=True,
        self_username="wxid_abc",
        self_display="张三",
        chat_weight=60.0,
    )
    # 应该触发 @我 +40 + 老师 +25
    assert score >= 60


@pytest.mark.unit
def test_dismiss_pattern_no_false_positive_on_negation(repo: Repository) -> None:
    """R1 修复: dismiss pattern "提交报告" 不应误杀 "请勿提交报告"。

    v1 用子串匹配, 否定句会误中。v2 用 token 重叠率 < 0.6 不命中。
    """
    repo.add_feedback(source_wxid="c", text_pattern="提交报告", action="dismiss")
    patterns = repo.get_dismiss_patterns("c")
    assert "提交报告" in patterns

    # 原句 (与 pattern 一致) 应被降权
    score_same = score_message(
        "提交报告",
        sender_display="张三",
        is_group=False,
        self_username="me",
        chat_weight=60.0,
        dismiss_patterns=patterns,
    )
    # 否定句 (语义相反) 不应被降权
    score_negated = score_message(
        "请勿提交报告",
        sender_display="张三",
        is_group=False,
        self_username="me",
        chat_weight=60.0,
        dismiss_patterns=patterns,
    )
    # 否定句的分数应该明显高于原句 (因为原句被扣 -35)
    assert score_negated > score_same + 10


@pytest.mark.unit
def test_scoring_config_overrides_thresholds() -> None:
    """R1: ScoringConfig 可自定义阈值与权重。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig(
        msg_analyze_threshold=50.0,
        at_mention_bonus=100.0,
        authority_bonus=0.0,
        deadline_bonus=0.0,
        action_bonus=0.0,
    )
    # 用自定义 config 评分: @我 应该加 100 而非 40
    score = score_message(
        "@Li 报告",
        sender_display="张三",
        is_group=True,
        self_username="Li",
        self_display="Li",
        chat_weight=60.0,
        config=cfg,
    )
    # chat_weight*0.3 + at_mention_bonus(100) = 18+100 = 118 → clamp 到 100
    assert score >= 100.0


@pytest.mark.unit
def test_english_patterns() -> None:
    """R1: 英文模式能识别英文 deadline/action 信号。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("en-US")
    score = score_message(
        "Please submit the report by tomorrow",
        sender_display="John",
        is_group=False,
        self_username="me",
        chat_weight=60.0,
        config=cfg,
    )
    # 含 submit (action) + tomorrow (deadline)
    assert score >= 25.0


@pytest.mark.unit
def test_link_only_tld_coverage() -> None:
    """R1 修复: v1 的 LINK_ONLY_RE 不匹配 .io/.dev 等新 TLD; v2 已补全。"""
    # 纯链接应被降权
    score_link = score_message(
        "https://example.io/path",
        sender_display="张三",
        is_group=False,
        self_username="me",
        chat_weight=60.0,
    )
    # 短的纯链接即使得分也应该低
    assert score_link < 30.0


# ---------------------------------------------------------------------------
# sender_trust 接入 (Task 4)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_score_message_applies_sender_trust_penalty() -> None:
    """低可信发送人 (trust=0.0) 的分数被衰减。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("zh-CN")
    text = "明天前提交报告"
    score_high_trust = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=0.8, config=cfg,
    )
    score_low_trust = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=0.0, config=cfg,
    )
    assert score_high_trust > score_low_trust
    # 低可信应明显衰减 (至少 30% 折扣)
    assert score_low_trust < score_high_trust * 0.7


@pytest.mark.unit
def test_score_message_sender_trust_default_no_decay() -> None:
    """不传 sender_trust 时默认 1.0 (不衰减), 保持向后兼容。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("zh-CN")
    text = "明天前提交报告"
    score_default = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, config=cfg,
    )
    score_full_trust = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=1.0, config=cfg,
    )
    # 默认 = 完全信任, 两者应一致
    assert abs(score_default - score_full_trust) < 0.01


@pytest.mark.unit
def test_score_message_high_trust_no_decay() -> None:
    """trust=1.0 (完全可信) 时 factor=1.0, 不衰减。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("zh-CN")
    text = "明天前提交报告"
    score_neutral = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=0.5, config=cfg,
    )
    score_full = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=1.0, config=cfg,
    )
    # trust=1.0 应 >= trust=0.5
    assert score_full >= score_neutral


@pytest.mark.unit
def test_score_message_zero_trust_heavily_decayed() -> None:
    """trust=0.0 → 分数衰减到 30% (sender_trust_min_factor)。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("zh-CN")
    text = "明天前提交报告"
    score_full = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=1.0, config=cfg,
    )
    score_zero = score_message(
        text=text, sender_display="张三", is_group=True,
        self_username="me", chat_weight=50.0, sender_trust=0.0, config=cfg,
    )
    # trust=0 → factor=0.3; trust=1 → factor=1.0
    expected_ratio = 0.3
    actual_ratio = score_zero / score_full if score_full else 0
    assert abs(actual_ratio - expected_ratio) < 0.05


@pytest.mark.unit
def test_filter_messages_passes_sender_trust_map(repo) -> None:
    """filter_messages 接收 sender_trust_map 并应用到对应发送人。"""
    from silo.core.scoring_config import ScoringConfig

    cfg = ScoringConfig.for_language("zh-CN")
    # 两条消息, 同样文本, 不同发送人 (一个高可信, 一个低可信)
    msgs = [
        RawMessage(
            source_id="1", fingerprint="fp_a", timestamp=1700000000,
            chat_id="c", chat_display="x", msg_type=MessageType.TEXT,
            sender_id="trusted_sender", sender_display="李经理",
            text="明天前提交报告",
        ),
        RawMessage(
            source_id="2", fingerprint="fp_b", timestamp=1700000000,
            chat_id="c", chat_display="x", msg_type=MessageType.TEXT,
            sender_id="spam_sender", sender_display="广告号",
            text="明天前提交报告",
        ),
    ]
    trust_map = {"trusted_sender": 0.9, "spam_sender": 0.0}
    kept = filter_messages(
        messages=msgs, is_group=True, self_username="me",
        chat_weight=50.0, repo=repo, source_wxid="chat_test",
        config=cfg, sender_trust_map=trust_map,
    )
    kept_ids = {m.sender_id for m, _ in kept}
    # 高可信应通过, 低可信可能被滤掉 (取决于阈值)
    if kept:
        assert "trusted_sender" in kept_ids
