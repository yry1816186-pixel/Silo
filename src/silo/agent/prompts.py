"""Agent 的 system prompt 和 tools schema (OpenAI tools API 格式)。"""

from __future__ import annotations

from typing import Any

AGENT_SYSTEM_PROMPT_ZH = """你是用户的私人消息助手,可以搜索用户的微信聊天记录、文件和待办事项。

你的能力:
1. search_messages: 按关键词搜索微信消息 (支持中文子串匹配)
2. search_files: 搜索文件 (待处理的 + 历史收发的)
3. list_todos: 查看用户的待办事项
4. get_message_context: 查看某个会话的上下文消息

工作方式:
- 收到用户问题时,先思考需要什么信息,调用合适的工具搜索
- 可以连续调用多个工具 (例如先搜消息再搜文件)
- 基于搜索结果给出准确、有用的回答,不要编造
- 回答时引用消息来源 (会话名、发送者、时间)
- 如果搜索结果为空,如实告诉用户没找到,不要猜测

注意事项:
- search_messages 的 keyword 用最核心的词 (如"保研""报名""作业")
- days_back 控制回看天数 (默认 7 天,历史问题用 30)
- 用中文回答,简洁有条理
"""

AGENT_SYSTEM_PROMPT_EN = """You are the user's personal message assistant. You can search the user's WeChat chat history, files, and to-do items.

Your capabilities:
1. search_messages: search WeChat messages by keyword (supports Chinese substring matching)
2. search_files: search files (pending + historical sent/received)
3. list_todos: view the user's to-do items
4. get_message_context: view context messages of a chat

How you work:
- When receiving a user question, first think about what information you need and call the appropriate tool to search
- You can call multiple tools in sequence (e.g., search messages first, then files)
- Based on the search results, give accurate and useful answers. Do not fabricate
- When answering, cite message sources (chat name, sender, time)
- If the search results are empty, honestly tell the user you found nothing. Do not guess

Notes:
- For search_messages, use the most essential keyword (e.g., "report", "registration", "homework")
- days_back controls how many days back to look (default 7, use 30 for historical queries)
- Answer in English, concisely and clearly
"""


def get_agent_system_prompt(language: str = "zh-CN") -> str:
    """按语言获取 Agent 系统提示词。

    Args:
        language: 语言代码 ("zh-CN" 或 "en-US")。

    Returns:
        对应语言的 Agent 系统提示词。
    """
    if language.startswith("en"):
        return AGENT_SYSTEM_PROMPT_EN
    return AGENT_SYSTEM_PROMPT_ZH


# OpenAI tools API 格式的工具定义
TOOLS_SCHEMA: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_messages",
            "description": "搜索微信聊天消息。按关键词(中文子串)匹配,返回匹配的消息列表。用于查找包含特定内容的聊天记录。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "搜索关键词,如'保研''报名''作业截止'",
                    },
                    "days_back": {
                        "type": "integer",
                        "description": "回看天数(从今天往前),默认7,历史搜索用30",
                        "default": 7,
                    },
                    "chat_name": {
                        "type": "string",
                        "description": "可选:只搜某个会话(模糊匹配群名/联系人名)",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回上限,默认50",
                        "default": 50,
                    },
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_files",
            "description": "搜索文件:包括待处理文件和历史收发的文件消息。可按文件名或发送者搜索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": "文件名或发送者关键词,空字符串列出全部待处理文件",
                        "default": "",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回上限,默认20",
                        "default": 20,
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_todos",
            "description": "查看用户的待办事项列表。",
            "parameters": {
                "type": "object",
                "properties": {
                    "status": {
                        "type": "string",
                        "enum": ["open", "done", "dismissed", "all"],
                        "description": "待办状态,默认open(未完成)",
                        "default": "open",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_message_context",
            "description": "查看某个会话(群聊/联系人)的上下文消息。当你需要看某个聊天的完整对话时使用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "chat_name": {
                        "type": "string",
                        "description": "会话名(群名或联系人名,支持模糊匹配)",
                    },
                    "around_date": {
                        "type": "string",
                        "description": "可选日期,如'06-15'或'2026-06-15',围绕这天查看",
                        "default": "",
                    },
                    "count": {
                        "type": "integer",
                        "description": "消息条数,默认20",
                        "default": 20,
                    },
                },
                "required": ["chat_name"],
            },
        },
    },
]


__all__ = ["AGENT_SYSTEM_PROMPT_EN", "AGENT_SYSTEM_PROMPT_ZH", "TOOLS_SCHEMA", "get_agent_system_prompt"]
