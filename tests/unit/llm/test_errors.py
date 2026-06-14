"""``silo.llm.errors`` 单元测试 (R2 新增)。"""

from __future__ import annotations

import pytest

from silo.llm.errors import (
    AuthenticationError,
    BadRequestError,
    ContextWindowError,
    LLMError,
    LLMTimeoutError,
    ProviderUnavailableError,
    RateLimitError,
    classify_exception,
)


@pytest.mark.unit
def test_classify_rate_limit() -> None:
    """429 异常归类为 RateLimitError (retryable=True)。"""

    class FakeRateLimitError(Exception):
        pass

    err = classify_exception(FakeRateLimitError("rate limit exceeded, 429"), provider="deepseek")
    assert isinstance(err, RateLimitError)
    assert err.retryable is True
    assert err.provider == "deepseek"


@pytest.mark.unit
def test_classify_timeout() -> None:
    """Timeout 异常归类为 LLMTimeoutError。"""

    class FakeTimeoutError(Exception):
        pass

    err = classify_exception(FakeTimeoutError("Request timed out after 60s"), provider="ollama")
    assert isinstance(err, LLMTimeoutError)
    assert err.retryable is True


@pytest.mark.unit
def test_classify_auth_error() -> None:
    """401/AuthenticationError 不重试。"""

    class FakeAuthError(Exception):
        pass

    err = classify_exception(FakeAuthError("401 invalid api key"), provider="deepseek")
    assert isinstance(err, AuthenticationError)
    assert err.retryable is False


@pytest.mark.unit
def test_classify_context_window() -> None:
    """上下文超长归类为 ContextWindowError。"""
    err = classify_exception(
        Exception("This model's maximum context length is 4096 tokens"),
        provider="qwen",
    )
    assert isinstance(err, ContextWindowError)
    assert err.retryable is False


@pytest.mark.unit
def test_classify_provider_unavailable() -> None:
    """5xx / connection error 归类为 ProviderUnavailableError。"""

    class FakeConnError(Exception):
        pass

    err = classify_exception(FakeConnError("Connection refused"), provider="ollama")
    assert isinstance(err, ProviderUnavailableError)
    assert err.retryable is True


@pytest.mark.unit
def test_classify_bad_request() -> None:
    """400 错误归类为 BadRequestError (不重试)。"""
    err = classify_exception(
        Exception("400 invalid model: gpt-99"),
        provider="openai",
    )
    assert isinstance(err, BadRequestError)
    assert err.retryable is False


@pytest.mark.unit
def test_classify_fallback_to_llm_error() -> None:
    """无法归类的异常兜底为 LLMError。"""
    err = classify_exception(ValueError("some weird error"), provider="x")
    assert isinstance(err, LLMError)
    # 不是任何具体子类
    assert type(err) is LLMError


@pytest.mark.unit
def test_rate_limit_retry_after_extraction() -> None:
    """RateLimitError 能从异常对象里提取 retry_after。"""

    class FakeRateLimitError(Exception):
        def __init__(self, msg: str, retry_after: float) -> None:
            super().__init__(msg)
            self.retry_after = retry_after

    err = classify_exception(FakeRateLimitError("429", retry_after=15.0), provider="deepseek")
    assert isinstance(err, RateLimitError)
    assert err.retry_after == 15.0


@pytest.mark.unit
def test_error_preserves_cause() -> None:
    """错误对象保留原始异常作为 cause。"""
    original = ValueError("boom")
    err = classify_exception(original, provider="ollama")
    assert err.cause is original
