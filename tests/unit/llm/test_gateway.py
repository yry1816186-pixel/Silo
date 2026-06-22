"""``silo.llm.gateway`` 单元测试 (R2 新增)。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from silo.core.config import LLMConfig, LLMProvider
from silo.llm.budget import BudgetExceededError, TokenBudget, TokenUsage
from silo.llm.errors import (
    AuthenticationError,
    ContextWindowError,
    EmptyResponseError,
    RateLimitError,
)
from silo.llm.gateway import GatewayConfig, LLMGateway
from silo.llm.provider import (
    ChatMessage,
    ChatResponse,
    JSONDict,
    LLMProviderBase,
    ToolChoice,
)


class _MockProvider(LLMProviderBase):
    """可编程的 mock provider, 用于测试 Gateway 行为。"""

    def __init__(
        self,
        *,
        responses: list[ChatResponse | Exception] | None = None,
        is_local: bool = True,
        is_available: bool = True,
    ) -> None:
        self._responses = list(responses or [])
        self._is_local = is_local
        self._is_available = is_available
        self.call_count = 0
        self.calls: list[dict[str, Any]] = []

    @property
    def name(self) -> str:
        return "mock"

    @property
    def is_local(self) -> bool:
        return self._is_local

    def is_available(self) -> bool:
        return self._is_available

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
        tools: list[JSONDict] | None = None,
        tool_choice: ToolChoice = None,
    ) -> ChatResponse:
        self.call_count += 1
        self.calls.append(
            {
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "timeout": timeout,
                "tools": tools,
                "tool_choice": tool_choice,
            }
        )
        if not self._responses:
            return ChatResponse(
                content="ok", model="mock", usage={"prompt_tokens": 10, "completion_tokens": 5}
            )
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture()
def local_config() -> LLMConfig:
    return LLMConfig(provider=LLMProvider.OLLAMA)


@pytest.fixture()
def cloud_config() -> LLMConfig:
    return LLMConfig(
        provider=LLMProvider.DEEPSEEK,
        api_key="sk-test",
        cloud_confirmed=True,
    )


@pytest.fixture()
def budget(tmp_path: Path) -> TokenBudget:
    return TokenBudget(state_file=tmp_path / "budget.json")


# ---------------------------------------------------------------------------
# 基础 chat
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_chat_basic(local_config: LLMConfig, budget: TokenBudget) -> None:
    """基本 chat: Gateway 转发到 provider, 返回响应。"""
    provider = _MockProvider()
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    resp = gw.chat([ChatMessage(role="user", content="hi")])
    assert resp.content == "ok"
    assert provider.call_count == 1


@pytest.mark.unit
def test_chat_records_usage(local_config: LLMConfig, budget: TokenBudget) -> None:
    """调用后用量记录到 budget。"""
    provider = _MockProvider(
        responses=[
            ChatResponse(
                content="ok", model="qwen2.5", usage={"prompt_tokens": 100, "completion_tokens": 50}
            )
        ]
    )
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    gw.chat([ChatMessage(role="user", content="hi")])
    assert budget.today_summary()["tokens_in"] == 100
    assert budget.today_summary()["tokens_out"] == 50


# ---------------------------------------------------------------------------
# 预算超限
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_budget_exceeded_raises(local_config: LLMConfig, budget: TokenBudget) -> None:
    """预算超限时直接抛 BudgetExceededError, 不调 provider。"""
    budget.set_daily_limits(tokens=10)
    budget.record(TokenUsage(prompt_tokens=100, completion_tokens=50, model="x", provider="x"))
    provider = _MockProvider()
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    with pytest.raises(BudgetExceededError):
        gw.chat([ChatMessage(role="user", content="hi")])
    assert provider.call_count == 0  # 预算超限, 不发请求


# ---------------------------------------------------------------------------
# 重试 (分类化)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_retry_on_rate_limit(local_config: LLMConfig, budget: TokenBudget) -> None:
    """RateLimitError 触发退避重试, 最终成功。"""
    provider = _MockProvider(
        responses=[
            RateLimitError("429", provider="ollama"),
            ChatResponse(content="ok", model="x"),
        ]
    )
    gw = LLMGateway(
        provider=provider,
        config=local_config,
        budget=budget,
        gateway_config=GatewayConfig(max_retries=3, base_backoff_seconds=0.01),
    )
    resp = gw.chat([ChatMessage(role="user", content="hi")])
    assert resp.content == "ok"
    assert provider.call_count == 2  # 失败1次 + 成功1次


@pytest.mark.unit
def test_retry_exhausted_raises(local_config: LLMConfig, budget: TokenBudget) -> None:
    """连续 RateLimitError 用尽重试次数后抛错。"""
    provider = _MockProvider(responses=[RateLimitError("429", provider="ollama")] * 5)
    gw = LLMGateway(
        provider=provider,
        config=local_config,
        budget=budget,
        gateway_config=GatewayConfig(max_retries=2, base_backoff_seconds=0.01),
    )
    with pytest.raises(RateLimitError):
        gw.chat([ChatMessage(role="user", content="hi")])
    # 1 (首次) + 2 (重试) = 3 次
    assert provider.call_count == 3


@pytest.mark.unit
def test_no_retry_on_auth_error(local_config: LLMConfig, budget: TokenBudget) -> None:
    """AuthenticationError 不重试, 直接抛。"""
    provider = _MockProvider(responses=[AuthenticationError("401")])
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    with pytest.raises(AuthenticationError):
        gw.chat([ChatMessage(role="user", content="hi")])
    assert provider.call_count == 1  # 不重试


@pytest.mark.unit
def test_context_window_shrinks_messages(local_config: LLMConfig, budget: TokenBudget) -> None:
    """ContextWindowError 自动缩减消息条数重试。"""
    msgs = [ChatMessage(role="user", content=f"msg{i}") for i in range(10)]
    provider = _MockProvider(
        responses=[
            ContextWindowError("too long"),
            ChatResponse(content="ok", model="x"),
        ]
    )
    gw = LLMGateway(
        provider=provider,
        config=local_config,
        budget=budget,
        gateway_config=GatewayConfig(max_retries=2, base_backoff_seconds=0.01),
    )
    gw.chat(msgs)
    # 第一次: 10 条; 第二次缩减到 5 条
    assert provider.calls[0]["messages"] == msgs
    assert len(provider.calls[1]["messages"]) < 10


# ---------------------------------------------------------------------------
# PII 脱敏 (仅云端)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_pii_redacted_on_cloud(cloud_config: LLMConfig, budget: TokenBudget) -> None:
    """云端调用时, 消息内容被脱敏后再发给 provider。"""
    provider = _MockProvider(responses=[ChatResponse(content="ok", model="deepseek-chat")])
    gw = LLMGateway(provider=provider, config=cloud_config, budget=budget)
    gw.chat([ChatMessage(role="user", content="联系 13812345678")])

    sent_content = provider.calls[0]["messages"][0].content
    assert "13812345678" not in sent_content
    assert "[REDACTED:PHONE" in sent_content


@pytest.mark.unit
def test_pii_not_redacted_on_local(local_config: LLMConfig, budget: TokenBudget) -> None:
    """本地 provider 不脱敏 (隐私承诺: 全程本机)。"""
    provider = _MockProvider()
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    gw.chat([ChatMessage(role="user", content="联系 13812345678")])
    sent_content = provider.calls[0]["messages"][0].content
    assert "13812345678" in sent_content  # 原样


@pytest.mark.unit
def test_pii_restore_in_response(cloud_config: LLMConfig, budget: TokenBudget) -> None:
    """响应里的占位符被还原回原文 (本地展示)。"""
    # 模拟 LLM 在响应里引用了占位符
    provider = _MockProvider(
        responses=[ChatResponse(content="已记录 [REDACTED:PHONE:1]", model="deepseek-chat")]
    )
    gw = LLMGateway(provider=provider, config=cloud_config, budget=budget)
    resp = gw.chat([ChatMessage(role="user", content="联系 13812345678")])
    # 响应里的占位符应被还原
    assert "13812345678" in resp.content


@pytest.mark.unit
def test_system_prompt_not_redacted(cloud_config: LLMConfig, budget: TokenBudget) -> None:
    """系统提示词不脱敏 (它是固定模板, 无 PII)。"""
    provider = _MockProvider(responses=[ChatResponse(content="ok", model="deepseek-chat")])
    gw = LLMGateway(provider=provider, config=cloud_config, budget=budget)
    system_msg = ChatMessage(role="system", content="你是助手, 电话 13812345678 是模板示例")
    gw.chat([system_msg, ChatMessage(role="user", content="hi")])
    sent_system = provider.calls[0]["messages"][0].content
    # 系统消息保留原文
    assert "13812345678" in sent_system


# ---------------------------------------------------------------------------
# 空响应
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_empty_response_raises(local_config: LLMConfig, budget: TokenBudget) -> None:
    """LLM 返回空内容 → EmptyResponseError。"""
    provider = _MockProvider(responses=[ChatResponse(content="", model="x")])
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    with pytest.raises(EmptyResponseError):
        gw.chat([ChatMessage(role="user", content="hi")])


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_health_check_reachable(local_config: LLMConfig, budget: TokenBudget) -> None:
    """provider 能 ping 通 → reachable=True。"""
    provider = _MockProvider(responses=[ChatResponse(content="pong", model="x")])
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    report = gw.health_check()
    assert report.configured is True
    assert report.reachable is True
    assert report.ok is True


@pytest.mark.unit
def test_health_check_unreachable(local_config: LLMConfig, budget: TokenBudget) -> None:
    """provider 抛异常 → reachable=False 但有错误信息。"""
    provider = _MockProvider(responses=[RuntimeError("connection refused")])
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    report = gw.health_check()
    assert report.configured is True
    assert report.reachable is False
    assert "connection refused" in report.error


@pytest.mark.unit
def test_health_check_empty_probe_is_unreachable(
    local_config: LLMConfig, budget: TokenBudget
) -> None:
    """健康探针返回空内容时不能假装可达。"""
    provider = _MockProvider(responses=[ChatResponse(content="", model="x")])
    gw = LLMGateway(provider=provider, config=local_config, budget=budget)
    report = gw.health_check()
    assert report.configured is True
    assert report.reachable is False
    assert report.ok is False
    assert "empty" in report.error.lower()
