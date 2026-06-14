"""``silo.llm.budget`` 单元测试 (R2 新增)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.llm.budget import (
    TokenBudget,
    TokenUsage,
)


@pytest.fixture()
def budget(tmp_path: Path) -> TokenBudget:
    """带小限额的预算 (便于测试)。"""
    return TokenBudget(
        state_file=tmp_path / "budget.json",
    )


@pytest.mark.unit
def test_record_usage(budget: TokenBudget) -> None:
    """记录用量后, 今日汇总正确。"""
    budget.record(
        TokenUsage(
            prompt_tokens=100,
            completion_tokens=50,
            model="deepseek-chat",
            provider="deepseek",
        )
    )
    summary = budget.today_summary()
    assert summary["tokens_in"] == 100
    assert summary["tokens_out"] == 50
    assert summary["calls"] == 1


@pytest.mark.unit
def test_is_exceeded_tokens(budget: TokenBudget) -> None:
    """token 超限触发 is_exceeded。"""
    budget.set_daily_limits(tokens=200)
    assert budget.is_exceeded() is False
    budget.record(TokenUsage(prompt_tokens=150, completion_tokens=60, model="x", provider="x"))
    assert budget.is_exceeded() is True


@pytest.mark.unit
def test_is_exceeded_cost(budget: TokenBudget) -> None:
    """成本超限触发 is_exceeded。"""
    budget.set_daily_limits(tokens=1_000_000, cost_yuan=0.01)
    budget.record(
        TokenUsage(
            prompt_tokens=100_000,
            completion_tokens=100_000,
            model="deepseek-chat",
            provider="deepseek",
        )
    )
    # 20 万 token, deepseek-chat: 0.1M input * 1 + 0.1M output * 2 = 0.3 元 > 0.01
    assert budget.is_exceeded() is True


@pytest.mark.unit
def test_remaining_decreases(budget: TokenBudget) -> None:
    """剩余量随记录减少。"""
    budget.set_daily_limits(tokens=1000)
    before = budget.remaining_tokens()
    budget.record(TokenUsage(prompt_tokens=100, completion_tokens=50, model="x", provider="x"))
    after = budget.remaining_tokens()
    assert after == before - 150


@pytest.mark.unit
def test_persistence_across_instances(tmp_path: Path) -> None:
    """状态持久化: 新实例能读到旧记录。"""
    state_file = tmp_path / "budget.json"
    b1 = TokenBudget(state_file=state_file)
    b1.set_daily_limits(tokens=500)
    b1.record(TokenUsage(prompt_tokens=100, completion_tokens=50, model="x", provider="x"))

    b2 = TokenBudget(state_file=state_file)
    assert b2.remaining_tokens() == 500 - 150


@pytest.mark.unit
def test_reset_today(budget: TokenBudget) -> None:
    """reset_today 清零当日用量。"""
    budget.record(TokenUsage(prompt_tokens=100, completion_tokens=50, model="x", provider="x"))
    assert budget.today_summary()["tokens_in"] == 100
    budget.reset_today()
    assert budget.today_summary()["tokens_in"] == 0


@pytest.mark.unit
def test_cost_estimation_local_is_zero(budget: TokenBudget) -> None:
    """本地模型 (ollama) 成本估算为 0。"""
    budget.record(
        TokenUsage(prompt_tokens=10000, completion_tokens=5000, model="qwen2.5", provider="ollama")
    )
    summary = budget.today_summary()
    # ollama 不在 pricing 表, 模糊匹配也找不到 → 0
    assert summary["cost_yuan"] == 0.0


@pytest.mark.unit
def test_cost_estimation_known_model(budget: TokenBudget) -> None:
    """已知模型 (deepseek-chat) 成本能算出。"""
    budget.record(
        TokenUsage(
            prompt_tokens=1_000_000,
            completion_tokens=1_000_000,
            model="deepseek-chat",
            provider="deepseek",
        )
    )
    summary = budget.today_summary()
    # deepseek-chat: 1M input * 1 + 1M output * 2 = 3 元
    assert summary["cost_yuan"] == pytest.approx(3.0, rel=0.01)
