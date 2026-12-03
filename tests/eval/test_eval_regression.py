"""eval F1 回归门禁 (CI 跑)。

跑完整 eval set, F1 < baseline 则 fail。
用规则层 mock (不消耗 LLM 额度), 测试规则 + 解析层。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from silo.llm.eval import load_dataset
from silo.llm.eval_metrics import aggregate_metrics, check_regression, classify_case

EVAL_DATASET = Path(__file__).parent / "golden" / "messages.jsonl"
BASELINE_FILE = Path(__file__).parent / "baseline.json"
BASELINE_F1 = 0.80


@pytest.fixture
def rule_extract_fn():
    """模拟提取函数 (用规则层), 不调真实 LLM。"""

    def _extract(case):
        from silo.llm.analyzer_rules import (
            fallback_due_hint,
            fallback_priority,
            fallback_title,
            looks_like_rule_todo,
        )

        results = []
        for msg in case.messages:
            text = msg.get("text", "")
            if not looks_like_rule_todo(text, is_group=case.is_group):
                continue
            title = fallback_title(text)
            due_hint = fallback_due_hint(text)
            score = 60.0
            priority = fallback_priority(score, due_hint, text=text)
            results.append({
                "title": title,
                "priority": priority,
                "due_hint": due_hint,
            })
        return results

    return _extract


@pytest.mark.integration
def test_eval_set_size_and_coverage():
    """eval set 覆盖 4 类场景且 >= 100 条。"""
    cases = load_dataset(EVAL_DATASET)
    assert len(cases) >= 100, f"eval set 太小: {len(cases)} (应 >= 100)"

    has_fp = any(len(c.expected_todos) == 0 and c.messages for c in cases)
    has_tp = any(len(c.expected_todos) > 0 for c in cases)
    has_due = any("due_hint_contains" in e for c in cases for e in c.expected_todos)
    has_core = any("core_action" in e for c in cases for e in c.expected_todos)
    assert has_fp, "缺误报场景 (expected=[])"
    assert has_tp, "缺漏报/正例场景"
    assert has_due, "缺截止场景"
    assert has_core, "缺标题场景"


@pytest.mark.integration
def test_eval_f1_regression(rule_extract_fn):
    """F1 不低于 baseline (0.80)。

    本测试用规则层 mock, 验证规则 + 解析层不回退。
    LLM 层的回归由 --run-llm 时单独跑。
    """
    cases = load_dataset(EVAL_DATASET)
    assert len(cases) >= 100, f"eval set 太小: {len(cases)}"

    results = []
    for case in cases:
        extracted = rule_extract_fn(case)
        r = classify_case(extracted, case.expected_todos)
        results.append(r)

    metrics = aggregate_metrics(results)

    # 打印报告 (CI 日志可见)
    print("\n=== Eval Report (规则层) ===")
    print(f"Cases: {len(cases)}")
    print(f"TP={metrics.total_tp} FP={metrics.total_fp} FN={metrics.total_fn}")
    print(f"Precision: {metrics.precision:.1%}")
    print(f"Recall:    {metrics.recall:.1%}")
    print(f"F1:        {metrics.f1:.1%} (baseline: {BASELINE_F1:.0%})")
    print(f"Title accuracy: {metrics.title_accuracy:.1%}")
    print(f"Due parse rate: {metrics.due_parse_rate:.1%}")

    # 写最新 baseline (供 CI 比对)
    if BASELINE_FILE.exists():
        stored = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
        stored_f1 = stored.get("f1", BASELINE_F1)
    else:
        stored_f1 = BASELINE_F1

    assert check_regression(metrics, baseline_f1=BASELINE_F1), (
        f"F1 回归: {metrics.f1:.1%} < {BASELINE_F1:.0%} baseline\n"
        f"  TP={metrics.total_tp} FP={metrics.total_fp} FN={metrics.total_fn}\n"
        f"  误报 {metrics.total_fp} 条, 漏报 {metrics.total_fn} 条"
    )
