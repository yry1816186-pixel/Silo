"""LLM 评测集 (R2 新增) — prompt 即产品, 必须有 golden set 回归。

用法::

    # 用 mock provider 跑 (CI 用, 不消耗额度)
    silo eval

    # 用真实 provider 跑 (开发用)
    silo eval --real

    # 指定数据集
    silo eval --dataset tests/eval/golden/messages.jsonl

数据集格式 (JSONL, 每行一个样本)::

    {
      "id": "case_001",
      "language": "zh-CN",
      "chat_display": "工作群",
      "is_group": true,
      "messages": [
        {"sender": "李经理", "text": "@张三 明天10点前把月报发我", "ts": 1700000000}
      ],
      "expected_todos": [
        {"title_contains": "月报", "priority_le": 2}
      ]
    }

评测指标:
    - precision = 提取且正确的待办 / 提取总数
    - recall = 提取且正确的待办 / 期望总数
    - F1 = 2*P*R / (P+R)

CI 回归门禁 (``tests/eval/test_eval_regression.py``) 用规则层 mock 跑完整 golden
set, 验证规则 + 解析层不回退 (F1 < baseline 则 fail); 不消耗 LLM 额度。
LLM prompt 层的回归由 ``silo eval --real`` 单独跑 (消耗额度, 不进 CI)。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# 内置 golden set 路径 (作为包数据随 wheel/sdist 分发, CI 和安装后均可跑)
DEFAULT_DATASET = Path(__file__).with_name("eval_data") / "messages.jsonl"


@dataclass(frozen=True, slots=True)
class EvalCase:
    """单个评测样本。"""

    id: str
    language: str
    chat_display: str
    is_group: bool
    messages: list[dict[str, Any]]
    expected_todos: list[dict[str, Any]]  # 每项含 title_contains / priority_le 等


@dataclass(slots=True)
class EvalResult:
    """单样本评测结果。"""

    case_id: str
    extracted: list[dict[str, Any]] = field(default_factory=list)
    expected: list[dict[str, Any]] = field(default_factory=list)
    matched: int = 0
    false_positives: int = 0
    false_negatives: int = 0

    @property
    def precision(self) -> float:
        total_extracted = self.matched + self.false_positives
        return self.matched / total_extracted if total_extracted else 1.0

    @property
    def recall(self) -> float:
        total_expected = self.matched + self.false_negatives
        return self.matched / total_expected if total_expected else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0


@dataclass(slots=True)
class EvalReport:
    """整体评测报告 (跨样本汇总)。"""

    total_cases: int = 0
    total_extracted: int = 0
    total_expected: int = 0
    total_matched: int = 0
    per_case: list[EvalResult] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return self.total_matched / self.total_extracted if self.total_extracted else 1.0

    @property
    def recall(self) -> float:
        return self.total_matched / self.total_expected if self.total_expected else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) > 0 else 0.0


def load_dataset(path: Path = DEFAULT_DATASET) -> list[EvalCase]:
    """加载 JSONL 数据集。"""
    if not path.exists():
        log.warning("评测数据集不存在: %s", path)
        return []
    cases: list[EvalCase] = []
    for line_num, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            data = json.loads(line)
            cases.append(
                EvalCase(
                    id=data.get("id", f"case_{line_num}"),
                    language=data.get("language", "zh-CN"),
                    chat_display=data.get("chat_display", ""),
                    is_group=data.get("is_group", False),
                    messages=data.get("messages", []),
                    expected_todos=data.get("expected_todos", []),
                )
            )
        except (json.JSONDecodeError, KeyError) as e:
            log.warning("评测样本第 %d 行解析失败: %s", line_num, e)
    return cases


def _todo_matches_expected(todo: dict[str, Any], expected: dict[str, Any]) -> bool:
    """检查提取的 todo 是否匹配 expected 条件。"""
    # title_contains: title 含关键词
    kw = expected.get("title_contains", "")
    if kw and kw not in todo.get("title", ""):
        return False
    # priority_le: priority <= 阈值
    if "priority_le" in expected:
        try:
            if int(todo.get("priority", 3)) > int(expected["priority_le"]):
                return False
        except (ValueError, TypeError):
            return False
    # due_hint_contains: 截止时间含关键词 (可选)
    # due_hint_contains: 截止时间含关键词 (可选); 缺失或匹配都算通过
    if "due_hint_contains" not in expected:
        return True
    return expected["due_hint_contains"] in todo.get("due_hint", "")


def evaluate_case(extracted: list[dict[str, Any]], case: EvalCase) -> EvalResult:
    """对单样本评测。"""
    result = EvalResult(
        case_id=case.id,
        extracted=extracted,
        expected=case.expected_todos,
    )

    # 每个 expected 尝试在 extracted 里找匹配
    matched_extracted_idx: set[int] = set()
    for exp in case.expected_todos:
        found = False
        for i, todo in enumerate(extracted):
            if i not in matched_extracted_idx and _todo_matches_expected(todo, exp):
                matched_extracted_idx.add(i)
                found = True
                break
        if found:
            result.matched += 1
        else:
            result.false_negatives += 1

    # 未匹配的 extracted 都是 false positive
    result.false_positives = len(extracted) - len(matched_extracted_idx)
    return result


def evaluate_all(
    extract_fn: Any,
    *,
    dataset: Path = DEFAULT_DATASET,
) -> EvalReport:
    """跑完整评测。

    Args:
        extract_fn: 一个可调用对象, 接收 :class:`EvalCase`, 返回
            ``list[dict]`` (提取的 todos, 每项含 title/priority/due_hint)。
        dataset: 数据集路径。

    Returns:
        :class:`EvalReport`。
    """
    cases = load_dataset(dataset)
    report = EvalReport(total_cases=len(cases))
    for case in cases:
        try:
            extracted = extract_fn(case)
        except Exception:
            log.exception("样本 %s 提取失败", case.id)
            extracted = []
        r = evaluate_case(extracted, case)
        report.per_case.append(r)
        report.total_extracted += len(extracted)
        report.total_expected += len(case.expected_todos)
        report.total_matched += r.matched
    return report


def format_report(report: EvalReport) -> str:
    """格式化报告为可读字符串 (CLI 输出用)。"""
    lines = [
        "=" * 56,
        "  Silo LLM 评测报告",
        "=" * 56,
        f"样本数:      {report.total_cases}",
        f"提取待办:    {report.total_extracted}",
        f"期望待办:    {report.total_expected}",
        f"正确匹配:    {report.total_matched}",
        "",
        f"Precision:   {report.precision:.1%}",
        f"Recall:      {report.recall:.1%}",
        f"F1:          {report.f1:.1%}",
        "=" * 56,
    ]
    if report.per_case:
        lines.append("  逐样本明细:")
        for r in report.per_case[:20]:
            status = "✓" if r.f1 >= 0.99 else ("⚠" if r.f1 >= 0.5 else "✗")
            lines.append(
                f"  {status} {r.case_id}: P={r.precision:.0%} R={r.recall:.0%} "
                f"(extracted={len(r.extracted)}, expected={len(r.expected)})"
            )
    return "\n".join(lines)


__all__ = [
    "DEFAULT_DATASET",
    "EvalCase",
    "EvalReport",
    "EvalResult",
    "evaluate_all",
    "evaluate_case",
    "format_report",
    "load_dataset",
]
