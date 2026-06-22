"""eval 分类指标 + F1 门禁。

比原 eval.py 更细的指标:
- 不仅算 TP/FP/FN, 还分别报标题准确率 / 截止解析率
- 提供 check_regression 门禁函数, CI 用

指标定义:
- precision     = TP / (TP + FP)
- recall        = TP / (TP + FN)
- F1            = 2*P*R / (P+R)
- title_accuracy = 标题含核心动作词 + 短 (<=15 字) + 无客套 的样本数
                   / 有 expected 的样本数
- due_parse_rate = due_hint 能被 parse_due_hint 解析的样本数
                   / 有 due_hint 的样本数

设计: 纯函数, 不依赖 LLM/Repository, 可在 CI 用 mock provider 跑。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from silo.llm.due_parser import parse_due_hint


@dataclass(slots=True)
class EvalCaseResult:
    """单样本的分类结果。"""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    title_accurate: bool = False
    title_total: int = 0  # 该 case 内匹配上的 expected 数 (用于聚合 title_accuracy)
    due_parsed: bool = False
    due_total: int = 0  # 该 case 内有 due_hint 的匹配数
    has_due_hint: bool = False
    has_expected: bool = False


@dataclass(slots=True)
class AggregatedMetrics:
    """跨样本汇总指标。"""

    total_tp: int = 0
    total_fp: int = 0
    total_fn: int = 0
    title_accurate_count: int = 0
    title_total: int = 0
    due_parsed_count: int = 0
    due_total: int = 0

    @property
    def precision(self) -> float:
        d = self.total_tp + self.total_fp
        return self.total_tp / d if d else 1.0

    @property
    def recall(self) -> float:
        d = self.total_tp + self.total_fn
        return self.total_tp / d if d else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0

    @property
    def title_accuracy(self) -> float:
        return self.title_accurate_count / self.title_total if self.title_total else 1.0

    @property
    def due_parse_rate(self) -> float:
        return self.due_parsed_count / self.due_total if self.due_total else 1.0


# 标题长度上限 (超过则判 title_accurate=False)
_MAX_TITLE_LEN = 15
# 客套词开头 (出现在标题里则不准确)
_COURTESY_IN_TITLE = re.compile(r"^(请|麻烦|记得|大家|各位|你)")


def classify_case(
    extracted: list[dict[str, Any]],
    expected: list[dict[str, Any]],
) -> EvalCaseResult:
    """分类单个 eval case。

    Args:
        extracted: 提取的 todos (含 title/priority/due_hint)。
        expected: 期望的 todos (含 title_contains/priority_le/core_action)。

    Returns:
        :class:`EvalCaseResult`。
    """
    result = EvalCaseResult()
    result.has_expected = len(expected) > 0

    matched_extracted_idx: set[int] = set()

    for exp in expected:
        found = False
        for i, todo in enumerate(extracted):
            if i in matched_extracted_idx:
                continue
            if _matches_expected(todo, exp):
                matched_extracted_idx.add(i)
                found = True
                # 检查标题准确
                title = str(todo.get("title", ""))
                result.title_total += 1
                if _is_title_accurate(title, exp):
                    result.title_accurate = True
                # 检查 due 解析
                due_hint = str(todo.get("due_hint", ""))
                if due_hint:
                    result.has_due_hint = True
                    result.due_total += 1
                    due_at, _ = parse_due_hint(due_hint)
                    if due_at is not None:
                        result.due_parsed = True
                break
        if found:
            result.tp += 1
        else:
            result.fn += 1

    result.fp = len(extracted) - len(matched_extracted_idx)
    return result


def _matches_expected(todo: dict[str, Any], expected: dict[str, Any]) -> bool:
    """检查 extracted todo 是否匹配 expected 条件。"""
    kw = expected.get("title_contains", "")
    if kw and kw not in str(todo.get("title", "")):
        return False
    if "priority_le" in expected:
        try:
            if int(todo.get("priority", 3)) > int(expected["priority_le"]):
                return False
        except (ValueError, TypeError):
            return False
    if "due_hint_contains" in expected:
        if expected["due_hint_contains"] not in str(todo.get("due_hint", "")):
            return False
    return True


def _is_title_accurate(title: str, expected: dict[str, Any]) -> bool:
    """判断标题是否"准确" (短 + 含核心动作 + 无客套)。"""
    if not title:
        return False
    if len(title) > _MAX_TITLE_LEN:
        return False
    if _COURTESY_IN_TITLE.match(title):
        return False
    core = expected.get("core_action", "")
    if core:
        if not re.search(core, title):
            return False
    return True


def aggregate_metrics(cases: list[EvalCaseResult]) -> AggregatedMetrics:
    """汇总多个 case 的指标。"""
    m = AggregatedMetrics()
    for c in cases:
        m.total_tp += c.tp
        m.total_fp += c.fp
        m.total_fn += c.fn
        # title: 按 case 内匹配数加权
        m.title_total += c.title_total
        if c.title_accurate:
            m.title_accurate_count += c.title_total
        # due: 按 case 内有 due_hint 的匹配数加权
        m.due_total += c.due_total
        if c.due_parsed:
            m.due_parsed_count += c.due_total
    return m


def check_regression(metrics: AggregatedMetrics, baseline_f1: float = 0.80) -> bool:
    """门禁: F1 不低于 baseline。

    用于 CI: PR 改了 prompt/规则后, F1 下降到 baseline 以下则 fail。
    """
    return metrics.f1 >= baseline_f1


__all__ = [
    "AggregatedMetrics",
    "EvalCaseResult",
    "aggregate_metrics",
    "check_regression",
    "classify_case",
]
