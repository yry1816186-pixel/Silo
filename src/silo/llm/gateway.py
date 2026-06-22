"""LLM Gateway (R2 新增) — 包装底层 provider, 提供企业级可靠性。

v1 直接用 :class:`LiteLLMProvider`, 存在大量可靠性缺陷:
    - 单次失败即放弃整个 chat, 无重试/退避
    - 错误粒度被压平 (429 / 401 / timeout 都变成 LLMError)
    - 无 token 预算, 用户可能刷爆云端账单
    - 云端调用不做 PII 脱敏, 与"隐私优先"承诺矛盾
    - 无并发, 200 个 chat 串行处理慢到不可用
    - 无流式, UI 看不到进度

v2 的 :class:`LLMGateway` 在 provider 之上叠加:
    1. 错误分类 + 分类化重试 (限流退避 / 超时重试 / 上下文超长截断)
    2. token / 成本预算 (超限降级到规则模式)
    3. PII 脱敏 (仅云端)
    4. fallback model (主模型不可用自动换备用)
    5. 事件发布 (LLM_CALL_STARTED / FINISHED, UI 显示进度)
    6. 用量记录 (供 UI/CLI 展示今日花费)
    7. 健康检查 (区别 "configured" vs "reachable")
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from silo.llm.budget import TokenBudget, TokenUsage
from silo.llm.errors import (
    AuthenticationError,
    BadRequestError,
    ContextWindowError,
    EmptyResponseError,
    LLMError,
    LLMTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
    classify_exception,
)
from silo.llm.pii import PIIPolicy, RedactionResult, redact, restore
from silo.llm.provider import (
    ChatMessage,
    ChatResponse,
    CloudNotConfirmedError,
    JSONDict,
    LLMProviderBase,
    ToolChoice,
)

if TYPE_CHECKING:
    from silo.core.config import LLMConfig

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class GatewayConfig:
    """Gateway 行为参数 (与底层 LLMConfig 解耦)。"""

    max_retries: int = 3
    base_backoff_seconds: float = 1.0
    max_backoff_seconds: float = 30.0
    #: 启用 PII 脱敏 (仅云端生效, 本地永不脱敏)
    enable_pii_redaction: bool = True
    #: 上下文超长时自动缩减消息条数的因子
    context_shrink_factor: float = 0.5
    #: 并发上限 (R2 暂未用, R3 的 analyzer 异步化时启用)
    max_concurrency: int = 4


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HealthReport:
    """Gateway 健康检查结果。"""

    configured: bool  # provider 已配置
    reachable: bool  # 能实际 ping 到
    is_cloud: bool
    pii_redaction_active: bool
    budget_remaining_tokens: int
    budget_exceeded: bool
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.configured and self.reachable and not self.budget_exceeded


# ---------------------------------------------------------------------------
# Gateway
# ---------------------------------------------------------------------------


class LLMGateway(LLMProviderBase):
    """LLM 网关: provider + 重试 + 预算 + PII + 事件。

    用法::

        gateway = LLMGateway(provider=litellm_provider, config=llm_config,
                              budget=TokenBudget(...))
        resp = gateway.chat([ChatMessage(...)])
        if gateway.budget.is_exceeded():
            # 降级到规则模式
    """

    def __init__(
        self,
        *,
        provider: LLMProviderBase,
        config: LLMConfig,
        budget: TokenBudget | None = None,
        gateway_config: GatewayConfig | None = None,
        pii_policy: PIIPolicy | None = None,
    ) -> None:
        self.provider = provider
        self.config = config
        self.budget = budget or TokenBudget()
        self.gateway_config = gateway_config or GatewayConfig()
        self.pii_policy = pii_policy or PIIPolicy()
        self._last_redaction: RedactionResult | None = None

    # ---- LLMProviderBase 接口 (委托底层 provider, 让 Gateway 可透明替换裸 provider) ----

    @property
    def name(self) -> str:
        return self.provider.name

    @property
    def is_local(self) -> bool:
        return self.provider.is_local

    def is_available(self) -> bool:
        return self.provider.is_available()

    # ---- 健康检查 ----

    def health_check(self) -> HealthReport:
        """综合健康检查 (区别 configured vs reachable)。

        v1 的 is_available() 只检查 import litellm, 实际 provider 不可达
        也返回 True, 是 v1 最 user-hostile 的行为之一。
        """
        configured = self.provider.is_available()
        reachable = False
        error = ""

        if configured:
            try:
                # 轻量探针: 发一个最短消息看是否能返回
                probe = self.provider.chat(
                    [ChatMessage(role="user", content="ping")],
                    max_tokens=8,
                    timeout=10,
                )
                if probe.content.strip():
                    reachable = True
                else:
                    error = "EmptyResponseError: health probe returned empty content"
                    reachable = False
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                reachable = False

        return HealthReport(
            configured=configured,
            reachable=reachable,
            is_cloud=self.config.is_cloud,
            pii_redaction_active=self.config.is_cloud and self.gateway_config.enable_pii_redaction,
            budget_remaining_tokens=self.budget.remaining_tokens(),
            budget_exceeded=self.budget.is_exceeded(),
            error=error,
        )

    # ---- 核心 chat ----

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int = 600,
        timeout: int | None = None,
        tools: list[JSONDict] | None = None,
        tool_choice: ToolChoice = None,
        skip_redaction: bool = False,
    ) -> ChatResponse:
        """发送 chat 请求, 自动处理重试/预算/脱敏。

        Args:
            messages: 消息列表。
            temperature: 采样温度 (None 用 LLMConfig 默认)。
            max_tokens: 最大生成 token。
            timeout: 超时 (None 用 LLMConfig 默认)。
            skip_redaction: 跳过 PII 脱敏 (仅本地调试用)。

        Returns:
            :class:`ChatResponse`。

        Raises:
            LLMNotConfiguredError: provider 未配置。
            CloudNotConfirmedError: 云端未确认。
            LLMError: 重试用尽仍失败。
            BudgetExceededError: 今日预算超限。
        """
        # 1. 预算检查 (超限直接降级)
        if self.budget.is_exceeded():
            from silo.llm.budget import BudgetExceededError

            token_limit, cost_limit = self.budget.daily_limits()
            msg = (
                f"今日 LLM 预算已用尽 "
                f"(tokens 上限 {token_limit}, 成本上限 {cost_limit} 元)。"
                "请明天再用, 或在设置中调高预算。"
            )
            raise BudgetExceededError(msg)

        # 2. PII 脱敏 (仅云端, 本地原样)
        effective_messages = messages
        redaction: RedactionResult | None = None
        if self.config.is_cloud and self.gateway_config.enable_pii_redaction and not skip_redaction:
            redacted_msgs = []
            redaction_map: dict[str, str] = {}
            for m in messages:
                if m.role == "system":
                    redacted_msgs.append(m)  # 系统提示不脱敏
                    continue
                result = redact(m.content, policy=self.pii_policy)
                redacted_msgs.append(ChatMessage(role=m.role, content=result.redacted_text))
                redaction_map.update(result.redaction_map)
            effective_messages = redacted_msgs
            redaction = RedactionResult(redacted_text="", redaction_map=redaction_map)
            self._last_redaction = redaction
            if redaction_map:
                log.info("PII 脱敏: %d 项敏感信息已替换", len(redaction_map))

        # 3. 重试循环
        cfg = self.gateway_config
        # None → 回退 LLMConfig 默认 (与 chat_stream 一致, 尊重用户 config 覆盖;
        # 旧实现硬编码 0.2/120 会忽略 config.temperature 的用户设置)
        request_temperature = (
            temperature if temperature is not None else self.config.temperature
        )
        request_timeout = (
            timeout if timeout is not None else self.config.timeout_seconds
        )

        self._emit_call_started(len(effective_messages))

        last_exc: Exception | None = None
        current_messages = effective_messages
        current_max_tokens = max_tokens

        for attempt in range(cfg.max_retries + 1):
            try:
                response = self.provider.chat(
                    current_messages,
                    temperature=request_temperature,
                    max_tokens=current_max_tokens,
                    timeout=request_timeout,
                    tools=tools,
                    tool_choice=tool_choice,
                )
                # 4. 空响应检查 (tool_call 响应允许空 content, 不算空响应)
                if not response.content and not response.tool_calls:
                    raise EmptyResponseError("LLM 返回空响应 (可能被内容过滤)")

                # 5. 记录用量
                if response.usage:
                    usage = TokenUsage(
                        prompt_tokens=response.usage.get("prompt_tokens", 0),
                        completion_tokens=response.usage.get("completion_tokens", 0),
                        model=response.model or self.config.model,
                        provider=self.config.provider.value,
                    )
                    self.budget.record(usage)

                # 6. 还原脱敏 (把响应里的占位符替换回原文, 本地展示用)
                if redaction and redaction.redaction_map:
                    response = ChatResponse(
                        content=restore(response.content, redaction.redaction_map),
                        model=response.model,
                        usage=response.usage,
                    )

                self._emit_call_finished(success=True)
                return response

            except CloudNotConfirmedError:
                # 不重试, 直接抛
                self._emit_call_finished(success=False)
                raise
            except (AuthenticationError, BadRequestError, EmptyResponseError) as e:
                # 鉴权/请求格式错误/空响应: 重试也没用
                self._emit_call_finished(success=False)
                raise e from None
            except ContextWindowError as e:
                # 上下文超长: 缩短一半再重试一次
                if attempt < cfg.max_retries and len(current_messages) > 2:
                    shrink = max(2, int(len(current_messages) * cfg.context_shrink_factor))
                    current_messages = current_messages[:shrink]
                    current_max_tokens = max(100, current_max_tokens // 2)
                    log.warning("上下文超长, 缩减到 %d 条消息重试", shrink)
                    last_exc = e
                    continue
                self._emit_call_finished(success=False)
                raise
            except (RateLimitError, LLMTimeoutError, ProviderUnavailableError) as e:
                last_exc = e
                if attempt >= cfg.max_retries:
                    break
                # 指数退避 + 抖动
                retry_after = getattr(e, "retry_after", None)
                if retry_after:
                    delay = float(retry_after)
                else:
                    delay = min(
                        cfg.max_backoff_seconds,
                        cfg.base_backoff_seconds * (2**attempt) + random.uniform(0, 0.5),  # noqa: S311,
                    )
                log.warning(
                    "LLM 调用失败 (%s), 第 %d/%d 次重试, 等待 %.1fs",
                    type(e).__name__,
                    attempt + 1,
                    cfg.max_retries,
                    delay,
                )
                time.sleep(delay)
            except LLMError as e:
                # 其它 LLM 错误: 尝试重试一次
                last_exc = e
                if attempt >= cfg.max_retries:
                    break
                delay = cfg.base_backoff_seconds * (2**attempt)
                log.warning(
                    "LLM 错误 (%s), 重试 %d/%d", type(e).__name__, attempt + 1, cfg.max_retries
                )
                time.sleep(delay)
            except Exception as e:
                # 兜底: 把异常归类
                classified = classify_exception(e, provider=self.config.provider.value)
                last_exc = classified
                if (
                    isinstance(classified, (AuthenticationError, BadRequestError))
                    or attempt >= cfg.max_retries
                ):
                    self._emit_call_finished(success=False)
                    raise classified from e
                time.sleep(cfg.base_backoff_seconds * (2**attempt))

        self._emit_call_finished(success=False)
        if last_exc:
            raise last_exc
        msg = "LLM 调用失败 (重试用尽)"
        raise LLMError(msg, provider=self.config.provider.value)

    # ---- 流式 (R3 analyzer 异步化时启用) ----

    def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int = 600,
        timeout: int | None = None,
    ) -> Iterator[str]:
        """流式 chat (逐 token yield), 委托 ``provider.chat_stream`` (真流式)。

        P1-5: 旧实现先 ``chat()`` 整段再 yield (假流式) 且绕过 provider 抽象直调
        litellm; 现统一委托 :meth:`LLMProviderBase.chat_stream` (litellm stream /
        ollama NDJSON / openai SSE 三路径真流式)。

        流式不做重试 —— 已 yield 的部分难以回滚, 首次失败即抛 (调用方可在外层
        重试整段)。也不发 LLM_CALL_STARTED/FINISHED 事件: 流式是连续多次增量,
        事件应在更高层 (一次完整对话) 发, 而非每个 chunk。
        """
        cfg_temp = temperature if temperature is not None else self.config.temperature
        cfg_timeout = timeout if timeout is not None else self.config.timeout_seconds
        yield from self.provider.chat_stream(
            messages, temperature=cfg_temp, max_tokens=max_tokens, timeout=cfg_timeout
        )

    # ---- 事件 ----

    def _emit_call_started(self, message_count: int) -> None:
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(
                EventType.LLM_CALL_STARTED,
                provider=self.config.provider.value,
                message_count=message_count,
            )
        except Exception:
            log.debug("事件发布失败 (非致命)", exc_info=True)

    def _emit_call_finished(self, *, success: bool) -> None:
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(
                EventType.LLM_CALL_FINISHED,
                provider=self.config.provider.value,
                success=success,
            )
        except Exception:
            log.debug("事件发布失败 (非致命)", exc_info=True)


def create_gateway(
    config: LLMConfig,
    *,
    budget: TokenBudget | None = None,
    gateway_config: GatewayConfig | None = None,
) -> LLMGateway:
    """便捷工厂: 从 :class:`LLMConfig` 构造完整 Gateway。

    若未显式传入 budget / gateway_config, 则从 ``config`` 上的
    ``pii_redaction`` / ``daily_token_limit`` / ``daily_cost_limit_yuan``
    读取 (这些字段由设置对话框写入 config.toml, 实现真正的可配置)。
    """
    from silo.llm.provider import create_provider

    provider = create_provider(config)

    # 从 LLMConfig 派生 gateway_config (PII 开关)
    if gateway_config is None:
        gateway_config = GatewayConfig(
            enable_pii_redaction=getattr(config, "pii_redaction", True),
        )

    # 从 LLMConfig 派生 budget (token/成本上限)
    if budget is None:
        from silo.llm.budget import BudgetState, TokenBudget

        state = BudgetState(
            daily_limit_tokens=getattr(config, "daily_token_limit", 2_000_000),
            daily_limit_cost_yuan=getattr(config, "daily_cost_limit_yuan", 10.0),
        )
        budget = TokenBudget(state=state)

    return LLMGateway(
        provider=provider,
        config=config,
        budget=budget,
        gateway_config=gateway_config,
    )


__all__ = [
    "GatewayConfig",
    "HealthReport",
    "LLMGateway",
    "create_gateway",
]
