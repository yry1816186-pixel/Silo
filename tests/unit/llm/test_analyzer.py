"""``silo.llm.analyzer`` 测试。"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from silo.core.config import LLMConfig, LLMProvider
from silo.core.repository import Repository
from silo.datasources.base import ChatWindow, MessageType, RawMessage
from silo.llm.analyzer import (
    AnalysisResult,
    Analyzer,
    FileCandidate,
    TodoCandidate,
    _normalize,
    persist_analysis_result,
)
from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase


class _MockProvider(LLMProviderBase):
    """可控的 mock provider (返回预设响应)。"""

    def __init__(self, response_content: str = '{"todos": []}', *, available: bool = True) -> None:
        self._response = response_content
        self._available = available
        self.calls: list[list[ChatMessage]] = []

    @property
    def name(self) -> str:
        return "mock"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return self._available

    def chat(self, messages: list[ChatMessage], **kwargs: object) -> ChatResponse:
        self.calls.append(messages)
        return ChatResponse(content=self._response, model="mock-model")


def _make_msg(
    mid: str, ts: int, text: str, *, sender: str = "张三", file_name: str = "", chat: str = "c1"
) -> RawMessage:
    return RawMessage(
        source_id=mid,
        fingerprint=f"f-{mid}",
        timestamp=ts,
        chat_id=chat,
        chat_display=chat,
        sender_id="s1",
        sender_display=sender,
        msg_type=MessageType.FILE if file_name else MessageType.TEXT,
        text=text,
        file_name=file_name,
        file_size=1024 if file_name else 0,
    )


# ---- 候选项 ----


@pytest.mark.unit
def test_todo_candidate_fingerprint() -> None:
    """TodoCandidate 自动生成指纹。"""
    tc = TodoCandidate(title="交报告", source_wxid="c1")
    assert tc.fingerprint
    assert len(tc.fingerprint) == 32


@pytest.mark.unit
def test_todo_candidate_fingerprint_stable() -> None:
    """相同输入产生相同指纹。"""
    tc1 = TodoCandidate(title="交报告", source_wxid="c1")
    tc2 = TodoCandidate(title="交报告", source_wxid="c1")
    assert tc1.fingerprint == tc2.fingerprint


@pytest.mark.unit
def test_file_candidate_fingerprint() -> None:
    """FileCandidate 自动生成指纹。"""
    fc = FileCandidate(file_name="doc.pdf", source_wxid="c1", source_msg_ts=1000)
    assert fc.fingerprint
    assert len(fc.fingerprint) == 32


@pytest.mark.unit
def test_normalize() -> None:
    """归一化: 去空白 + 小写 + 去标点。"""
    assert _normalize("Hello World") == "helloworld"
    assert _normalize("你好, 世界!") == "你好世界"
    assert _normalize("") == ""


# ---- Analyzer ----


@pytest.mark.unit
def test_analyzer_no_messages(repo: Repository) -> None:
    """空消息窗口不报错。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    win = ChatWindow(chat_id="c1", chat_display="x", is_group=False, messages=[])
    result = analyzer.analyze([win], repo)
    assert result.todos == []
    assert result.files == []


@pytest.mark.unit
def test_analyzer_extracts_files(repo: Repository) -> None:
    """文件消息被提取 (规则, 不需 LLM)。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        _make_msg("1", 100, "看下这个", file_name="报告.pdf"),
        _make_msg("2", 200, "收到"),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.files) == 1
    assert result.files[0].file_name == "报告.pdf"


@pytest.mark.unit
def test_analyzer_skips_low_weight(repo: Repository) -> None:
    """低权重会话被跳过。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    # 把权重降到很低
    repo.adjust_chat_weight("low_chat", -100)
    msgs = [_make_msg("1", 100, "明天交报告", chat="low_chat")]
    win = ChatWindow(chat_id="low_chat", chat_display="低权重", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert result.chats_skipped == 1
    assert result.chats_analyzed == 0


@pytest.mark.unit
def test_analyzer_llm_disabled(repo: Repository) -> None:
    """LLM 不可用时仅规则模式 (不提取待办)。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert result.llm_enabled is False
    # 文件仍提取 (规则), 但 todos 为空 (无 LLM)
    assert result.todos == []


@pytest.mark.unit
def test_analyzer_llm_extracts_todos(repo: Repository) -> None:
    """LLM 提取待办。"""
    provider = _MockProvider(
        response_content='{"todos": [{"title": "交报告", "priority": 1, "due_hint": "明天10点"}]}'
    )
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert result.todos[0].title == "交报告"
    assert result.todos[0].priority == 1
    assert result.todos[0].source_wxid == "c1"


@pytest.mark.unit
def test_analyzer_llm_failure_graceful(repo: Repository) -> None:
    """LLM 调用失败时优雅降级 (不崩溃, 返回空 todos)。"""
    provider = MagicMock(spec=LLMProviderBase)
    provider.is_available.return_value = True
    provider.is_local = True
    provider.name = "mock"
    provider.chat.side_effect = Exception("network error")

    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    # 不崩溃, todos 为空
    assert result.todos == []


# ---- persist_analysis_result ----


@pytest.mark.unit
def test_persist_analysis_result(repo: Repository) -> None:
    """持久化分析结果, 去重。"""
    result = AnalysisResult(
        todos=[
            TodoCandidate(title="交报告", source_wxid="c1"),
            TodoCandidate(title="交报告", source_wxid="c1"),  # 重复指纹
        ],
        files=[
            FileCandidate(file_name="doc.pdf", source_wxid="c1", source_msg_ts=100),
        ],
    )
    added_t, added_f = persist_analysis_result(result, repo)
    assert added_t == 1  # 去重
    assert added_f == 1
    # 再次持久化, 全部去重
    added_t2, added_f2 = persist_analysis_result(result, repo)
    assert added_t2 == 0
    assert added_f2 == 0
