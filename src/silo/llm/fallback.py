"""Provider fallback / 路由 (Track B)。

本地小模型 (qwen2.5:7b) 在 tool-use / 复杂推理上经常翻车: 要么 Ollama 进程挂了,
要么模型卡循环, 要么回答质量太差。:class:`FallbackProvider` 解决这个问题:

    primary (本地, 快/隐私)  →  fallback (云端, 强/付费)

触发降级的条件 (任一):
    1. ``primary.is_available()`` 返回 False (Ollama 没开 / 进程崩)
    2. ``primary.chat()`` 抛异常 (网络 / 超时 / 模型错误)
    3. primary 返回空内容且配置了 ``fallback_on_empty=True`` (模型答非所问)

降级后的行为:
    - 后续调用直接走 fallback (一次降级, 本次会话不再回切 primary 避免抖动)
    - 记录降级原因供 UI 展示 ("已切换到云端 DeepSeek, 因为本地模型无响应")

隐私守门: 只有当 fallback provider 的 ``cloud_confirmed=True`` 时才允许降级到它,
否则宁可失败也不偷偷把数据发云端。

用法::

    from silo.llm.fallback import FallbackProvider

    provider = FallbackProvider(
        primary=create_provider(local_config),
        fallback=create_provider(cloud_config),  # 可选, None = 不降级
    )
    agent = AgentEngine(provider, ...)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase

log = logging.getLogger(__name__)


@dataclass(slots=True)
class FallbackEvent:
    """一次降级事件 (供 UI / 日志展示)。"""

    from_provider: str
    to_provider: str
    reason: str  # "unavailable" / "exception" / "empty"
    detail: str = ""


class FallbackProvider(LLMProviderBase):
    """主备 provider 路由: 本地优先, 失败降级到云端。

    设计取舍:
    - **一次降级, 不回切**: 本地一旦失败, 本次实例生命周期内一直用 fallback。
      避免本地服务半死状态下的抖动 (本地时好时坏 → 用户看到答案忽快忽慢)。
    - **异常透传**: 如果连 fallback 也没有 (None) 或也失败, 把原始异常抛出去,
      让上层的 local_answer / force_answer 兜底处理, 不在这里吞错。
    - **隐私优先**: fallback provider 若未 cloud_confirmed, 不降级 (宁可失败)。
    """

    def __init__(
        self,
        primary: LLMProviderBase,
        fallback: LLMProviderBase | None = None,
        *,
        fallback_on_empty: bool = False,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._fallback_on_empty = fallback_on_empty
        # 运行时状态
        self._degraded = False  # 是否已降级到 fallback
        self._events: list[FallbackEvent] = []

    # ---- 状态查询 (供 UI 展示降级提示) ----

    @property
    def degraded(self) -> bool:
        """是否已降级到 fallback provider。"""
        return self._degraded

    @property
    def events(self) -> list[FallbackEvent]:
        """历史降级事件 (只增不减, 供诊断)。"""
        return list(self._events)

    @property
    def active(self) -> LLMProviderBase:
        """当前实际在用的 provider (降级后 = fallback, 否则 = primary)。"""
        return self._fallback if self._degraded and self._fallback else self._primary

    # ---- LLMProviderBase 实现 ----

    @property
    def name(self) -> str:
        if self._degraded and self._fallback:
            return f"{self._primary.name}→{self._fallback.name}"
        return self.active.name

    @property
    def is_local(self) -> bool:
        return self.active.is_local

    def is_available(self) -> bool:
        """primary 可用就用 primary; 否则看 fallback。

        注意: 这个方法只反映"配置上是否就绪", 不保证后续 chat 一定成功。
        """
        if not self._degraded and self._primary.is_available():
            return True
        # 考虑降级
        if self._should_degrade("unavailable", ""):
            self._do_degrade("unavailable", "")
        return self.active.is_available()

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
        tools: list[dict[str, Any]] | None = None,
        tool_choice: Any = None,
    ) -> ChatResponse:
        """先试 primary, 失败降级到 fallback, 再失败抛异常。"""
        # 已降级: 直接走 fallback
        if self._degraded:
            if self._fallback is None:
                raise RuntimeError("已降级但无 fallback provider 配置")
            return self._fallback.chat(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                tools=tools,
                tool_choice=tool_choice,
            )

        # 未降级: 先试 primary
        try:
            if not self._primary.is_available():
                raise RuntimeError("primary provider 不可用")
            resp = self._primary.chat(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                tools=tools,
                tool_choice=tool_choice,
            )
            # 空内容降级检查 (合并成一个 if 避免 SIM102)
            if (
                self._fallback_on_empty
                and self._fallback
                and not (resp.content and resp.content.strip())
                and not resp.tool_calls
                and self._should_degrade("empty", "primary 返回空内容")
            ):
                self._do_degrade("empty", "primary 返回空内容")
                return self._fallback.chat(
                    messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=timeout,
                    tools=tools,
                    tool_choice=tool_choice,
                )
            return resp
        except Exception as e:
            # primary 失败 → 尝试降级
            if self._should_degrade("exception", str(e)):
                self._do_degrade("exception", str(e))
                if self._fallback is not None:
                    log.info("primary 失败, 降级到 fallback: %s", e)
                    return self._fallback.chat(
                        messages,
                        temperature=temperature,
                        max_tokens=max_tokens,
                        timeout=timeout,
                        tools=tools,
                        tool_choice=tool_choice,
                    )
            # 没 fallback 或不允许降级 → 透传原始异常
            raise

    # ---- 降级决策 ----

    def _should_degrade(self, reason: str, detail: str) -> bool:
        """判断是否允许降级到 fallback。

        规则:
        1. 必须有 fallback provider
        2. fallback 必须 is_available()
        3. 隐私守门: 若 fallback 是云端, 必须 cloud_confirmed
        """
        if self._fallback is None:
            return False
        if self._degraded:
            return False  # 已降级, 不重复
        try:
            if not self._fallback.is_available():
                log.debug("fallback 不可用, 不降级 (reason=%s)", reason)
                return False
        except Exception:
            log.debug("fallback is_available 检查异常", exc_info=True)
            return False
        # 隐私守门: 云端 fallback 必须已确认
        if self._is_cloud_unconfirmed(self._fallback):
            log.warning(
                "fallback 是云端但未 cloud_confirmed, 拒绝降级 (隐私优先, reason=%s)",
                reason,
            )
            return False
        return True

    def _do_degrade(self, reason: str, detail: str) -> None:
        """执行降级 (记录事件, 置位 _degraded)。"""
        self._degraded = True
        event = FallbackEvent(
            from_provider=self._primary.name,
            to_provider=self._fallback.name if self._fallback else "(none)",
            reason=reason,
            detail=detail[:200],
        )
        self._events.append(event)
        log.warning("provider 降级: %s", event)

    @staticmethod
    def _is_cloud_unconfirmed(provider: LLMProviderBase) -> bool:
        """检查 provider 是否"云端且未确认"。

        通过 config.cloud_confirmed 判断; 没 config 属性的 provider (如 NullProvider)
        视为本地, 不拦截。
        """
        cfg = getattr(provider, "config", None)
        if cfg is None:
            return False
        is_cloud = bool(getattr(cfg, "is_cloud", False))
        confirmed = bool(getattr(cfg, "cloud_confirmed", False))
        return is_cloud and not confirmed


def wrap_with_fallback(
    primary: LLMProviderBase,
    fallback: LLMProviderBase | None = None,
    *,
    fallback_on_empty: bool = False,
) -> LLMProviderBase:
    """便捷工厂: 有 fallback 才包装, 没有就原样返回 primary。

    避免"配置了 fallback=None 也套一层 FallbackProvider"的无谓开销。
    """
    if fallback is None:
        return primary
    return FallbackProvider(
        primary,
        fallback,
        fallback_on_empty=fallback_on_empty,
    )


__all__ = ["FallbackEvent", "FallbackProvider", "wrap_with_fallback"]
