"""``silo.agent.engine`` tests."""

from __future__ import annotations

import pytest

from silo.agent.engine import AgentEngine
from silo.core.repository import Repository
from silo.llm.provider import ChatResponse


class _ToolCallingProvider:
    """Fake provider that returns a JSON-string tool call, then a final answer."""

    def __init__(self) -> None:
        self.calls = 0

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self.calls == 1:
            return ChatResponse(
                content="",
                model="fake",
                tool_calls=[
                    {
                        "id": "call-1",
                        "name": "list_todos",
                        "arguments": '{"status":"open"}',
                    }
                ],
            )
        return ChatResponse(content="你有 1 个待办: 提交报告。", model="fake")


class _UnavailableProvider:
    @property
    def name(self) -> str:
        return "fake"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return False

    def chat(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        raise AssertionError("不可用 provider 不应被调用")


@pytest.mark.unit
def test_agent_accepts_json_string_tool_arguments(repo: Repository) -> None:
    """Provider 返回字符串参数时, Agent 仍能正常执行工具并收集来源。"""
    repo.add_todo(
        fingerprint="todo-1",
        title="提交报告",
        detail="明天上午交",
        source_chat="项目群",
        source_sender="王老师",
    )
    provider = _ToolCallingProvider()
    engine = AgentEngine(provider, repo=repo)

    result = engine.run("我最近有哪些待办?")

    assert result.error == ""
    assert result.tool_calls_made == 1
    assert "提交报告" in result.answer
    assert result.sources[0]["title"] == "提交报告"


@pytest.mark.unit
def test_agent_unavailable_provider_uses_local_todos(repo: Repository) -> None:
    """模型不可用时, AI 助手仍应基于本地待办给用户答案。"""
    repo.add_todo(
        fingerprint="todo-local",
        title="提交报告",
        detail="明天上午交",
        source_chat="快速记录",
        source_sender="我",
    )
    engine = AgentEngine(_UnavailableProvider(), repo=repo)

    result = engine.run("今天有哪些待办?")

    assert result.error == "provider_unavailable"
    assert "当前 AI 模型不可用" in result.answer
    assert "提交报告" in result.answer
    assert result.sources[0]["kind"] == "todo"


# ---------------------------------------------------------------------------
# Phase 4 Task 20: on_chunk / on_tool_call 回调
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_on_tool_call_callback_invoked(repo: Repository) -> None:
    """on_tool_call 回调在每次工具调用时被触发 (name, args, result)。"""
    repo.add_todo(fingerprint="todo-1", title="提交报告")
    provider = _ToolCallingProvider()
    engine = AgentEngine(provider, repo=repo)

    tool_calls: list[tuple[str, dict, list]] = []
    engine.run(
        "我最近有哪些待办?",
        on_tool_call=lambda name, args, result: tool_calls.append((name, args, result)),
    )
    assert len(tool_calls) == 1
    name, args, result = tool_calls[0]
    assert name == "list_todos"
    assert isinstance(args, dict)
    assert isinstance(result, list)


@pytest.mark.unit
def test_on_chunk_callback_invoked_for_final_answer(repo: Repository) -> None:
    """on_chunk 回调在产出最终答案时分块调用 (模拟流式)。"""
    repo.add_todo(fingerprint="todo-1", title="提交报告")
    provider = _ToolCallingProvider()
    engine = AgentEngine(provider, repo=repo)

    chunks: list[str] = []
    engine.run(
        "我最近有哪些待办?",
        on_chunk=chunks.append,
    )
    # 最终答案 "你有 1 个待办: 提交报告。" 被分块发出
    full = "".join(chunks)
    assert "提交报告" in full
    assert len(chunks) >= 1


@pytest.mark.unit
def test_callbacks_none_by_default(repo: Repository) -> None:
    """不传回调时不报错。"""
    repo.add_todo(fingerprint="todo-1", title="提交报告")
    provider = _ToolCallingProvider()
    engine = AgentEngine(provider, repo=repo)
    result = engine.run("待办?")  # 不传 on_chunk/on_tool_call
    assert result.error == ""
