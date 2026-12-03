"""Agent 答案有用性评测 (Track A2)。

与 :mod:`silo.llm.eval` (待办抽取 F1) 互补: 后者测"消息里能不能提取出待办",
本模块测"用户问一句话, agent 的回答到底有没有用"。

评测维度 (对一个 agent 回答打分, 不是抽取 F1):
    - ``answer_contains``: 答案必须包含这些关键词 (信息命中)
    - ``answer_not_contains``: 答案不能出现这些词 (防幻觉/防泄露)
    - ``must_have_source_kind``: 来源里必须含某类来源 (引文完整)
    - ``min_tool_calls``: 至少调用 N 次工具 (真去搜了, 不是瞎答)
    - ``max_tool_calls``: 最多调用 N 次 (没卡循环)
    - ``must_mention_chat``: 答案/来源必须引用某个会话名

数据集是声明式 JSONL, 改 prompt / 改归一化 / 改 force_answer 时跑回归,
有用性下降则 fail。CI 不依赖网络 (provider 是 scripted)。

用法::

    from silo.agent.qa_eval import load_qa_dataset, evaluate_qa, format_qa_report

    cases = load_qa_dataset()
    report = evaluate_qa(cases, run_fn=my_agent_run)
    print(format_qa_report(report))
    assert report.usefulness >= 0.9
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

log = logging.getLogger(__name__)

DEFAULT_QA_DATASET = Path(__file__).with_name("qa_eval_data") / "agent_qa.jsonl"


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------


class _AgentRunFn(Protocol):
    def __call__(self, question: str, **kwargs: Any) -> Any: ...


@dataclass(frozen=True, slots=True)
class QACase:
    """单条 golden Q&A。

    每条 case 描述: 在给定上下文数据下, 用户问 ``question``, 一个 *正确工作的*
    agent 的回答应该满足 ``assertions`` 里全部断言。
    """

    id: str
    question: str
    #: 上下文数据 (脱敏)。setup_fn 名 → 在测试侧 patch 出对应数据。
    #: 约定 key: ``todos`` (list[dict]), ``messages`` (list[dict]), ``files`` (list[dict])
    context: dict[str, list[dict[str, Any]]]
    #: 答案断言。支持的 key:
    #:   answer_contains: list[str] — 答案必须包含
    #:   answer_not_contains: list[str] — 答案禁止出现 (防幻觉)
    #:   must_have_source_kind: list[str] — 来源里必须出现这些 kind
    #:   min_tool_calls / max_tool_calls: int
    #:   must_mention_chat: list[str] — 答案或来源必须引用该会话名
    assertions: dict[str, Any]


@dataclass(slots=True)
class QACaseResult:
    """单条 case 的评测结果。"""

    case_id: str
    passed: bool = True
    failures: list[str] = field(default_factory=list)

    @property
    def score(self) -> float:
        return 1.0 if self.passed else 0.0


@dataclass(slots=True)
class QAReport:
    """整体评测报告。"""

    total: int = 0
    passed: int = 0
    per_case: list[QACaseResult] = field(default_factory=list)

    @property
    def usefulness(self) -> float:
        """有用性 = 通过率。低于阈值说明 agent 整体退化了。"""
        return self.passed / self.total if self.total else 0.0


# ---------------------------------------------------------------------------
# 加载
# ---------------------------------------------------------------------------


def load_qa_dataset(path: Path = DEFAULT_QA_DATASET) -> list[QACase]:
    """加载 JSONL 数据集。"""
    if not path.exists():
        log.warning("QA 评测数据集不存在: %s", path)
        return []
    cases: list[QACase] = []
    for line_num, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            data = json.loads(line)
        except json.JSONDecodeError as e:
            log.warning("QA 样本第 %d 行解析失败: %s", line_num, e)
            continue
        cases.append(
            QACase(
                id=data.get("id", f"qa_{line_num}"),
                question=data.get("question", ""),
                context=data.get("context", {}),
                assertions=data.get("assertions", {}),
            )
        )
    return cases


# ---------------------------------------------------------------------------
# 断言
# ---------------------------------------------------------------------------


def _check_answer_contains(answer: str, keywords: list[str]) -> list[str]:
    """答案必须包含所有关键词, 否则返回失败描述。"""
    fails: list[str] = []
    for kw in keywords:
        if kw and kw not in answer:
            fails.append(f"答案缺少关键词 '{kw}'")
    return fails


def _check_answer_not_contains(answer: str, banned: list[str]) -> list[str]:
    """答案禁止出现这些词 (防幻觉)。"""
    fails: list[str] = []
    for kw in banned:
        if kw and kw in answer:
            fails.append(f"答案出现了禁止词 '{kw}' (疑似幻觉)")
    return fails


def _check_source_kinds(sources: list[dict[str, Any]], kinds: list[str]) -> list[str]:
    """来源里必须出现这些 kind。"""
    present = {s.get("kind") for s in sources}
    fails: list[str] = []
    for k in kinds:
        if k and k not in present:
            fails.append(f"来源缺少 kind='{k}'")
    return fails


def _check_tool_calls(n: int, lo: int | None, hi: int | None) -> list[str]:
    fails: list[str] = []
    if lo is not None and n < lo:
        fails.append(f"工具调用次数 {n} < 最小 {lo} (没真去搜)")
    if hi is not None and n > hi:
        fails.append(f"工具调用次数 {n} > 最大 {hi} (疑似卡循环)")
    return fails


def _check_mention_chat(answer: str, sources: list[dict[str, Any]], chats: list[str]) -> list[str]:
    """答案文本或任一来源必须引用会话名。"""
    all_text = answer + " " + json.dumps(sources, ensure_ascii=False)
    fails: list[str] = []
    for chat in chats:
        if chat and chat not in all_text:
            fails.append(f"未引用会话 '{chat}'")
    return fails


def evaluate_qa_case(response: Any, case: QACase) -> QACaseResult:
    """对单条 case 跑断言。

    Args:
        response: AgentResponse (或任何有 ``answer`` / ``sources`` / ``tool_calls_made``
            属性的对象, 也支持 dict)。
        case: golden case。
    """
    # 兼容 dataclass / dict
    if isinstance(response, dict):
        answer = str(response.get("answer", ""))
        sources = list(response.get("sources", []))
        tool_calls = int(response.get("tool_calls_made", 0))
    else:
        answer = str(getattr(response, "answer", "") or "")
        sources = list(getattr(response, "sources", []) or [])
        tool_calls = int(getattr(response, "tool_calls_made", 0) or 0)

    a = case.assertions
    failures: list[str] = []
    failures += _check_answer_contains(answer, a.get("answer_contains", []))
    failures += _check_answer_not_contains(answer, a.get("answer_not_contains", []))
    failures += _check_source_kinds(sources, a.get("must_have_source_kind", []))
    failures += _check_tool_calls(
        tool_calls,
        a.get("min_tool_calls"),
        a.get("max_tool_calls"),
    )
    failures += _check_mention_chat(answer, sources, a.get("must_mention_chat", []))

    return QACaseResult(case_id=case.id, passed=not failures, failures=failures)


def evaluate_qa(
    cases: list[QACase],
    run_fn: Callable[[QACase], Any],
) -> QAReport:
    """跑完整 QA 评测。

    Args:
        cases: golden cases。
        run_fn: 接收 :class:`QACase`, 返回 AgentResponse (测试侧负责把 context
            patch 进 agent 能看到的数据源)。

    Returns:
        :class:`QAReport`。
    """
    report = QAReport(total=len(cases))
    for case in cases:
        try:
            response = run_fn(case)
        except Exception:
            log.exception("QA case %s run_fn 抛异常", case.id)
            response = {"answer": "", "sources": [], "tool_calls_made": 0}
        r = evaluate_qa_case(response, case)
        report.per_case.append(r)
        if r.passed:
            report.passed += 1
    return report


def format_qa_report(report: QAReport) -> str:
    """格式化报告 (CLI / 日志用)。"""
    lines = [
        "=" * 56,
        "  Silo Agent 答案有用性评测",
        "=" * 56,
        f"样本数: {report.total}",
        f"通过数: {report.passed}",
        f"有用性: {report.usefulness:.1%}",
        "=" * 56,
    ]
    if report.per_case:
        lines.append("  逐样本明细:")
        for r in report.per_case:
            mark = "✓" if r.passed else "✗"
            lines.append(f"  {mark} {r.case_id}")
            for f in r.failures:
                lines.append(f"      - {f}")
    return "\n".join(lines)


__all__ = [
    "DEFAULT_QA_DATASET",
    "QACase",
    "QACaseResult",
    "QAReport",
    "evaluate_qa",
    "evaluate_qa_case",
    "format_qa_report",
    "load_qa_dataset",
]
