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
import importlib.util
import json
import logging
import os
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from silo.core.config import LLMConfig, LLMProvider
from silo.llm.errors import (
    CloudNotConfirmedError,
    EmptyResponseError,
    LLMError,
    LLMNotConfiguredError,
    classify_exception,
)

# LiteLLM 默认会在首次调用时从 GitHub 拉取远程 model cost map,
# 国内网络下 SSL 握手超时会卡 10-30s。本地 provider 用不到计费表,
# 在 import litellm 之前设环境变量跳过远程拉取, 用本地兜底。
os.environ.setdefault("LITELLM_MODEL_COST_MAP_URL", "")


def _silence_litellm_cost_map_warning() -> None:
    """压掉 LiteLLM "Failed to fetch remote model cost map" 的 WARNING 日志。

    该警告无害 (已 fall back 到本地 cost map), 但每次启动都刷一条会干扰排障。
    必须在模块导入时尽早调用 (LiteLLM 在 import 即配置 logger)。
    """
    import logging as _logging

    _logging.getLogger("LiteLLM").setLevel(_logging.ERROR)
    _logging.getLogger("LiteLLM Proxy").setLevel(_logging.ERROR)
    _logging.getLogger("LiteLLM Router").setLevel(_logging.ERROR)


# 模块导入时立即静音 (LiteLLM 的 logger 在被 import 前就存在,
# 提前压级别可确保后续 import litellm 时不再刷 cost map WARNING)
_silence_litellm_cost_map_warning()

log = logging.getLogger(__name__)

JSONDict = dict[str, Any]
ToolChoice = str | JSONDict | None


def _litellm_installed() -> bool:
    """轻量检测 LiteLLM 是否安装, 避免导入时触发第三方 provider 副作用。"""
    return importlib.util.find_spec("litellm") is not None


def _litellm_completion(**kwargs: Any) -> Any:
    """延迟调用 LiteLLM completion。测试可 patch 该函数而不导入 litellm。"""
    import litellm

    return litellm.completion(**kwargs)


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
    tool_calls: list[JSONDict] | None = None  # tool-use: [{"id","name","arguments"}]


# ---------------------------------------------------------------------------
# 抽象接口
# ---------------------------------------------------------------------------


def _ping_local_host(provider: LLMProvider, host: str) -> bool:
    """轻量 ping 本地 LLM 服务 (Ollama / LM Studio), 2s 超时不阻塞。

    F5: 让 :meth:`is_available` 真正反映可达性, 而非仅 import 成功。
    """
    if not host:
        return False
    base = host.rstrip("/")
    # Ollama: GET /api/tags; LM Studio / OpenAI 兼容: GET /v1/models
    path = "/api/tags" if provider == LLMProvider.OLLAMA else "/v1/models"
    url = f"{base}{path}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "silo-healthcheck"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            return bool(resp.status == 200)
    except Exception:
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
        tools: list[JSONDict] | None = None,
        tool_choice: ToolChoice = None,
    ) -> ChatResponse:
        """发送聊天请求。

        Args:
            messages: 消息列表。
            temperature: 采样温度。
            max_tokens: 最大生成 token 数。
            timeout: 超时秒数。
            tools: OpenAI tools API 格式的工具定义 (function calling)。
            tool_choice: "auto" / "none" / {"type":"function","function":{"name":...}}。

        Returns:
            :class:`ChatResponse` (tool_calls 非空表示 LLM 请求调用工具)。

        Raises:
            LLMError: 调用失败。
        """

    def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
    ) -> Iterator[str]:
        """流式 chat (逐 chunk yield 文本增量)。

        与 :meth:`chat` 不同, 不返回结构化 :class:`ChatResponse` (流式下 usage
        在末尾 chunk, tool_calls 需聚合), 仅 yield 文本增量 —— 适合聊天 UI 逐字
        渲染。Analyzer (后台批处理, 需完整 JSON 解析) 用 :meth:`chat`, 不用此方法。

        默认实现退化为非流式: 调 :meth:`chat` 整段返回后一次性 ``yield``。
        需要真流式 (逐 token, 减少首字延迟) 的子类 (如 :class:`LiteLLMProvider`)
        override 此方法; :class:`NullProvider` override 抛 ``LLMNotConfiguredError``。

        Yields:
            文本增量 (拼接即完整响应)。

        Raises:
            LLMError: 调用失败。
        """
        resp = self.chat(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        if resp.content:
            yield resp.content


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
        # 本地 provider: 真正 ping host
        if self.config.is_local:
            return _ping_local_host(self.config.provider, self.config.host)
        if not _litellm_installed():
            log.warning("litellm 未安装, 云端 LLM 不可用")
            return False
        # 云端: 有 api_key 即认为配置就绪 (真正连通性在首次 chat 时验证)
        return True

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
        """发送聊天请求 (本地直连, 云端走 LiteLLM)。"""
        # 隐私守门: 云端必须已确认
        if self.config.is_cloud and not self.config.cloud_confirmed:
            msg = "云端 LLM provider 未确认 (需用户明确同意数据出本机)"
            raise CloudNotConfirmedError(msg)

        if not self.is_available():
            msg = f"LLM provider {self.config.provider.value} 不可用"
            raise LLMNotConfiguredError(msg)

        if self.config.provider == LLMProvider.OLLAMA:
            return self._chat_ollama(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                tools=tools,
            )

        if self.config.provider == LLMProvider.LMSTUDIO:
            return self._chat_openai_compatible(
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                tools=tools,
                tool_choice=tool_choice,
            )

        return self._chat_litellm(
            messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            tools=tools,
            tool_choice=tool_choice,
        )

    def chat_stream(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
    ) -> Iterator[str]:
        """流式 chat: 逐 chunk yield 文本增量 (真流式, 非整段)。

        供聊天 UI 逐字渲染; Analyzer (需完整 JSON) 用 :meth:`chat`。
        """
        if self.config.is_cloud and not self.config.cloud_confirmed:
            msg = "云端 LLM provider 未确认 (需用户明确同意数据出本机)"
            raise CloudNotConfirmedError(msg)
        if not self.is_available():
            msg = f"LLM provider {self.config.provider.value} 不可用"
            raise LLMNotConfiguredError(msg)

        if self.config.provider == LLMProvider.OLLAMA:
            yield from self._stream_ollama(
                messages, temperature=temperature, max_tokens=max_tokens, timeout=timeout
            )
            return
        if self.config.provider == LLMProvider.LMSTUDIO:
            yield from self._stream_openai_compatible(
                messages, temperature=temperature, max_tokens=max_tokens, timeout=timeout
            )
            return
        yield from self._stream_litellm(
            messages, temperature=temperature, max_tokens=max_tokens, timeout=timeout
        )

    def _stream_litellm(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
    ) -> Iterator[str]:
        """云端 provider 通过 LiteLLM 流式请求 (stream=True)。"""
        litellm_messages = [{"role": m.role, "content": m.content} for m in messages]
        kwargs = self._build_kwargs()
        stream_kwargs: JSONDict = dict(
            messages=litellm_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            stream=True,
            **kwargs,
        )
        try:
            stream = _litellm_completion(**stream_kwargs)
        except ImportError as e:
            msg = "litellm 未安装"
            raise LLMError(msg) from e
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e
        try:
            for chunk in stream:
                choices = getattr(chunk, "choices", None)
                if not choices:
                    continue
                delta = getattr(choices[0].delta, "content", None)
                if delta:
                    yield delta
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e

    def _stream_ollama(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
    ) -> Iterator[str]:
        """Ollama 原生流式 (NDJSON: 每行一个 ``{message:{content:...}}`` 增量)。"""
        payload: JSONDict = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": True,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{self.config.host.rstrip('/')}/api/chat",
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "silo-llm"},
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e
        try:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                message = chunk.get("message") if isinstance(chunk, dict) else None
                delta = message.get("content") if isinstance(message, dict) else None
                if isinstance(delta, str) and delta:
                    yield delta
                if isinstance(chunk, dict) and chunk.get("done"):
                    break
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e
        finally:
            resp.close()

    def _stream_openai_compatible(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
    ) -> Iterator[str]:
        """LM Studio / OpenAI 兼容流式 (SSE: ``data: {choices:[{delta:{content:...}}]}``)。"""
        base = (self.config.host or "http://localhost:1234/v1").rstrip("/")
        payload: JSONDict = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            f"{base}/chat/completions",
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "silo-llm"},
            method="POST",
        )
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e
        try:
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                data = line[len("data:") :].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                choices = chunk.get("choices") if isinstance(chunk, dict) else None
                if choices:
                    delta = (choices[0].get("delta") or {}).get("content")
                    if isinstance(delta, str) and delta:
                        yield delta
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e
        finally:
            resp.close()

    def _chat_litellm(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
        tools: list[JSONDict] | None,
        tool_choice: ToolChoice,
    ) -> ChatResponse:
        """云端 provider 通过 LiteLLM 发送请求。"""
        # 转换消息格式
        litellm_messages = [{"role": m.role, "content": m.content} for m in messages]
        kwargs = self._build_kwargs()

        completion_kwargs = dict(
            messages=litellm_messages,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            **kwargs,
        )
        if tools:
            completion_kwargs["tools"] = tools
        if tool_choice:
            completion_kwargs["tool_choice"] = tool_choice

        try:
            response = _litellm_completion(**completion_kwargs)
        except ImportError as e:
            msg = "litellm 未安装"
            raise LLMError(msg) from e
        except Exception as e:
            # R2: 用细化错误分类, 让 Gateway 能区分 429 / 401 / timeout / context overflow
            raise classify_exception(e, provider=self.config.provider.value) from e

        # 解析响应 (LiteLLM 兼容 OpenAI 格式)
        try:
            if not response.choices:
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
            # 解析 tool_calls (function calling)
            tool_calls_parsed: list[JSONDict] | None = None
            raw_tool_calls = getattr(choice.message, "tool_calls", None)
            if raw_tool_calls:
                tool_calls_parsed = []
                for tc in raw_tool_calls:
                    func = getattr(tc, "function", None) or {}
                    import json as _json

                    args_str = (
                        getattr(func, "arguments", "{}")
                        if not isinstance(func, dict)
                        else func.get("arguments", "{}")
                    )
                    try:
                        args = (
                            _json.loads(args_str) if isinstance(args_str, str) else (args_str or {})
                        )
                    except (ValueError, TypeError):
                        args = {}
                    tool_calls_parsed.append(
                        {
                            "id": getattr(tc, "id", ""),
                            "name": getattr(func, "name", "")
                            if not isinstance(func, dict)
                            else func.get("name", ""),
                            "arguments": args,
                        }
                    )
            return ChatResponse(
                content=content, model=model, usage=usage, tool_calls=tool_calls_parsed
            )
        except (AttributeError, IndexError, TypeError) as e:
            # 修复: 原 ``LLMError(msg, provider=...)`` 会抛 TypeError (LLMError 不接受 kwarg)
            msg = f"LLM 响应解析失败 (provider={self.config.provider.value}): {e}"
            raise LLMError(msg) from e

    def _chat_ollama(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
        tools: list[JSONDict] | None,
    ) -> ChatResponse:
        """直接调用 Ollama 原生 API, 避免本地路径依赖 LiteLLM 导入链。"""
        payload: JSONDict = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if tools:
            payload["tools"] = tools

        data = self._post_json(f"{self.config.host.rstrip('/')}/api/chat", payload, timeout)
        msg = data.get("message")
        message = msg if isinstance(msg, dict) else {}
        content = message.get("content")
        usage = self._ollama_usage(data)
        return ChatResponse(
            content=content if isinstance(content, str) else "",
            model=str(data.get("model") or self.config.model),
            usage=usage,
            tool_calls=self._parse_ollama_tool_calls(message.get("tool_calls")),
        )

    def _chat_openai_compatible(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float,
        max_tokens: int,
        timeout: int,
        tools: list[JSONDict] | None,
        tool_choice: ToolChoice,
    ) -> ChatResponse:
        """直接调用 LM Studio / OpenAI 兼容本地 API。"""
        base = (self.config.host or "http://localhost:1234/v1").rstrip("/")
        payload: JSONDict = {
            "model": self.config.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
        if tool_choice:
            payload["tool_choice"] = tool_choice

        data = self._post_json(f"{base}/chat/completions", payload, timeout)
        try:
            choice = data["choices"][0]
            message = choice.get("message") or {}
            usage_raw = data.get("usage") or {}
            usage = {
                "prompt_tokens": int(usage_raw.get("prompt_tokens") or 0),
                "completion_tokens": int(usage_raw.get("completion_tokens") or 0),
            }
            return ChatResponse(
                content=str(message.get("content") or ""),
                model=str(data.get("model") or self.config.model),
                usage=usage,
                tool_calls=self._parse_openai_tool_calls(message.get("tool_calls")),
            )
        except (KeyError, IndexError, TypeError, ValueError) as e:
            msg = f"OpenAI 兼容响应解析失败 (provider={self.config.provider.value}): {e}"
            raise LLMError(msg) from e

    def _post_json(self, url: str, payload: JSONDict, timeout: int) -> JSONDict:
        """POST JSON 并返回对象。"""
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": "silo-llm"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
        except Exception as e:
            raise classify_exception(e, provider=self.config.provider.value) from e

        try:
            data = json.loads(raw)
        except ValueError as e:
            msg = f"LLM 返回非 JSON 响应 (provider={self.config.provider.value})"
            raise LLMError(msg) from e
        if not isinstance(data, dict):
            msg = f"LLM 返回结构异常 (provider={self.config.provider.value})"
            raise LLMError(msg)
        return data

    @staticmethod
    def _ollama_usage(data: JSONDict) -> dict[str, int] | None:
        """把 Ollama token 统计映射到统一 usage。"""
        prompt = data.get("prompt_eval_count")
        completion = data.get("eval_count")
        if prompt is None and completion is None:
            return None
        return {
            "prompt_tokens": int(prompt or 0),
            "completion_tokens": int(completion or 0),
        }

    @staticmethod
    def _parse_ollama_tool_calls(raw_tool_calls: Any) -> list[JSONDict] | None:
        """解析 Ollama tool_calls。"""
        if not raw_tool_calls:
            return None
        parsed: list[JSONDict] = []
        for idx, tc in enumerate(raw_tool_calls):
            if not isinstance(tc, dict):
                continue
            func = tc.get("function")
            function = func if isinstance(func, dict) else {}
            args = function.get("arguments") or {}
            parsed.append(
                {
                    "id": str(tc.get("id") or f"ollama-tool-{idx}"),
                    "name": str(function.get("name") or ""),
                    "arguments": args if isinstance(args, dict) else {},
                }
            )
        return parsed or None

    @staticmethod
    def _parse_openai_tool_calls(raw_tool_calls: Any) -> list[JSONDict] | None:
        """解析 OpenAI 兼容 tool_calls。"""
        if not raw_tool_calls:
            return None
        parsed: list[JSONDict] = []
        for tc in raw_tool_calls:
            if not isinstance(tc, dict):
                continue
            func = tc.get("function")
            function = func if isinstance(func, dict) else {}
            args_raw = function.get("arguments") or "{}"
            try:
                args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
            except ValueError:
                args = {}
            parsed.append(
                {
                    "id": str(tc.get("id") or ""),
                    "name": str(function.get("name") or ""),
                    "arguments": args if isinstance(args, dict) else {},
                }
            )
        return parsed or None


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

    def chat_stream(
        self, messages: list[ChatMessage], **kwargs: Any
    ) -> Iterator[str]:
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
