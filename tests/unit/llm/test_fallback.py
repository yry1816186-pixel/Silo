"""``silo.llm.fallback`` tests (Track B)。

覆盖降级链路的所有触发点和边界:
- primary.is_available() False → 降级
- primary.chat() 抛异常 → 降级
- primary 返回空 → 降级 (fallback_on_empty=True)
- 无 fallback → 透传异常
- 云端 fallback 未 cloud_confirmed → 拒绝降级 (隐私守门)
- 已降级后不回切 (避免抖动)
- 降级事件记录
"""

from __future__ import annotations

import pytest

from silo.llm.fallback import FallbackProvider, wrap_with_fallback
from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase


class _OkProvider(LLMProviderBase):
    """永远成功的 provider。"""

    def __init__(self, name: str = "ok") -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        return ChatResponse(content=f"[{self._name}] 回答", model=self._name)


class _UnavailableProvider(LLMProviderBase):
    """is_available 永远 False。"""

    @property
    def name(self) -> str:
        return "unavail"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return False

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("不可用 provider 不该被调 chat")


class _CrashingProvider(LLMProviderBase):
    """is_available=True 但 chat 抛异常 (模拟 Ollama 进程中途崩)。"""

    @property
    def name(self) -> str:
        return "crash"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        raise RuntimeError("Ollama 进程崩溃")


class _EmptyProvider(LLMProviderBase):
    """返回空内容 (模型答非所问)。"""

    @property
    def name(self) -> str:
        return "empty"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        return ChatResponse(content="", model="empty")


class _CloudProvider(LLMProviderBase):
    """带 config 的云端 provider (用于测 cloud_confirmed 守门)。"""

    def __init__(self, *, cloud_confirmed: bool, available: bool = True) -> None:
        # 模拟 LiteLLMProvider 的 config 属性
        self.config = type(
            "Cfg",
            (),
            {
                "is_cloud": True,
                "cloud_confirmed": cloud_confirmed,
            },
        )()
        self._available = available

    @property
    def name(self) -> str:
        return "cloud"

    @property
    def is_local(self) -> bool:
        return False

    def is_available(self) -> bool:
        return self._available

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        return ChatResponse(content="[cloud] 回答", model="cloud")


# ---------------------------------------------------------------------------
# 正常路径: primary 没问题就不降级
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_uses_primary_when_available() -> None:
    """primary 可用 + chat 成功 → 用 primary, 不降级。"""
    fp = FallbackProvider(_OkProvider("local"), _OkProvider("cloud"))
    resp = fp.chat([ChatMessage(role="user", content="hi")])

    assert "[local]" in resp.content
    assert not fp.degraded
    assert fp.name == "local"


@pytest.mark.unit
def test_is_available_reflects_primary() -> None:
    fp = FallbackProvider(_OkProvider(), _OkProvider())
    assert fp.is_available()


# ---------------------------------------------------------------------------
# 降级触发: is_available False
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_degrades_when_primary_unavailable() -> None:
    """primary.is_available()=False → 降级到 fallback。"""
    fp = FallbackProvider(_UnavailableProvider(), _OkProvider("cloud"))

    assert fp.is_available()  # 因为 fallback 可用
    assert fp.degraded
    resp = fp.chat([ChatMessage(role="user", content="hi")])
    assert "[cloud]" in resp.content

    # 事件记录
    assert len(fp.events) == 1
    ev = fp.events[0]
    assert ev.reason == "unavailable"
    assert ev.to_provider == "cloud"


# ---------------------------------------------------------------------------
# 降级触发: chat 抛异常
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_degrades_on_chat_exception() -> None:
    """primary.chat 抛异常 → 降级到 fallback。"""
    fp = FallbackProvider(_CrashingProvider(), _OkProvider("cloud"))

    resp = fp.chat([ChatMessage(role="user", content="hi")])

    assert fp.degraded
    assert "[cloud]" in resp.content
    assert fp.events[0].reason == "exception"
    assert "Ollama 进程崩溃" in fp.events[0].detail


@pytest.mark.unit
def test_exception_propagates_when_no_fallback() -> None:
    """primary 失败 + 无 fallback → 透传原始异常 (不吞错)。"""
    fp = FallbackProvider(_CrashingProvider(), None)

    with pytest.raises(RuntimeError, match="Ollama 进程崩溃"):
        fp.chat([ChatMessage(role="user", content="hi")])

    assert not fp.degraded  # 没 fallback 不算降级


# ---------------------------------------------------------------------------
# 降级触发: 空内容
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_degrades_on_empty_when_enabled() -> None:
    """fallback_on_empty=True + primary 返回空 → 降级。"""
    fp = FallbackProvider(_EmptyProvider(), _OkProvider("cloud"), fallback_on_empty=True)

    resp = fp.chat([ChatMessage(role="user", content="hi")])

    assert fp.degraded
    assert "[cloud]" in resp.content
    assert fp.events[0].reason == "empty"


@pytest.mark.unit
def test_no_degrade_on_empty_when_disabled() -> None:
    """fallback_on_empty=False (默认) + 空内容 → 不降级, 原样返回空。"""
    fp = FallbackProvider(_EmptyProvider(), _OkProvider("cloud"))

    resp = fp.chat([ChatMessage(role="user", content="hi")])

    assert not fp.degraded
    assert resp.content == ""


@pytest.mark.unit
def test_no_degrade_on_empty_with_tool_calls() -> None:
    """primary 返回空内容但有 tool_calls → 不算空 (agent 还在工作)。"""

    class _ToolOnlyProvider(LLMProviderBase):
        @property
        def name(self) -> str:
            return "toolonly"

        @property
        def is_local(self) -> bool:
            return True

        def is_available(self) -> bool:
            return True

        def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
            return ChatResponse(content="", model="x", tool_calls=[{"id": "1"}])

    fp = FallbackProvider(_ToolOnlyProvider(), _OkProvider("cloud"), fallback_on_empty=True)
    resp = fp.chat([ChatMessage(role="user", content="hi")])
    assert not fp.degraded
    assert resp.tool_calls


# ---------------------------------------------------------------------------
# 隐私守门: 云端 fallback 未确认 → 拒绝降级
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_refuses_degrade_to_unconfirmed_cloud() -> None:
    """fallback 是云端但 cloud_confirmed=False → 拒绝降级, 透传异常。

    宁可失败也不偷偷把数据发云端。
    """
    fp = FallbackProvider(
        _CrashingProvider(),
        _CloudProvider(cloud_confirmed=False),
    )

    with pytest.raises(RuntimeError, match="Ollama 进程崩溃"):
        fp.chat([ChatMessage(role="user", content="hi")])

    assert not fp.degraded, "未确认的云端 fallback 不应被降级使用"


@pytest.mark.unit
def test_allows_degrade_to_confirmed_cloud() -> None:
    """fallback 是云端且 cloud_confirmed=True → 允许降级。"""
    fp = FallbackProvider(
        _CrashingProvider(),
        _CloudProvider(cloud_confirmed=True),
    )

    resp = fp.chat([ChatMessage(role="user", content="hi")])

    assert fp.degraded
    assert "[cloud]" in resp.content


# ---------------------------------------------------------------------------
# 已降级后不回切 (避免抖动)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_degraded_state_is_sticky() -> None:
    """一次降级后, 后续调用都走 fallback (即使 primary 后来恢复)。"""

    # primary 第一次可用, 之后变可用 → 但已经降级了就不回切
    class _RecoveringProvider(LLMProviderBase):
        def __init__(self) -> None:
            self.call_count = 0

        @property
        def name(self) -> str:
            return "recovering"

        @property
        def is_local(self) -> str:
            return True

        def is_available(self) -> bool:
            return self.call_count > 0  # 第一次不可用, 之后可用

        def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
            self.call_count += 1
            return ChatResponse(content="[recovered]", model="r")

    primary = _RecoveringProvider()
    fp = FallbackProvider(primary, _OkProvider("cloud"))

    # 第一次: primary 不可用 → 降级
    assert fp.is_available()  # fallback 可用
    assert fp.degraded

    # 后续 chat: 即使 primary 现在"可用"了, 也走 fallback
    resp = fp.chat([ChatMessage(role="user", content="hi")])
    assert "[cloud]" in resp.content
    assert fp.degraded  # 仍然降级


# ---------------------------------------------------------------------------
# 工厂函数
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wrap_returns_primary_when_no_fallback() -> None:
    """wrap_with_fallback(None) → 原样返回 primary (避免无谓包装)。"""
    primary = _OkProvider()
    result = wrap_with_fallback(primary, None)
    assert result is primary


@pytest.mark.unit
def test_wrap_returns_fallback_provider_when_fallback_given() -> None:
    primary = _OkProvider()
    fallback = _OkProvider()
    result = wrap_with_fallback(primary, fallback)
    assert isinstance(result, FallbackProvider)


# ---------------------------------------------------------------------------
# name / is_local 在降级后正确反映 active provider
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_name_reflects_degraded_state() -> None:
    fp = FallbackProvider(_OkProvider("local"), _OkProvider("cloud"))
    assert fp.name == "local"

    # 强制降级
    fp._do_degrade("test", "")  # type: ignore[attr-defined]
    name = fp.name
    assert "local" in name
    assert "cloud" in name


@pytest.mark.unit
def test_is_local_reflects_active() -> None:
    """降级到云端后 is_local=False。"""
    fp = FallbackProvider(_OkProvider("local"), _CloudProvider(cloud_confirmed=True))
    assert fp.is_local  # primary 是本地

    fp._do_degrade("test", "")  # type: ignore[attr-defined]
    assert not fp.is_local  # 现在 active 是云端
