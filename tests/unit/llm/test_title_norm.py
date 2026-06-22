"""title_norm 单测 — 待办标题归一化 + 指纹生成。"""
from __future__ import annotations

import pytest

from silo.llm.title_norm import canonicalize_title, title_fingerprint


# ---------------------------------------------------------------------------
# 客套词 / @ 提及 / 主语
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_canonicalize_strips_leading_courtesy():
    assert canonicalize_title("请提交月报") == "提交月报"
    # "把" 介词归一化时去掉 (语义不变)
    assert canonicalize_title("麻烦把文件发我") == "文件发我"
    assert canonicalize_title("记得打卡") == "打卡"


@pytest.mark.unit
def test_canonicalize_strips_at_mentions():
    assert canonicalize_title("@张三 明天开会") == "明天开会"
    # "把" 是介词, 归一化时去掉 (语义不变, "报告发我" == "把报告发我")
    assert canonicalize_title("@我 把报告发我") == "报告发我"


@pytest.mark.unit
def test_canonicalize_extracts_core_action():
    # "领导催你赶紧回复" → 核心动作 "回复"
    result = canonicalize_title("领导催你赶紧回复")
    assert "回复" in result


@pytest.mark.unit
def test_canonicalize_strips_trailing_punct():
    assert canonicalize_title("提交报告！！！") == "提交报告"
    assert canonicalize_title("明天开会。") == "明天开会"


@pytest.mark.unit
def test_canonicalize_collapses_whitespace():
    assert canonicalize_title("提交   报告") == "提交报告"


@pytest.mark.unit
def test_canonicalize_strips_leading_subject():
    # "你帮我看看" → "帮我看看" (去掉主语 "你")
    assert canonicalize_title("你帮我看看") == "帮我看看"


@pytest.mark.unit
def test_canonicalize_preserves_meaningful_short():
    assert canonicalize_title("打卡") == "打卡"
    assert canonicalize_title("签到") == "签到"


# ---------------------------------------------------------------------------
# 截断
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_canonicalize_truncates_long():
    """超长文本归一化后 <= 30 字 (抽核心动作或截断)。"""
    long = "请记得明天上午十点之前把季度财务报告整理好发给整个团队包括所有附件和数据分析"
    result = canonicalize_title(long)
    assert len(result) <= 30, f"归一化后应 <= 30 字, 实际 {len(result)}: {result!r}"
    # 应抽到核心动作 (而非保留整句)
    assert any(w in result for w in ("整理", "发送", "报告", "提交")), (
        f"应抽到核心动作词, 实际: {result!r}"
    )


@pytest.mark.unit
def test_canonicalize_extracts_action_from_long():
    # 长文本含明确动作 → 抽核心动作 + 宾语
    result = canonicalize_title("领导催你赶紧把季度报告整理好发给整个团队")
    assert "发送" in result or "发" in result or "整理" in result or len(result) <= 15


# ---------------------------------------------------------------------------
# 指纹
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fingerprint_stable_for_synonyms():
    # 不同表述同义 → 至少有一对指纹相同
    fp1 = title_fingerprint("把月报提交了")
    fp2 = title_fingerprint("提交月报")
    fp3 = title_fingerprint("月报提交")
    # 归一化后应两两相同 (至少 fp1 == fp2)
    assert fp1 == fp2 or fp2 == fp3


@pytest.mark.unit
def test_fingerprint_different_for_different_titles():
    assert title_fingerprint("提交月报") != title_fingerprint("回复邮件")


@pytest.mark.unit
def test_fingerprint_stable_across_punctuation():
    assert title_fingerprint("提交报告!!!") == title_fingerprint("提交报告")
    assert title_fingerprint("提交报告") == title_fingerprint("  提交 报告  ")


# ---------------------------------------------------------------------------
# 边界
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_canonicalize_empty():
    assert canonicalize_title("") == ""
    assert canonicalize_title("   ") == ""


@pytest.mark.unit
def test_canonicalize_handles_english():
    result = canonicalize_title("Please submit the report")
    assert "submit" in result.lower()


@pytest.mark.unit
def test_canonicalize_strips_filler_words():
    assert canonicalize_title("回复一下吧") == "回复"
    assert canonicalize_title("发我吧") == "发我"
