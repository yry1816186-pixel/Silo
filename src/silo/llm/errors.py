"""LLM 错误分类 (R2 新增)。

v1 的 :class:`LLMError` 是个"黑洞异常": 把 RateLimitError / Timeout /
AuthenticationError / ContextWindowExceedError 全部塞进同一个类型,
分析器无法据此降速/重试/缩短上下文。

v2 提供细化错误类型, 让 :class:`LLMGateway` 能分类处理:

    - :class:`RateLimitError`        → 指数退避重试
    - :class:`TimeoutError`          → 重试一次 (网络抖动)
    - :class:`AuthenticationError`   → 不重试, 通知用户重配 api_key
    - :class:`ContextWindowError`    → 不重试, 缩短上下文后重试
    - :class:`BadRequestError`       → 不重试 (请求格式错)
    - :class:`ProviderUnavailableError` → 重试 (5xx/连接错误)
    - :class:`LLMError`              → 兜底

所有错误都带 ``provider`` 与 ``retryable`` 属性, 便于 Gateway 统一处理。
"""

from __future__ import annotations


class LLMError(RuntimeError):
    """LLM 调用错误 (基类)。"""

    #: 是否值得重试 (默认 False, 子类覆盖)
    retryable: bool = False

    def __init__(self, message: str, *, provider: str = "", cause: Exception | None = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.cause = cause


class LLMNotConfiguredError(LLMError):
    """LLM 未配置 (provider=none)。"""


class CloudNotConfirmedError(LLMError):
    """云端 provider 未确认 (数据出本机警告未通过)。"""


class RateLimitError(LLMError):
    """429 限流 (服务端繁忙)。值得退避重试。"""

    retryable = True

    def __init__(
        self,
        message: str,
        *,
        provider: str = "",
        cause: Exception | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message, provider=provider, cause=cause)
        # 服务端建议的重试等待秒数 (来自 Retry-After 头)
        self.retry_after = retry_after


class LLMTimeoutError(LLMError):
    """请求超时。值得重试一次。"""

    retryable = True


class AuthenticationError(LLMError):
    """401/403 鉴权失败 (api_key 错误或过期)。不值得重试, 需重配。"""

    retryable = False


class ContextWindowError(LLMError):
    """上下文超长。不值得原样重试, 需缩短上下文后重试。"""

    retryable = False


class BadRequestError(LLMError):
    """请求格式错误 (400)。不值得重试。"""

    retryable = False


class ProviderUnavailableError(LLMError):
    """provider 不可用 (5xx / 连接错误 / Ollama 未运行)。值得重试。"""

    retryable = True


class EmptyResponseError(LLMError):
    """LLM 返回空响应 (choices 为空 / 内容被过滤)。不值得重试。"""

    retryable = False


def classify_exception(
    exc: Exception,
    *,
    provider: str = "",
) -> LLMError:
    """把任意异常 (含 LiteLLM 的各种异常) 归类为 :class:`LLMError` 子类。

    LiteLLM 会重新抛出 provider SDK 的异常, 类型名通常是
    ``litellm.exceptions.RateLimitError`` / ``litellm.Timeout`` 等。
    我们用 ``type(exc).__name__`` + 字符串特征做归因, 避免硬依赖 LiteLLM 内部类型。
    """
    name = type(exc).__name__
    msg = str(exc).lower()

    # 限流
    if "ratelimit" in name.lower() or "429" in msg or "rate limit" in msg:
        retry_after = _extract_retry_after(exc)
        return RateLimitError(str(exc), provider=provider, cause=exc, retry_after=retry_after)
    # 超时
    if "timeout" in name.lower() or "timed out" in msg or "deadline" in msg:
        return LLMTimeoutError(str(exc), provider=provider, cause=exc)
    # 鉴权
    if "authentication" in name.lower() or "auth" in name.lower() or "401" in msg or "403" in msg:
        return AuthenticationError(str(exc), provider=provider, cause=exc)
    # 上下文超长
    if (
        "context" in name.lower()
        or "contextlength" in name.lower()
        or "maximum context" in msg
        or "context window" in msg
        or "too long" in msg
    ):
        return ContextWindowError(str(exc), provider=provider, cause=exc)
    # 请求格式
    if "badrequest" in name.lower() or "400" in msg or "invalid" in msg[:50]:
        return BadRequestError(str(exc), provider=provider, cause=exc)
    # 服务不可用 (5xx / 连接)
    if (
        "serviceunavailable" in name.lower()
        or "connection" in name.lower()
        or "connection" in msg
        or "refused" in msg
        or "reset by peer" in msg
        or "503" in msg
        or "502" in msg
        or "500" in msg
        or "unavailable" in msg
        or "temporarily" in msg
    ):
        return ProviderUnavailableError(str(exc), provider=provider, cause=exc)
    # 兜底
    return LLMError(str(exc), provider=provider, cause=exc)


def _extract_retry_after(exc: Exception) -> float | None:
    """从异常对象里提取 Retry-After 秒数 (best-effort)。"""
    for attr in ("retry_after", "retry_after_seconds"):
        val = getattr(exc, attr, None)
        if isinstance(val, int | float) and val > 0:
            return float(val)
    # LiteLLM 有些异常把 retry_after 放在 response headers 里
    resp = getattr(exc, "response", None) or getattr(exc, "llm_response", None)
    if resp is not None:
        headers = getattr(resp, "headers", None)
        if headers:
            try:
                ra = headers.get("retry-after") or headers.get("Retry-After")
                if ra:
                    return float(ra)
            except (AttributeError, ValueError, TypeError):
                pass
    return None


__all__ = [
    "AuthenticationError",
    "BadRequestError",
    "CloudNotConfirmedError",
    "ContextWindowError",
    "EmptyResponseError",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMTimeoutError",
    "ProviderUnavailableError",
    "RateLimitError",
    "classify_exception",
]
