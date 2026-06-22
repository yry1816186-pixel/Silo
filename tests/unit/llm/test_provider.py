"""``silo.llm.provider`` 测试。"""

from __future__ import annotations

import json
import urllib.request
from unittest.mock import MagicMock, patch

import pytest

from silo.core.config import LLMConfig, LLMProvider
from silo.llm.provider import (
    ChatMessage,
    ChatResponse,
    CloudNotConfirmedError,
    LiteLLMProvider,
    LLMError,
    LLMNotConfiguredError,
    NullProvider,
    available_providers,
    create_provider,
    provider_display_name,
    provider_privacy_warning,
)


@pytest.mark.unit
def test_null_provider() -> None:
    """NullProvider 不可用。"""
    p = NullProvider()
    assert p.is_available() is False
    assert p.is_local is True
    with pytest.raises(LLMNotConfiguredError):
        p.chat([ChatMessage(role="user", content="hi")])


@pytest.mark.unit
def test_create_provider_none() -> None:
    """provider=none 创建 NullProvider。"""
    cfg = LLMConfig(provider=LLMProvider.NONE)
    p = create_provider(cfg)
    assert isinstance(p, NullProvider)


@pytest.mark.unit
def test_create_provider_ollama() -> None:
    """provider=ollama 创建 LiteLLMProvider。"""
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    p = create_provider(cfg)
    assert isinstance(p, LiteLLMProvider)
    assert p.is_local is True
    assert p.name == "ollama"


@pytest.mark.unit
def test_litellm_model_string() -> None:
    """各 provider 的 model string 正确。"""
    cases = [
        (LLMProvider.OLLAMA, "qwen2.5", "ollama/qwen2.5"),
        (LLMProvider.DEEPSEEK, "deepseek-chat", "deepseek/deepseek-chat"),
        (LLMProvider.QWEN, "qwen-max", "dashscope/qwen-max"),
        (LLMProvider.GLM, "glm-4", "zhipu/glm-4"),
        (LLMProvider.MOONSHOT, "moonshot-v1-8k", "moonshot/moonshot-v1-8k"),
    ]
    for provider, model, expected in cases:
        cfg = LLMConfig(provider=provider, model=model)
        p = LiteLLMProvider(cfg)
        assert p._litellm_model_string() == expected, f"{provider}: {p._litellm_model_string()}"


@pytest.mark.unit
def test_cloud_not_confirmed_raises() -> None:
    """云端 provider 未确认时 chat 抛 CloudNotConfirmedError。"""
    cfg = LLMConfig(
        provider=LLMProvider.DEEPSEEK,
        api_key="sk-test",
        cloud_confirmed=False,
    )
    p = LiteLLMProvider(cfg)
    with pytest.raises(CloudNotConfirmedError, match="未确认"):
        p.chat([ChatMessage(role="user", content="hi")])


@pytest.mark.unit
def test_cloud_no_api_key_not_available() -> None:
    """云端无 api_key 时 is_available 返回 False。"""
    cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="", cloud_confirmed=True)
    p = LiteLLMProvider(cfg)
    assert p.is_available() is False


@pytest.mark.unit
def test_chat_success() -> None:
    """成功的 chat 调用返回 ChatResponse。

    该测试 mock 项目内的 LiteLLM 调用入口, 不导入真实 litellm。
    """
    cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="sk-test", cloud_confirmed=True)
    p = LiteLLMProvider(cfg)

    # Mock litellm.completion
    mock_response = MagicMock()
    mock_response.choices = [MagicMock()]
    mock_response.choices[0].message.content = '{"todos": []}'
    mock_response.model = "deepseek-chat"
    mock_response.usage = MagicMock(prompt_tokens=10, completion_tokens=5)

    with patch("silo.llm.provider._litellm_completion", return_value=mock_response):
        resp = p.chat([ChatMessage(role="user", content="hi")])

    assert isinstance(resp, ChatResponse)
    assert '{"todos": []}' in resp.content
    assert resp.usage is not None
    assert resp.usage["prompt_tokens"] == 10


@pytest.mark.unit
def test_chat_litellm_failure() -> None:
    """LiteLLM 调用失败抛 LLMError (R2: 错误分类后, network error 归为 ProviderUnavailableError)。

    该测试 mock 项目内的 LiteLLM 调用入口, 不导入真实 litellm。
    """
    cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="sk-test", cloud_confirmed=True)
    p = LiteLLMProvider(cfg)

    with patch("silo.llm.provider._litellm_completion", side_effect=Exception("network error")):
        # R2: provider 现在用 classify_exception, "network error" 归为 ProviderUnavailableError
        with pytest.raises(LLMError):
            p.chat([ChatMessage(role="user", content="hi")])


@pytest.mark.unit
def test_ollama_chat_direct_success() -> None:
    """Ollama 本地 provider 直连原生 API, 不导入 LiteLLM。"""
    cfg = LLMConfig(provider=LLMProvider.OLLAMA, model="qwen-test")
    p = LiteLLMProvider(cfg)

    mock_response = MagicMock()
    mock_response.__enter__.return_value = mock_response
    mock_response.read.return_value = json.dumps(
        {
            "model": "qwen-test",
            "message": {"role": "assistant", "content": "ok"},
            "prompt_eval_count": 3,
            "eval_count": 2,
        }
    ).encode("utf-8")

    with (
        patch("silo.llm.provider._ping_local_host", return_value=True),
        patch("urllib.request.urlopen", return_value=mock_response),
        patch("silo.llm.provider._litellm_completion") as completion,
    ):
        resp = p.chat([ChatMessage(role="user", content="hi")])

    assert resp.content == "ok"
    assert resp.model == "qwen-test"
    assert resp.usage == {"prompt_tokens": 3, "completion_tokens": 2}
    completion.assert_not_called()


@pytest.mark.llm
def test_ollama_live_chat_smoke() -> None:
    """真实 Ollama 冒烟测试: 仅在 ``--run-llm`` 且本地服务可用时运行。"""
    host = "http://localhost:11434"
    try:
        with urllib.request.urlopen(f"{host}/api/tags", timeout=2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        pytest.skip(f"Ollama 不可达: {e}")

    models = data.get("models") if isinstance(data, dict) else []
    if not models:
        pytest.skip("Ollama 未安装模型")
    model = str(models[0].get("name") or "")
    if not model:
        pytest.skip("Ollama 模型名为空")

    cfg = LLMConfig(provider=LLMProvider.OLLAMA, model=model, host=host)
    p = LiteLLMProvider(cfg)
    resp = p.chat(
        [ChatMessage(role="user", content="只回复两个字: 可用")],
        temperature=0.0,
        max_tokens=8,
        timeout=60,
    )
    assert resp.content.strip()


@pytest.mark.unit
def test_available_providers() -> None:
    """available_providers 不含 NONE。"""
    providers = available_providers()
    assert LLMProvider.NONE not in providers
    assert LLMProvider.OLLAMA in providers
    assert LLMProvider.DEEPSEEK in providers


@pytest.mark.unit
def test_provider_display_name() -> None:
    """显示名正确。"""
    assert "Ollama" in provider_display_name(LLMProvider.OLLAMA)
    assert "DeepSeek" in provider_display_name(LLMProvider.DEEPSEEK)
    assert "规则模式" in provider_display_name(LLMProvider.NONE)


@pytest.mark.unit
def test_provider_privacy_warning() -> None:
    """本地 provider 无警告, 云端有警告。"""
    assert provider_privacy_warning(LLMProvider.OLLAMA) == ""
    assert provider_privacy_warning(LLMProvider.LMSTUDIO) == ""
    warning = provider_privacy_warning(LLMProvider.DEEPSEEK)
    assert "离开本机" in warning
    assert "云端" in warning


@pytest.mark.unit
def test_chat_response_dataclass() -> None:
    """ChatResponse 是 frozen dataclass。"""
    r = ChatResponse(content="hello", model="test")
    assert r.content == "hello"
    assert r.model == "test"
    assert r.usage is None
    # frozen
    with pytest.raises(AttributeError):
        r.content = "x"  # type: ignore[misc]


# ---- P1-5: 流式 chat_stream (真流式, 逐 chunk yield) ----


def _make_stream_chunk(content: str | None) -> MagicMock:
    """构造一个 litellm 流式 chunk (choices[0].delta.content)。"""
    chunk = MagicMock()
    chunk.choices = [MagicMock()]
    chunk.choices[0].delta.content = content
    return chunk


@pytest.mark.unit
def test_litellm_chat_stream_yields_chunks() -> None:
    """★ P1-5: litellm 路径真流式, 逐 chunk yield (非整段); None delta 被跳过。"""
    cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="sk-test", cloud_confirmed=True)
    p = LiteLLMProvider(cfg)
    stream = [
        _make_stream_chunk("你"),
        _make_stream_chunk("好"),
        _make_stream_chunk(None),  # 空 delta 应跳过
        _make_stream_chunk("世界"),
    ]

    with patch("silo.llm.provider._litellm_completion", return_value=stream):
        chunks = list(p.chat_stream([ChatMessage(role="user", content="hi")]))

    assert chunks == ["你", "好", "世界"]


@pytest.mark.unit
def test_litellm_chat_stream_failure_classified() -> None:
    """★ P1-5: 流式调用失败抛 LLMError (经 classify_exception 分类)。"""
    cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="sk-test", cloud_confirmed=True)
    p = LiteLLMProvider(cfg)

    with patch("silo.llm.provider._litellm_completion", side_effect=Exception("network error")):
        with pytest.raises(LLMError):
            list(p.chat_stream([ChatMessage(role="user", content="hi")]))


@pytest.mark.unit
def test_ollama_chat_stream_yields_ndjson() -> None:
    """★ P1-5: Ollama 流式逐行解析 NDJSON, yield message.content 增量, 读完关闭。"""
    cfg = LLMConfig(provider=LLMProvider.OLLAMA, model="qwen-test")
    p = LiteLLMProvider(cfg)

    # bytes 字面量不能含非 ASCII (中文), 故用 str + encode("utf-8")
    ndjson_lines = [
        (line + "\n").encode("utf-8")
        for line in [
            '{"message": {"role": "assistant", "content": "你好"}}',
            '{"message": {"content": "世界"}}',
            '{"done": true}',
        ]
    ]
    mock_resp = MagicMock()
    mock_resp.__iter__.return_value = iter(ndjson_lines)

    with (
        patch("silo.llm.provider._ping_local_host", return_value=True),
        patch("urllib.request.urlopen", return_value=mock_resp),
    ):
        chunks = list(p.chat_stream([ChatMessage(role="user", content="hi")]))

    assert chunks == ["你好", "世界"]
    mock_resp.close.assert_called_once()


@pytest.mark.unit
def test_openai_compatible_chat_stream_yields_sse() -> None:
    """★ P1-5: LM Studio/OpenAI 流式解析 SSE ``data:`` 行, yield delta.content。"""
    cfg = LLMConfig(provider=LLMProvider.LMSTUDIO, model="qwen-test")
    p = LiteLLMProvider(cfg)

    sse_lines = [
        b'data: {"choices": [{"delta": {"content": "Hello"}}]}\n',
        b'data: {"choices": [{"delta": {"content": " world"}}]}\n',
        b'data: [DONE]\n',
    ]
    mock_resp = MagicMock()
    mock_resp.__iter__.return_value = iter(sse_lines)

    with (
        patch("silo.llm.provider._ping_local_host", return_value=True),
        patch("urllib.request.urlopen", return_value=mock_resp),
    ):
        chunks = list(p.chat_stream([ChatMessage(role="user", content="hi")]))

    assert chunks == ["Hello", " world"]
    mock_resp.close.assert_called_once()


@pytest.mark.unit
def test_null_provider_chat_stream_raises() -> None:
    """★ P1-5: NullProvider.chat_stream 抛 LLMNotConfiguredError (无 LLM 时不可流式)。"""
    p = NullProvider()
    with pytest.raises(LLMNotConfiguredError):
        list(p.chat_stream([ChatMessage(role="user", content="hi")]))
