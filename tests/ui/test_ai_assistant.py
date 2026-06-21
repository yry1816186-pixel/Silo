"""``silo.ui.dialogs.ai_assistant.AIAssistantDialog`` 测试 (Phase 4 Task 20)。

覆盖:
- source_clicked 信号存在
- _make_ai_container 用 QTextBrowser 渲染 Markdown (代码块/列表/加粗)
- _make_source_chip 构造可点击 chip
- _source_tooltip 含字段信息
- _on_agent_chunk 流式追加 (替换 thinking 占位)
- _on_agent_tool_call 更新 thinking 标签
"""

from __future__ import annotations

from unittest.mock import MagicMock

from PySide6.QtWidgets import QTextBrowser

from silo.agent.engine import AgentEngine
from silo.ui.dialogs.ai_assistant import AIAssistantDialog


def _make_engine() -> AgentEngine:
    """构造一个 agent engine (provider 为 mock, 不实际调用)。"""
    provider = MagicMock()
    provider.is_available.return_value = False
    return AgentEngine(provider, repo=MagicMock(), data_sources=[])


class TestAIAssistantDialog:
    def test_dialog_has_source_clicked_signal(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        assert hasattr(dlg, "source_clicked")

    def test_make_ai_container_renders_markdown(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """AI 气泡正文用 QTextBrowser 渲染 Markdown。"""
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        md = "**加粗** 和 `代码` 与列表:\n\n- 项1\n- 项2"
        container = dlg._make_ai_container(md)
        # body_label 应是 QTextBrowser
        body = getattr(container, "body_label", None)
        assert body is not None
        assert isinstance(body, QTextBrowser)
        # Markdown 被渲染 (QTextBrowser.toPlainText 提取纯文本)
        plain = body.toPlainText()
        assert "加粗" in plain
        assert "项1" in plain

    def test_make_ai_container_with_sources_renders_chips(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """带来源时渲染可点击 chip。"""
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        sources = [
            {"title": "提交报告", "source_chat": "项目群"},
            {"file_name": "spec.pdf"},
        ]
        container = dlg._make_ai_container("回答", sources=sources)
        # 容器内应有 QPushButton (chip)
        from PySide6.QtWidgets import QPushButton

        chips = container.findChildren(QPushButton)
        # 至少有来源 chip (可能还有复制按钮)
        chip_texts = [c.text() for c in chips]
        assert any("提交报告" in t for t in chip_texts)
        assert any("spec.pdf" in t for t in chip_texts)

    def test_source_chip_click_emits_signal(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """点击来源 chip 触发 source_clicked 信号。"""
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        source = {"title": "测试待办", "kind": "todo"}
        container = dlg._make_ai_container("回答", sources=[source])
        from PySide6.QtWidgets import QPushButton

        chips = container.findChildren(QPushButton)
        # 找到来源 chip (非复制按钮)
        source_chip = next((c for c in chips if "测试待办" in c.text()), None)
        assert source_chip is not None
        captured: list[dict] = []
        dlg.source_clicked.connect(captured.append)
        source_chip.click()
        assert len(captured) == 1
        assert captured[0]["title"] == "测试待办"

    def test_source_chip_missing_fields_uses_fallback_label(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """来源无常见字段时用 "来源 N" 兜底。"""
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        chip = dlg._make_source_chip({"unknown": "x"}, 0)
        assert chip is not None
        assert "来源 1" in chip.text()

    def test_source_chip_empty_returns_none(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        """来源所有字段为空时返回 None。"""
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        chip = dlg._make_source_chip({"title": ""}, 0)
        assert chip is None

    def test_source_tooltip_contains_fields(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        tooltip = dlg._source_tooltip({"title": "T", "sender": "S", "source_chat": "C"})
        assert "title" in tooltip
        assert "sender" in tooltip


class TestStreamingCallbacks:
    """Phase 4 Task 20: _on_agent_chunk / _on_agent_tool_call。"""

    def test_on_agent_chunk_creates_streaming_bubble(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        # 先模拟一个 thinking 占位 (与 _on_send 一致)
        dlg._add_ai_bubble("正在查找相关信息")
        dlg._on_agent_chunk("第一段")
        assert dlg._streaming_body is not None
        assert "第一段" in dlg._streaming_text

    def test_on_agent_chunk_appends_text(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        dlg._add_ai_bubble("正在查找")
        dlg._on_agent_chunk("段A")
        dlg._on_agent_chunk("段B")
        assert "段A" in dlg._streaming_text
        assert "段B" in dlg._streaming_text

    def test_on_agent_tool_call_records_step(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        dlg._add_ai_bubble("正在查找")
        dlg._on_agent_tool_call("search_messages", {"q": "报告"}, [{"snippet": "hi"}])
        assert len(dlg._tool_steps) == 1
        assert dlg._tool_steps[0]["name"] == "search_messages"

    def test_on_agent_done_clears_streaming_state(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        engine = _make_engine()
        dlg = AIAssistantDialog(agent_engine=engine)
        qtbot.addWidget(dlg)
        dlg._add_ai_bubble("正在查找")
        dlg._on_agent_chunk("段")
        # 模拟 agent 完成
        result = MagicMock()
        result.answer = "最终答案"
        result.sources = []
        dlg._on_agent_done(result)
        assert dlg._streaming_body is None
        assert dlg._streaming_text == ""
