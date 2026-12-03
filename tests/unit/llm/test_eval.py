"""``silo.llm.eval`` 单元测试 (R2 新增)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.llm.eval import (
    DEFAULT_DATASET,
    EvalCase,
    EvalReport,
    evaluate_all,
    evaluate_case,
    format_report,
    load_dataset,
)


@pytest.fixture()
def dataset_file(tmp_path: Path) -> Path:
    """构造一个小数据集。"""
    data = tmp_path / "dataset.jsonl"
    data.write_text(
        "\n".join(
            [
                '{"id":"p1","language":"zh-CN","chat_display":"x","is_group":false,'
                '"messages":[],"expected_todos":[{"title_contains":"月报","priority_le":2}]}',
                '{"id":"n1","language":"zh-CN","chat_display":"x","is_group":false,'
                '"messages":[],"expected_todos":[]}',
                "# 这是一行注释, 应跳过",
                "",
                '{"id":"p2","language":"zh-CN","chat_display":"x","is_group":false,'
                '"messages":[],"expected_todos":[{"title_contains":"报告"}]}',
            ]
        ),
        encoding="utf-8",
    )
    return data


@pytest.mark.unit
def test_default_dataset_is_packaged() -> None:
    """默认 golden set 是包内资源, 安装 wheel 后也应可用。"""
    cases = load_dataset(DEFAULT_DATASET)
    assert DEFAULT_DATASET.is_file()
    assert len(cases) >= 10
    assert any(case.expected_todos for case in cases)


@pytest.mark.unit
def test_load_dataset_skips_comments_and_blanks(dataset_file: Path) -> None:
    """加载数据集: 跳过注释/空行。"""
    cases = load_dataset(dataset_file)
    assert len(cases) == 3
    assert {c.id for c in cases} == {"p1", "n1", "p2"}


@pytest.mark.unit
def test_load_dataset_missing_file_returns_empty(tmp_path: Path) -> None:
    """数据集不存在返回空列表 (不抛)。"""
    cases = load_dataset(tmp_path / "nonexistent.jsonl")
    assert cases == []


@pytest.mark.unit
def test_evaluate_perfect_match() -> None:
    """提取完全正确 → P=R=F1=1.0。"""
    case = EvalCase(
        id="t",
        language="zh-CN",
        chat_display="x",
        is_group=False,
        messages=[],
        expected_todos=[{"title_contains": "月报"}],
    )
    extracted = [{"title": "提交月报", "priority": 2, "due_hint": ""}]
    r = evaluate_case(extracted, case)
    assert r.matched == 1
    assert r.false_positives == 0
    assert r.false_negatives == 0
    assert r.precision == 1.0
    assert r.recall == 1.0
    assert r.f1 == 1.0


@pytest.mark.unit
def test_evaluate_false_positive() -> None:
    """多提取了 → precision 下降。"""
    case = EvalCase(
        id="t",
        language="zh-CN",
        chat_display="x",
        is_group=False,
        messages=[],
        expected_todos=[{"title_contains": "月报"}],
    )
    # 提取了 2 个, 只有 1 个匹配
    extracted = [
        {"title": "月报", "priority": 2},
        {"title": "无关事项", "priority": 3},
    ]
    r = evaluate_case(extracted, case)
    assert r.matched == 1
    assert r.false_positives == 1
    assert r.precision == 0.5
    assert r.recall == 1.0


@pytest.mark.unit
def test_evaluate_false_negative() -> None:
    """少提取了 → recall 下降。"""
    case = EvalCase(
        id="t",
        language="zh-CN",
        chat_display="x",
        is_group=False,
        messages=[],
        expected_todos=[{"title_contains": "月报"}, {"title_contains": "报告"}],
    )
    extracted = [{"title": "月报", "priority": 2}]
    r = evaluate_case(extracted, case)
    assert r.matched == 1
    assert r.false_negatives == 1
    assert r.recall == 0.5


@pytest.mark.unit
def test_priority_constraint() -> None:
    """priority_le 约束生效。"""
    case = EvalCase(
        id="t",
        language="zh-CN",
        chat_display="x",
        is_group=False,
        messages=[],
        expected_todos=[{"title_contains": "月报", "priority_le": 1}],
    )
    # 提取了但 priority=3 (高于阈值), 不算匹配
    extracted = [{"title": "月报", "priority": 3}]
    r = evaluate_case(extracted, case)
    assert r.matched == 0
    assert r.false_negatives == 1


@pytest.mark.unit
def test_evaluate_all_aggregates(dataset_file: Path) -> None:
    """evaluate_all 聚合所有样本。"""

    def extract(case: EvalCase) -> list[dict]:
        # 简单规则: p1 返回正确, n1 返回空, p2 返回正确
        if case.id == "p1":
            return [{"title": "月报", "priority": 2}]
        if case.id == "p2":
            return [{"title": "季度报告", "priority": 2}]
        return []

    report = evaluate_all(extract, dataset=dataset_file)
    assert report.total_cases == 3
    # p1 + p2 各 1 个 expected, 都匹配
    assert report.total_matched == 2
    assert report.total_expected == 2
    assert report.precision == 1.0
    assert report.recall == 1.0


@pytest.mark.unit
def test_format_report_outputs_metrics(dataset_file: Path) -> None:
    """format_report 输出可读字符串。"""
    report = EvalReport(total_cases=10, total_extracted=15, total_expected=12, total_matched=10)
    out = format_report(report)
    assert "Precision" in out
    assert "Recall" in out
    assert "F1" in out
