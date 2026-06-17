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
