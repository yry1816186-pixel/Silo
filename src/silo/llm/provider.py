"""LLM Provider 抽象 + LiteLLM 适配。

通过 LiteLLM 统一 140+ provider, 切换 provider 零代码改动。

支持:
- 本地: Ollama / LM Studio (OpenAI 兼容端点)
- 云端: DeepSeek / Qwen / GLM / Moonshot / OpenAI

核心设计:
- :class:`LLMProvider` 抽象接口 (chat 方法)
- :func:`create_provider` 工厂, 按 :class:`LLMConfig` 创建
- 隐私守门: 云端 provider 启用前强制确认

不直接 import LiteLLM (延迟导入, 失败时降级为规则模式)。
"""

from __future__ import annotations

import abc
import logging
from dataclasses import dataclass
from typing import Any

from silo.core.config import LLMConfig, LLMProvider

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 响应模型
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """单条聊天消息 (OpenAI 格式)。"""

    role: str  # "system" / "user" / "assistant"
    content: str


@dataclass(frozen=True, slots=True)
class ChatResponse:
    """LLM 响应。"""

    content: str
    model: str = ""
    usage: dict[str, int] | None = None  # prompt_tokens / completion_tokens


class LLMError(RuntimeError):
    """LLM 调用错误。"""


class LLMNotConfiguredError(LLMError):
    """LLM 未配置 (provider=none)。"""


class CloudNotConfirmedError(LLMError):
    """云端 provider 未确认 (数据出本机警告未通过)。"""


# ---------------------------------------------------------------------------
# 抽象接口
# ---------------------------------------------------------------------------


def _ping_local_host(provider: LLMProvider, host: str) -> bool:
    """轻量 ping 本地 LLM 服务 (Ollama / LM Studio), 2s 超时不阻塞。

    F5: 让 :meth:`is_available` 真正反映可达性, 而非仅 import 成功。
    """
    if not host:
        return False
    import urllib.request

    base = host.rstrip("/")
    # Ollama: GET /api/tags; LM Studio / OpenAI 兼容: GET /v1/models
    path = "/api/tags" if provider == LLMProvider.OLLAMA else "/v1/models"
    url = f"{base}{path}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "silo-healthcheck"})
        with urllib.request.urlopen(req, timeout=2) as resp:  # noqa: S310
            return resp.status == 200
    except Exception:  # noqa: BLE001
        log.debug("本地 provider ping 失败: %s", url, exc_info=True)
        return False


class LLMProviderBase(abc.ABC):
    """LLM Provider 抽象基类。"""

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Provider 显示名。"""

    @property
    @abc.abstractmethod
    def is_local(self) -> bool:
        """是否本地推理 (隐私安全)。"""

    @abc.abstractmethod
    def is_available(self) -> bool:
        """检测 provider 是否可用 (不抛异常)。"""

    @abc.abstractmethod
    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
    ) -> ChatResponse:
        """发送聊天请求。

        Args:
            messages: 消息列表。
            temperature: 采样温度。
            max_tokens: 最大生成 token 数。
            timeout: 超时秒数。

        Returns:
            :class:`ChatResponse`。

        Raises:
            LLMError: 调用失败。
        """


# ---------------------------------------------------------------------------
# LiteLLM 适配实现
# ---------------------------------------------------------------------------


class LiteLLMProvider(LLMProviderBase):
    """基于 LiteLLM 的通用 provider 实现。

    支持所有 LiteLLM 兼容的 provider (Ollama/DeepSeek/Qwen/GLM/Moonshot/OpenAI)。
    """

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client: Any = None  # 延迟初始化

    @property
    def name(self) -> str:
        return self.config.provider.value

    @property
    def is_local(self) -> bool:
        return self.config.is_local

    def _litellm_model_string(self) -> str:
        """构造 LiteLLM 的 model 字符串。

        LiteLLM 格式: ``<provider>/<model>`` (如 ``ollama/qwen2.5``, ``deepseek/deepseek-chat``)
        """
        provider = self.config.provider
        model = self.config.model
        mapping = {
            LLMProvider.OLLAMA: f"ollama/{model}",
            LLMProvider.LMSTUDIO: f"openai/{model}",  # LM Studio 是 OpenAI 兼容
            LLMProvider.DEEPSEEK: f"deepseek/{model}",
            LLMProvider.QWEN: f"dashscope/{model}",  # 通义千问 via DashScope
            LLMProvider.GLM: f"zhipu/{model}",  # 智谱 GLM
            LLMProvider.MOONSHOT: f"moonshot/{model}",
            LLMProvider.OPENAI: f"openai/{model}",
        }
        return mapping.get(provider, model)

    def _build_kwargs(self) -> dict[str, Any]:
        """构造 LiteLLM 调用参数。"""
        kwargs: dict[str, Any] = {
            "model": self._litellm_model_string(),
        }
        # 本地 provider: 指定 api_base
        if self.config.provider == LLMProvider.OLLAMA:
            kwargs["api_base"] = self.config.host
        elif self.config.provider == LLMProvider.LMSTUDIO:
            kwargs["api_base"] = self.config.host or "http://localhost:1234/v1"
        elif self.config.provider == LLMProvider.OPENAI and self.config.api_base:
            kwargs["api_base"] = self.config.api_base

        # 云端: 需要 api_key
        if self.config.is_cloud and self.config.api_key:
            kwargs["api_key"] = self.config.api_key

        return kwargs

    def is_available(self) -> bool:
        """检测 provider 是否可用。

        F5 修复: v2 只检查 ``import litellm`` 成功就返回 True, 即使本地 Ollama
        服务没开也报"可用" —— 是最 user-hostile 的行为之一。v3 对本地 provider
        真正 ping 一次 host (超时 2s, 不阻塞)。
        """
        if self.config.provider == LLMProvider.NONE:
            return False
        if self.config.is_cloud and not self.config.api_key:
            return False
        try:
            import litellm  # noqa: F401
        except ImportError:
            log.warning("litellm 未安装, LLM 不可用")
            return False

        # 本地 provider: 真正 ping host
        if self.config.is_local and self.config.provider != LLMProvider.NONE:
            return _ping_local_host(self.config.provider, self.config.host)
        # 云端: 有 api_key 即认为配置就绪 (真正连通性在首次 chat 时验证)
        return True

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
    ) -> ChatResponse:
        """调用 LiteLLM 发送聊天请求 (R2: 用细化错误类型)。"""
        # 隐私守门: 云端必须已确认
        if self.config.is_cloud and not self.config.cloud_confirmed:
            msg = "云端 LLM provider 未确认 (需用户明确同意数据出本机)"
            raise CloudNotConfirmedError(msg)

        if not self.is_available():
            msg = f"LLM provider {self.config.provider.value} 不可用"
            raise LLMNotConfiguredError(msg)

        try:
            import litellm
        except ImportError as e:
            msg = "litellm 未安装"
            raise LLMError(msg) from e

        # 转换消息格式
        litellm_messages = [{"role": m.role, "content": m.content} for m in messages]
        kwargs = self._build_kwargs()

        try:
            response = litellm.completion(
                messages=litellm_messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                **kwargs,
            )
        except Exception as e:
            # R2: 用细化错误分类, 让 Gateway 能区分 429 / 401 / timeout / context overflow
            from silo.llm.errors import classify_exception

            raise classify_exception(e, provider=self.config.provider.value) from e

        # 解析响应 (LiteLLM 兼容 OpenAI 格式)
        try:
            if not response.choices:
                from silo.llm.errors import EmptyResponseError

                raise EmptyResponseError(f"LLM 返回空响应 (provider={self.config.provider.value})")
            choice = response.choices[0]
            content = choice.message.content or ""
            model = getattr(response, "model", self.config.model)
            usage = None
            if hasattr(response, "usage") and response.usage:
                usage = {
                    "prompt_tokens": getattr(response.usage, "prompt_tokens", 0),
                    "completion_tokens": getattr(response.usage, "completion_tokens", 0),
                }
            return ChatResponse(content=content, model=model, usage=usage)
        except (AttributeError, IndexError, TypeError) as e:
            # 修复: 原 ``LLMError(msg, provider=...)`` 会抛 TypeError (LLMError 不接受 kwarg)
            msg = f"LLM 响应解析失败 (provider={self.config.provider.value}): {e}"
            raise LLMError(msg) from e


# ---------------------------------------------------------------------------
# 空实现 (provider=none 时, 仅规则模式)
# ---------------------------------------------------------------------------


class NullProvider(LLMProviderBase):
    """空 provider (未配置 LLM, 仅规则模式)。"""

    @property
    def name(self) -> str:
        return "none (规则模式)"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return False

    def chat(self, messages: list[ChatMessage], **kwargs: Any) -> ChatResponse:
        msg = "LLM 未配置 (provider=none), 仅规则模式可用"
        raise LLMNotConfiguredError(msg)


# ---------------------------------------------------------------------------
# 工厂
# ---------------------------------------------------------------------------


def create_provider(config: LLMConfig) -> LLMProviderBase:
    """根据配置创建 LLM provider。

    Args:
        config: LLM 配置。

    Returns:
        :class:`LLMProviderBase` 实例。
    """
    if config.provider == LLMProvider.NONE:
        return NullProvider()
    return LiteLLMProvider(config)


def available_providers() -> list[LLMProvider]:
    """返回所有支持的 provider 枚举值 (供 UI 展示)。"""
    return [p for p in LLMProvider if p != LLMProvider.NONE]


def provider_display_name(provider: LLMProvider) -> str:
    """provider 的中文显示名 (供 UI)。"""
    names = {
        LLMProvider.NONE: "未配置 (规则模式)",
        LLMProvider.OLLAMA: "本地 Ollama",
        LLMProvider.LMSTUDIO: "本地 LM Studio",
        LLMProvider.DEEPSEEK: "云端 DeepSeek",
        LLMProvider.QWEN: "云端 通义千问",
        LLMProvider.GLM: "云端 智谱 GLM",
        LLMProvider.MOONSHOT: "云端 Kimi (Moonshot)",
        LLMProvider.OPENAI: "OpenAI 兼容",
    }
    return names.get(provider, provider.value)


def provider_privacy_warning(provider: LLMProvider) -> str:
    """provider 的隐私警告文本 (云端时非空)。"""
    local = {LLMProvider.NONE, LLMProvider.OLLAMA, LLMProvider.LMSTUDIO}
    if provider in local:
        return ""
    return (
        f"⚠️ 启用 {provider_display_name(provider)} 后, "
        "消息内容将离开本机发送到云端服务器。"
        "请确认你了解此风险后再启用。"
    )


__all__ = [
    "ChatMessage",
    "ChatResponse",
    "CloudNotConfirmedError",
    "LLMError",
    "LLMNotConfiguredError",
    "LLMProviderBase",
    "LiteLLMProvider",
    "NullProvider",
    "available_providers",
    "create_provider",
    "provider_display_name",
    "provider_privacy_warning",
]
