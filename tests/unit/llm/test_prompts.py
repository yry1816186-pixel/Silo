"""``silo.llm.prompts`` 测试。"""

from __future__ import annotations

import pytest

from silo.datasources.base import ChatWindow, MessageType, RawMessage
from silo.llm.prompts import (
    SYSTEM_PROMPT,
    SYSTEM_PROMPT_EN,
    SYSTEM_PROMPT_ZH,
    build_user_prompt,
    extract_todo_candidates,
    get_system_prompt,
    parse_llm_json,
)


@pytest.mark.unit
def test_system_prompts_exist() -> None:
    """系统提示词非空。"""
    assert len(SYSTEM_PROMPT) > 100
    assert len(SYSTEM_PROMPT_ZH) > 100
    assert len(SYSTEM_PROMPT_EN) > 100


@pytest.mark.unit
def test_get_system_prompt_by_language() -> None:
    """按语言获取提示词。"""
    assert get_system_prompt("zh-CN") == SYSTEM_PROMPT_ZH
    assert get_system_prompt("en") == SYSTEM_PROMPT_EN
    assert get_system_prompt("en-US") == SYSTEM_PROMPT_EN
    # 未知语言默认中文
    assert get_system_prompt("fr") == SYSTEM_PROMPT_ZH


@pytest.mark.unit
def test_build_user_prompt_basic() -> None:
    """用户提示词包含会话信息和消息。"""
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=1_700_000_000,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="你好",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    prompt = build_user_prompt(win)
    assert "张三" in prompt
    assert "私聊" in prompt
    assert "李四: 你好" in prompt


@pytest.mark.unit
def test_build_user_prompt_group() -> None:
    """群聊提示词标记群聊。"""
    win = ChatWindow(chat_id="g1", chat_display="工作群", is_group=True)
    prompt = build_user_prompt(win)
    assert "群聊" in prompt


@pytest.mark.unit
def test_build_user_prompt_long_text_truncated() -> None:
    """超长消息文本被截断。"""
    long_text = "x" * 500
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=1_700_000_000,
            chat_id="c",
            chat_display="x",
            text=long_text,
        ),
    ]
    win = ChatWindow(chat_id="c", chat_display="x", is_group=False, messages=msgs)
    prompt = build_user_prompt(win)
    # 原文 500 字, 应被截断到 250 + …
    assert "…" in prompt
    assert "x" * 300 not in prompt


@pytest.mark.unit
def test_parse_llm_json_plain() -> None:
    """纯 JSON 解析。"""
    result = parse_llm_json('{"todos": [{"title": "交报告", "priority": 1}]}')
    assert len(result["todos"]) == 1
    assert result["todos"][0]["title"] == "交报告"


@pytest.mark.unit
def test_parse_llm_json_markdown_fence() -> None:
    """带 markdown fence 的 JSON。"""
    text = '```json\n{"todos": [{"title": "test"}]}\n```'
    result = parse_llm_json(text)
    assert len(result["todos"]) == 1


@pytest.mark.unit
def test_parse_llm_json_with_prefix_text() -> None:
    """前后有多余文本。"""
    text = '好的, 分析结果如下:\n{"todos": [{"title": "x"}]}\n以上。'
    result = parse_llm_json(text)
    assert len(result["todos"]) == 1


@pytest.mark.unit
def test_parse_llm_json_trailing_comma() -> None:
    """尾逗号容错。"""
    text = '{"todos": [{"title": "x",},],}'
    result = parse_llm_json(text)
    assert len(result["todos"]) == 1


@pytest.mark.unit
def test_parse_llm_json_empty() -> None:
    """空待办。"""
    result = parse_llm_json('{"todos": []}')
    assert result["todos"] == []


@pytest.mark.unit
def test_parse_llm_json_invalid() -> None:
    """无效 JSON 返回空 todos。"""
    result = parse_llm_json("not json at all")
    assert result == {"todos": []}


@pytest.mark.unit
def test_extract_todo_candidates_valid() -> None:
    """提取有效候选项。"""
    llm_result = {
        "todos": [
            {"title": "交报告", "detail": "李四说的", "priority": 1, "due_hint": "明天"},
            {"title": "报名", "priority": 2},  # 中文两字待办应保留
            {"title": "ab", "priority": 2},  # 太短, 跳过
            {"title": "正常待办", "priority": "invalid"},  # priority 容错
            {"title": "", "priority": 1},  # 空 title
        ]
    }
    candidates = extract_todo_candidates(llm_result, min_title_length=3)
    assert len(candidates) == 3
    assert candidates[0]["title"] == "交报告"
    assert candidates[0]["priority"] == 1
    assert candidates[1]["title"] == "报名"
    # invalid priority -> 3
    assert candidates[2]["priority"] == 3


@pytest.mark.unit
def test_extract_todo_candidates_priority_bounds() -> None:
    """priority 被限制在 1-3。"""
    llm_result = {
        "todos": [
            {"title": "高", "priority": 0},  # 低于 1 -> 1
            {"title": "中", "priority": 5},  # 高于 3 -> 3
        ]
    }
    candidates = extract_todo_candidates(llm_result, min_title_length=1)
    assert candidates[0]["priority"] == 1
    assert candidates[1]["priority"] == 3


@pytest.mark.unit
def test_extract_todo_candidates_confidence() -> None:
    """confidence 被归一化到 0-1。"""
    llm_result = {
        "todos": [
            {"title": "提交报告", "priority": 1, "confidence": "82"},
            {"title": "确认报名", "priority": 2, "confidence": 0.6},
            {"title": "准备材料", "priority": 2},
        ]
    }
    candidates = extract_todo_candidates(llm_result, min_title_length=1)
    assert candidates[0]["confidence"] == pytest.approx(0.82)
    assert candidates[1]["confidence"] == pytest.approx(0.6)
    assert candidates[2]["confidence"] == 0.0


@pytest.mark.unit
def test_extract_todo_candidates_no_todos_key() -> None:
    """缺少 todos 键返回空。"""
    assert extract_todo_candidates({"other": "x"}) == []
    assert extract_todo_candidates({}) == []
