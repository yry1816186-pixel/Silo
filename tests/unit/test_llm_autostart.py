"""本地 LLM 服务自动拉起 + 模型预热的回归测试。

覆盖 :func:`silo.app._ensure_llm_backend_running` 和 :func:`_warmup_llm_model`:
- 云端 / NONE provider 不处理
- 找不到可执行文件不抛
- 预热连接失败静默不抛
- 非 Ollama provider 跳过预热
"""

from __future__ import annotations

import pytest

from silo.core.config import LLMProvider, SiloSettings


@pytest.mark.unit
def test_ensure_llm_backend_skips_cloud_and_none() -> None:
    """_ensure_llm_backend_running 对云端/NONE provider 直接返回 False。"""
    from silo.app import _ensure_llm_backend_running

    s = SiloSettings()
    s.llm.provider = LLMProvider.NONE
    assert _ensure_llm_backend_running(s) is False

    s.llm.provider = LLMProvider.DEEPSEEK
    assert _ensure_llm_backend_running(s) is False


@pytest.mark.unit
def test_find_local_llm_executable_does_not_raise(monkeypatch) -> None:
    """找不到可执行文件时返回 None 或 Path, 绝不抛异常。"""
    from silo.app import _find_local_llm_executable

    # 模拟 PATH 上没有 ollama (Linux 平台跳过 Windows 默认目录扫描)
    monkeypatch.setattr("silo.app.shutil.which", lambda _name: None)
    monkeypatch.setattr("silo.app.sys.platform", "linux")
    result = _find_local_llm_executable(LLMProvider.OLLAMA)
    assert result is None or hasattr(result, "exists")


@pytest.mark.unit
def test_warmup_llm_model_silent_on_connection_error() -> None:
    """_warmup_llm_model 连接失败时静默记录, 不抛 (非致命)。"""
    from silo.app import _warmup_llm_model

    # 指向不存在的端口, 必然连不上 → 不应抛
    _warmup_llm_model(LLMProvider.OLLAMA, "http://127.0.0.1:1", "nonexistent-model")


@pytest.mark.unit
def test_warmup_llm_model_skips_non_ollama() -> None:
    """非 Ollama provider 直接返回不预热 (LM Studio 预热策略暂未实现)。"""
    from silo.app import _warmup_llm_model

    _warmup_llm_model(LLMProvider.LMSTUDIO, "http://localhost:1234", "test-model")


@pytest.mark.unit
def test_ensure_llm_backend_starts_warmup_thread_for_ollama(monkeypatch) -> None:
    """provider=ollama 且服务已通 + 模型已装时, 启动后台预热 (不阻塞)。"""
    from silo.app import _ensure_llm_backend_running

    started: list[bool] = []

    def _fake_warmup(provider, host, model):
        started.append(True)

    # 模拟服务已在跑
    monkeypatch.setattr("silo.llm.provider._ping_local_host", lambda *_a, **_k: True)
    monkeypatch.setattr("silo.app._warmup_llm_model", _fake_warmup)
    # 模拟配置的模型已装 (跳过下载路径, 直接预热)
    monkeypatch.setattr(
        "silo.llm.models.list_ollama_models",
        lambda host, timeout=3.0: ["qwen2.5:7b"],
    )

    s = SiloSettings()
    s.llm.provider = LLMProvider.OLLAMA
    s.llm.model = "qwen2.5:7b"
    result = _ensure_llm_backend_running(s)
    assert result is True
    import time

    time.sleep(0.3)
    assert started, "预热函数未被调用"
