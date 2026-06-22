"""eval_metrics 单测 — 分类指标 + F1 门禁。"""
from __future__ import annotations

import pytest

from silo.llm.eval_metrics import (
    AggregatedMetrics,
    EvalCaseResult,
    aggregate_metrics,
    check_regression,
    classify_case,
)


# ---------------------------------------------------------------------------
# classify_case
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_classify_case_true_positive():
    """正确提取 = TP。"""
    extracted = [{"title": "提交月报", "priority": 2, "due_hint": "周五"}]
    expected = [{"title_contains": "月报", "priority_le": 2}]
    result = classify_case(extracted, expected)
    assert result.tp == 1
    assert result.fp == 0
    assert result.fn == 0


@pytest.mark.unit
def test_classify_case_false_positive():
    """提取了不该提取的 = FP。"""
    extracted = [{"title": "点赞", "priority": 3, "due_hint": ""}]
    expected = []
    result = classify_case(extracted, expected)
    assert result.fp == 1
    assert result.tp == 0
    assert result.fn == 0


@pytest.mark.unit
def test_classify_case_false_negative():
    """该提取的没提取 = FN。"""
    extracted = []
    expected = [{"title_contains": "月报"}]
    result = classify_case(extracted, expected)
    assert result.fn == 1
    assert result.tp == 0


@pytest.mark.unit
def test_classify_case_mixed():
    """混合: 2 个对 + 1 个误报 + 1 个漏报。"""
    extracted = [
        {"title": "提交月报", "priority": 2, "due_hint": "周五"},
        {"title": "回复邮件", "priority": 2, "due_hint": ""},
        {"title": "点赞", "priority": 3, "due_hint": ""},  # FP
    ]
    expected = [
        {"title_contains": "月报"},
        {"title_contains": "邮件"},
        {"title_contains": "签到"},  # FN (没提取)
    ]
    result = classify_case(extracted, expected)
    assert result.tp == 2
    assert result.fp == 1
    assert result.fn == 1


# ---------------------------------------------------------------------------
# 标题准确率
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_title_accurate_short_with_core_action():
    """标题短 (<=15) + 含 core_action → title_accurate=True。"""
    extracted = [{"title": "提交月报", "priority": 2}]
    expected = [{"title_contains": "月报", "core_action": "提交"}]
    result = classify_case(extracted, expected)
    assert result.title_accurate is True


@pytest.mark.unit
def test_title_inaccurate_too_long():
    """标题太长 → title_accurate=False。"""
    long_title = "明天上午10点前把月报发给整个团队领导"
    extracted = [{"title": long_title, "priority": 2}]
    expected = [{"title_contains": "月报", "core_action": "提交|发"}]
    result = classify_case(extracted, expected)
    assert result.title_accurate is False


@pytest.mark.unit
def test_title_inaccurate_has_courtesy():
    """标题含客套词 (请/麻烦) → title_accurate=False。"""
    extracted = [{"title": "请提交月报", "priority": 2}]
    expected = [{"title_contains": "月报", "core_action": "提交"}]
    result = classify_case(extracted, expected)
    assert result.title_accurate is False


# ---------------------------------------------------------------------------
# 截止解析率
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_due_parsed_when_parseable():
    """due_hint 能被 parse_due_hint 解析 → due_parsed=True。"""
    extracted = [{"title": "开会", "priority": 2, "due_hint": "周五"}]
    expected = [{"title_contains": "开会"}]
    result = classify_case(extracted, expected)
    assert result.due_parsed is True
    assert result.has_due_hint is True


@pytest.mark.unit
def test_due_not_parsed_when_unparseable():
    """due_hint 无法解析 → due_parsed=False。"""
    extracted = [{"title": "开会", "priority": 2, "due_hint": "有空的时候"}]
    expected = [{"title_contains": "开会"}]
    result = classify_case(extracted, expected)
    assert result.due_parsed is False
    assert result.has_due_hint is True


@pytest.mark.unit
def test_due_not_applicable_when_empty():
    """due_hint 空 → has_due_hint=False (不计入 due_parse_rate)。"""
    extracted = [{"title": "开会", "priority": 2, "due_hint": ""}]
    expected = [{"title_contains": "开会"}]
    result = classify_case(extracted, expected)
    assert result.has_due_hint is False


# ---------------------------------------------------------------------------
# aggregate_metrics
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_aggregate_metrics_basic():
    cases = [
        EvalCaseResult(tp=2, fp=0, fn=0, title_accurate=True, title_total=2,
                       due_parsed=True, due_total=2, has_expected=True, has_due_hint=True),
        EvalCaseResult(tp=1, fp=1, fn=0, title_accurate=False, title_total=1,
                       due_parsed=True, due_total=1, has_expected=True, has_due_hint=True),
        EvalCaseResult(tp=0, fp=0, fn=1, title_accurate=False, title_total=0,
                       due_parsed=False, due_total=0, has_expected=True, has_due_hint=False),
    ]
    m = aggregate_metrics(cases)
    assert m.total_tp == 3
    assert m.total_fp == 1
    assert m.total_fn == 1
    # precision = 3/(3+1) = 0.75
    assert abs(m.precision - 0.75) < 0.01
    # recall = 3/(3+1) = 0.75
    assert abs(m.recall - 0.75) < 0.01
    assert abs(m.f1 - 0.75) < 0.01
    # title: 总 3 个匹配 (2+1+0), 2 个 accurate (case 1)
    assert m.title_accuracy == 2 / 3
    # due: 总 3 个有 due_hint (2+1+0), 3 个 parsed (case1+case2)
    assert m.due_parse_rate == 3 / 3


@pytest.mark.unit
def test_aggregate_metrics_empty():
    m = aggregate_metrics([])
    assert m.total_tp == 0
    assert m.precision == 1.0  # 无数据时定义 1.0
    assert m.recall == 1.0
    assert m.f1 == 1.0


# ---------------------------------------------------------------------------
# check_regression 门禁
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_check_regression_pass_when_above_baseline():
    m = aggregate_metrics([EvalCaseResult(tp=10, fp=0, fn=0)])  # F1=1.0
    assert check_regression(m, baseline_f1=0.80) is True


@pytest.mark.unit
def test_check_regression_fail_when_below_baseline():
    # F1 = 2*0.75*0.75/(0.75+0.75) = 0.75 < 0.80
    m = aggregate_metrics([EvalCaseResult(tp=6, fp=2, fn=2)])
    assert check_regression(m, baseline_f1=0.80) is False


@pytest.mark.unit
def test_check_regression_pass_at_exact_baseline():
    m = aggregate_metrics([EvalCaseResult(tp=8, fp=2, fn=0)])  # P=0.8 R=1.0 → F1≈0.89
    assert check_regression(m, baseline_f1=0.80) is True
