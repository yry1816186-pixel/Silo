"""LLM 系统提示词与 JSON 解析 (复用自原项目 ``analyzer.py``)。

核心改进:
- 系统提示词逐字保留 (经过实际验证, 效果好)
- JSON 解析容错 (markdown fence + 尾逗号) 保留
- 支持多语言 (i18n) 扩展点

复用内容:
- :data:`SYSTEM_PROMPT` (待办提取的完整指令)
- :func:`build_user_prompt` (把 ChatWindow 格式化为 LLM 输入)
- :func:`parse_llm_json` (容错解析 LLM 输出)
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

from silo.datasources.base import ChatWindow

# ---------------------------------------------------------------------------
# 系统提示词 (逐字保留自原项目, 经验证有效)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_ZH = """你是消息分析助手,只提取"我"(登录用户)真正需要去做的待办。

【判断待办的三个必要条件,必须同时满足】
1. 动作指向: 明确需要"我"去做某事, 或直接@了"我"。不是泛泛通知所有人。
2. 具体可执行: 能说清到底要做什么。"记得关注""加油"这种不算。
3. 与我相关: 是对我说的事, 不是别人之间的对话、不是广告、不是别人的安排。

【宁可漏判, 绝不误判】
2-3条高质量待办远好于20条垃圾。如果拿不准是不是待办, 就不要提取。

【正例 - 是待办】
- "明天10点前把报告发我" (明确动作+时限, 私聊直接对我说)
- "请大家在群里回复是否参加" (需要我回复的动作)
- "周五前提交报名表" (有截止时间, 需要执行)

【反例 - 不是待办 (绝对不要提取)】
- "@张三 你看了吗" (别人之间@, 不是@我)
- "明天" / "收到" / "好的" / "哈哈哈" (碎片, 无动作)
- "下周考抽代" (某人在陈述自己的安排, 不是要求我)
- "GLM狂欢来啦" / "9.9元喝双杯" (广告/营销)
- "我想借500块" (别人的需求, 不是我的待办)
- "你能帮我问一下吗" (反问/闲聊语气, 通常不是严肃待办)
- 新闻链接/文章分享/视频号 (信息同步, 不是待办)

输出严格 JSON (不要 markdown 标记):
{"todos": [{"title": "要做什么(15字内)", "detail": "谁说的/关键上下文", "priority": 1或2或3, "due_hint": "截止时间,没有则空"}]}
priority: 1=高(今天必须/有明确时限) 2=中(近几天) 3=低(有空再说)
没有待办就输出: {"todos": []}"""

SYSTEM_PROMPT_EN = """You are a message analysis assistant that extracts ONLY to-dos that "I" (the logged-in user) genuinely need to act on.

[Three necessary conditions for a to-do, ALL must be met]
1. Action directed at me: clearly requires "me" to do something, or directly @mentions "me". Not a general notice to everyone.
2. Concrete & actionable: states what exactly to do. "Remember to follow up" or "keep it up" don't count.
3. Relevant to me: said TO me, not a conversation between others, not an ad, not someone else's plan.

[Prefer false negatives over false positives]
2-3 high-quality to-dos are far better than 20 junk ones. If unsure whether it's a to-do, do NOT extract it.

[Positive examples - IS a to-do]
- "Send me the report before 10am tomorrow" (clear action + deadline, said to me directly)
- "Please reply in the group whether you'll attend" (action requiring my reply)
- "Submit the registration form by Friday" (has deadline, needs execution)

[Negative examples - NOT a to-do (never extract)]
- "@John did you see it" (@ between others, not @me)
- "tomorrow" / "received" / "ok" / "haha" (fragments, no action)
- "Midterm next week" (someone stating their own plan, not requiring me)
- "Mega sale!" / "$0.99 double cups" (ads/marketing)
- "Can I borrow $500" (someone else's need, not my to-do)
- "Could you help me ask" (rhetorical/chitchat, usually not a serious to-do)
- News links/article shares/video posts (info sync, not a to-do)

Output strict JSON (no markdown fences):
{"todos": [{"title": "what to do (within 15 chars)", "detail": "who said it / key context", "priority": 1 or 2 or 3, "due_hint": "deadline, empty if none"}]}
priority: 1=high (must do today / has explicit deadline) 2=medium (within days) 3=low (whenever)
If no to-dos, output: {"todos": []}"""

# 默认用中文提示词 (本项目主要面向中文用户)
SYSTEM_PROMPT = SYSTEM_PROMPT_ZH

# R2 新增: prompt 版本号
# 每次 prompt 修改 (正例/反例/格式要求) 都 bump 版本号,
# 配合 ``tests/eval/`` golden set 在 CI 跑回归, 防止 prompt 漂移。
# 版本号也写入 :class:`Todo` 的元信息便于回溯 (R3 加字段)。
PROMPT_VERSION = "2.0.0-zh"
PROMPT_VERSION_EN = "2.0.0-en"


def get_system_prompt(language: str = "zh-CN") -> str:
    """按语言获取系统提示词。

    Args:
        language: 语言代码 ("zh-CN" 或 "en")。

    Returns:
        对应语言的系统提示词。
    """
    if language.startswith("en"):
        return SYSTEM_PROMPT_EN
    return SYSTEM_PROMPT_ZH


def get_prompt_version(language: str = "zh-CN") -> str:
    """获取当前 prompt 版本号 (R2 新增, 供 eval/golden set 用)。"""
    if language.startswith("en"):
        return PROMPT_VERSION_EN
    return PROMPT_VERSION


def supports_json_mode(provider: str) -> bool:
    """判断 provider 是否支持 ``response_format={"type":"json_object"}``。

    R2: 支持的 provider 强制 JSON 模式, 杜绝 markdown fence 解析失败;
    不支持的 (如老版 ollama) 退化为"prompt 里要求 JSON"。
    """
    # 已知支持 JSON mode 的 provider (按 LiteLLM 文档)
    json_mode_supported = {
        "openai",
        "deepseek",
        "glm",
        "zhipu",
        "moonshot",
        "dashscope",
        "qwen",
    }
    return any(p in provider.lower() for p in json_mode_supported)


# ---------------------------------------------------------------------------
# 用户提示词构造 (把 ChatWindow 格式化为 LLM 输入)
# ---------------------------------------------------------------------------


def build_user_prompt(win: ChatWindow) -> str:
    """把 :class:`ChatWindow` 格式化为 LLM 用户提示词。

    Args:
        win: 会话窗口 (含消息列表)。

    Returns:
        格式化的用户消息文本。
    """
    chat_type = "群聊" if win.is_group else "私聊"
    lines = [f"会话: {win.chat_display} ({chat_type})"]
    if win.messages:
        t0 = time.strftime("%m-%d %H:%M", time.localtime(win.messages[0].timestamp))
        t1 = time.strftime("%m-%d %H:%M", time.localtime(win.messages[-1].timestamp))
        lines.append(f"时间: {t0} ~ {t1}")
    lines.append("以下是消息 (发送者: 内容):\n")
    for m in win.messages:
        text = m.text or ""
        if len(text) > 250:
            text = text[:250] + "…"
        ts = time.strftime("%H:%M", time.localtime(m.timestamp))
        sender = m.sender_display or "?"
        lines.append(f"[{ts}] {sender}: {text}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# LLM 输出 JSON 解析 (容错, 逐字保留)
# ---------------------------------------------------------------------------


def parse_llm_json(text: str) -> dict[str, Any]:
    """容错解析 LLM 输出的 JSON。

    处理:
    - markdown fence (```json ... ```)
    - 尾逗号 (trailing comma)
    - 多余的前后文本

    Args:
        text: LLM 原始输出文本。

    Returns:
        解析后的字典; 失败返回 ``{"todos": []}``。
    """
    text = text.strip()
    # 去除 markdown fence
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    # 提取第一个 {...} 块
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return {"todos": []}
    chunk = text[start : end + 1]
    try:
        result: dict[str, Any] = json.loads(chunk)
        return result
    except json.JSONDecodeError:
        pass
    # 尝试修复尾逗号
    chunk_fixed = re.sub(r",\s*}", "}", chunk)
    chunk_fixed = re.sub(r",\s*]", "]", chunk_fixed)
    try:
        result2: dict[str, Any] = json.loads(chunk_fixed)
        return result2
    except json.JSONDecodeError:
        return {"todos": []}


# ---------------------------------------------------------------------------
# 待办候选项 (LLM 输出 -> 应用层模型)
# ---------------------------------------------------------------------------


def extract_todo_candidates(
    llm_result: dict[str, Any],
    min_title_length: int = 3,
) -> list[dict[str, Any]]:
    """从 LLM JSON 结果提取有效的待办候选项。

    Args:
        llm_result: :func:`parse_llm_json` 的输出。
        min_title_length: title 最小长度 (过短的不算)。

    Returns:
        候选项字典列表, 每个含 title/detail/priority/due_hint。
    """
    todos_raw = llm_result.get("todos", [])
    if not isinstance(todos_raw, list):
        return []

    out: list[dict[str, Any]] = []
    for t in todos_raw:
        if not isinstance(t, dict):
            continue
        title = str(t.get("title", "")).strip()
        if not title or len(title) < min_title_length:
            continue
        # priority 归一化到 1-3
        priority = t.get("priority", 3)
        try:
            priority = max(1, min(3, int(priority)))
        except (TypeError, ValueError):
            priority = 3
        out.append(
            {
                "title": title,
                "detail": str(t.get("detail", "")),
                "priority": priority,
                "due_hint": str(t.get("due_hint", "")),
            }
        )
    return out


__all__ = [
    "SYSTEM_PROMPT",
    "SYSTEM_PROMPT_EN",
    "SYSTEM_PROMPT_ZH",
    "build_user_prompt",
    "extract_todo_candidates",
    "get_system_prompt",
    "parse_llm_json",
]
