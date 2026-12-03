"""``silo.llm.analyzer_rules`` 纯函数测试 (Track D)。

这些函数从 analyzer.py 拆出, 单独测试能锁死规则行为, 改 prompt 时不影响规则兜底。
"""

from __future__ import annotations

import pytest

from silo.llm.analyzer_rules import (
    fallback_due_hint,
    fallback_priority,
    fallback_title,
    looks_like_rule_todo,
)

# ---------------------------------------------------------------------------
# looks_like_rule_todo
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.parametrize(
    ("text", "is_group", "expected"),
    [
        # === 经典: 动作词 + 截止时间 → 是 ===
        ("明天上午把报告发我", False, True),
        ("周五前提交报名表", False, True),
        ("请今晚8点开会", False, True),
        ("周五前交作业", False, True),
        # === v3 新增: 私聊动作词无截止也该是待办 (之前漏判) ===
        ("记得打卡", False, True),
        ("别忘了带钥匙", False, True),
        ("帮忙转发一下", False, True),
        ("把文件整理一下", False, True),
        ("请确认一下", False, True),
        ("你帮我看下这个文档", False, True),
        # === v3 新增: 紧急催促词 + 动作 ===
        ("能不能快点交", False, True),
        ("赶紧回复", False, True),
        ("尽快发我", False, True),
        ("领导催你赶紧回复", False, True),
        # === v3 新增: @所有人 = @我 ===
        ("@所有人 明天9点开会", True, True),
        ("@全体成员 周五前提交报名表", True, True),
        # === v3 新增: @我 + 看一下 (强定向) ===
        ("@我 看一下这个", True, True),
        ("@我 把合同发给我", True, True),
        # === 否定词 → 不是 ===
        ("不用提交了", False, False),
        ("已完成", False, False),
        ("好的收到", False, False),
        ("已读", False, False),
        # === 否定词的例外 (别忘了) → 仍是 ===
        ("别忘了明天交房租", False, True),
        # === 反问/商量语气 → 不是 (防止误报) ===
        ("你能帮我问一下吗", False, False),
        ("你能帮我一下吗", False, False),
        ("可以帮我个忙吗", False, False),
        # === 噪声/闲聊 → 不是 ===
        ("大家记得看看", True, False),
        ("大家周末愉快", True, False),
        ("今天天气真好", False, False),
        ("撤回了一条消息", False, False),
        ("分享一篇文章给你看", False, False),
        ("朋友圈点赞", False, False),
        ("9.9元喝双杯", False, False),
        ("我想借500块", False, False),
        ("下周考抽代", False, False),
        # === 群聊 @别人 → 不是 ===
        ("@张三 你看了吗", True, False),
        # === 边界 ===
        ("x" * 200, False, False),
        ("", False, False),
        ("[微笑]", False, False),
    ],
)
def test_looks_like_rule_todo(text: str, is_group: bool, expected: bool) -> None:
    assert looks_like_rule_todo(text, is_group=is_group) is expected


# ---------------------------------------------------------------------------
# fallback_priority
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fallback_priority_high_for_urgent_words() -> None:
    """文本含紧急词 → priority 1。"""
    assert fallback_priority(50.0, "", text="尽快交") == 1
    assert fallback_priority(50.0, "", text="马上处理") == 1


@pytest.mark.unit
def test_fallback_priority_high_for_urgent_due() -> None:
    """截止时间含"今天/明天/具体时点" → priority 1。"""
    assert fallback_priority(50.0, "明天") == 1
    assert fallback_priority(50.0, "今晚") == 1
    assert fallback_priority(50.0, "下午3点") == 1


@pytest.mark.unit
def test_fallback_priority_high_for_high_score() -> None:
    """importance 评分 >= 75 → priority 1。"""
    assert fallback_priority(75.0, "") == 1
    assert fallback_priority(90.0, "") == 1


@pytest.mark.unit
def test_fallback_priority_default_medium() -> None:
    """无紧急信号 → priority 2 (中)。"""
    assert fallback_priority(50.0, "下周") == 2
    assert fallback_priority(30.0, "") == 2


# ---------------------------------------------------------------------------
# fallback_due_hint
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fallback_due_hint_extracts_time_words() -> None:
    assert "明天" in fallback_due_hint("明天上午交")
    assert "周五" in fallback_due_hint("周五前提交")


@pytest.mark.unit
def test_fallback_due_hint_multiple_matches_joined() -> None:
    """多个时间词用空格连接。"""
    hint = fallback_due_hint("明天下午3点开会")
    assert "明天" in hint


@pytest.mark.unit
def test_fallback_due_hint_empty_when_no_match() -> None:
    assert fallback_due_hint("随便聊聊") == ""


# ---------------------------------------------------------------------------
# fallback_title
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fallback_title_strips_at_mentions() -> None:
    """@昵称 被清除。"""
    title = fallback_title("@张三 明天交报告")
    assert "@" not in title
    assert "明天交报告" in title


@pytest.mark.unit
def test_fallback_title_strips_leading_courtesy() -> None:
    """开头的请/麻烦/记得 被清除。"""
    assert not fallback_title("请明天交报告").startswith("请")
    assert not fallback_title("麻烦回复一下").startswith("麻烦")


@pytest.mark.unit
def test_fallback_title_truncates_long_text() -> None:
    """超长文本截断到 42 字符 + …。"""
    long_text = "这是一个非常非常非常非常非常非常非常非常非常非常非常非常非常非常非常非常非常长的待办标题内容需要被截断处理"
    title = fallback_title(long_text)
    assert len(title) <= 43  # 42 + …
    assert title.endswith("…")


@pytest.mark.unit
def test_fallback_title_stops_at_sentence_end() -> None:
    """句号/问号后截断。"""
    title = fallback_title("明天交报告。另外随便聊聊")
    assert "另外" not in title


@pytest.mark.unit
def test_fallback_title_normalizes_kai_ge_hui() -> None:
    """开个会 → 开会。"""
    title = fallback_title("下午开个会")
    assert "开个会" not in title
    assert "开会" in title


# ---------------------------------------------------------------------------
# 向后兼容: Analyzer 的 @staticmethod 仍可用 (委托到本模块)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_analyzer_static_methods_delegate_correctly() -> None:
    """Analyzer._looks_like_rule_todo 等静态方法委托到 analyzer_rules, 行为一致。"""
    from silo.llm.analyzer import Analyzer

    assert Analyzer._looks_like_rule_todo("明天交报告") is True
    assert Analyzer._looks_like_rule_todo("好的收到") is False
    assert Analyzer._fallback_priority(80.0, "") == 1
    assert "明天" in Analyzer._fallback_due_hint("明天交")
    assert "@" not in Analyzer._fallback_title("@我 提交")
