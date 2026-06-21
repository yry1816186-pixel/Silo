"""规则兜底提取的纯正则与函数 (从 analyzer.py 拆出)。

这些是 LLM 不可用 / 置信度不足时的"规则层"待办识别:
- 动作词 (请/麻烦/提交/...)
- 截止时间词 (今天/明天/下周五/...)
- 否定词 (不用/别做/...) 及其例外 (别忘了)
- 强定向请求 (发给我/贴给我)
- 紧急词 (尽快/马上)
- @我 检测

拆出来的目的: analyzer.py 原本 909 行, 规则常量 + 兜底函数占了 ~150 行且完全
独立 (无 self 依赖), 单独成模块后 analyzer.py 专注 LLM 编排逻辑。

这里所有函数都是纯函数, 可独立单测 (见 test_analyzer_rules.py)。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 正则常量 (LLM 不可用时的规则兜底)
# ---------------------------------------------------------------------------

FALLBACK_ACTION_RE = re.compile(
    r"(请|麻烦|记得|需要|务必|帮我|安排|提交|完成|处理|确认|回复|发送|发我|发给我|"
    r"上传|报名|缴费|开会|准备|整理|更新|同步|交一下|"
    r"交(报告|作业|材料|表|报名表|论文|文件|房租|房租|稿)|"
    r"开个会|开会|会议|合并|写个|写一份|贴给我|贴我|"
    r"submit|send|reply|confirm|finish|complete|review|merge)",
    re.IGNORECASE,
)
FALLBACK_DUE_RE = re.compile(
    r"(今天|今晚|明天|明晚|后天|大后天|本周|这周|下周|下个月|下月|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]|礼拜[一二三四五六日天]|"
    r"月底|年底|周末|截止|ddl|"
    r"\d{1,2}\s*[月/\-\.]\s*\d{1,2}\s*[日号]?|"
    r"\d{1,2}\s*[:：点]\s*\d{0,2}|before|by\s+\w+|due|eod)",
    re.IGNORECASE,
)
FALLBACK_NEGATIVE_RE = re.compile(
    r"(不用|无需|不需要|不要|取消|忽略|已完成|已经处理|收到|好的|ok|OK|"
    r"有人知道|谁知道|有人了解|有人有|请问.{0,8}(吗|么|\?)|"
    r"什么.{0,12}(吗|么|\?)|有没有.{0,8}(吗|么|\?)|"
    r"别\s*(?:做|发|发送|交|提交|处理|确认|回复|上传|报名|缴费|开会|准备|"
    r"整理|更新|同步|管|弄|改|催|提醒|安排|去|去了|再|了))"
)
FALLBACK_NEGATIVE_EXCEPTION_RE = re.compile(r"(不要忘|别忘|别忘了|别忘记|请勿忘)")
FALLBACK_STRONG_DIRECT_RE = re.compile(
    r"(发给我|发我|给我看|回复我|确认一下|处理一下|看一下|贴给我|贴我|"
    r"把.{0,24}(合同|报告|材料|文件|表|报名表|论文|设计稿|报销).{0,12}(发|发送|交|提交|给我|贴)|"
    r"把.{0,20}(PR|代码|分支).{0,8}(合并|merge)|"
    r"写个.{0,12}(文档|方案|总结|复盘|说明)|"
    r"send\s+me|send\s+the|please\s+submit|please\s+send|can\s+you\s+\w+|could\s+you)",
    re.IGNORECASE,
)
FALLBACK_URGENT_DUE_RE = re.compile(
    r"(今天|今晚|明天|明晚|上午|下午|晚上|\d{1,2}\s*[:：点]|today|tonight|tomorrow|eod|by\s+tomorrow)",
    re.IGNORECASE,
)
# 群聊里被 @ (中文 @我/@昵称 / 英文 @me) 视为强定向请求, 等同私聊。
AT_ME_RE = re.compile(r"@\s*(?:我|me)\b", re.IGNORECASE)
# 紧急词: 出现即默认高优先级 (与截止时间无关, 如 "尽快把报销单贴给我")。
FALLBACK_URGENT_WORDS_RE = re.compile(
    r"(尽快|马上|立刻|立即|加急|紧急|急|urgent|asap|immediately)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# 纯函数 (原 Analyzer 的 @staticmethod)
# ---------------------------------------------------------------------------


def looks_like_rule_todo(text: str, *, is_group: bool = False) -> bool:
    """规则层判断: 这段文本像不像一个待办。

    判定逻辑:
    1. 否定词命中 (且无例外) → 不是待办
    2. 动作词 + 截止时间 → 是待办
    3. 群聊里被 @ + 动作词 + 强定向词 → 是待办 (无截止也保留)
    """
    if not text or len(text) > 180:
        return False
    if FALLBACK_NEGATIVE_RE.search(text) and not FALLBACK_NEGATIVE_EXCEPTION_RE.search(text):
        return False
    if FALLBACK_ACTION_RE.search(text) and FALLBACK_DUE_RE.search(text):
        return True
    # 群聊里被 @ (中文 @我 / 英文 @me) 等同于私聊的强定向请求: 即使没有
    # 显式截止时间也应保留。无 @ 的群聊保持保守, 避免把面向所有人的闲聊提成待办。
    targeted = bool(not is_group or AT_ME_RE.search(text))
    return targeted and bool(
        FALLBACK_ACTION_RE.search(text) and FALLBACK_STRONG_DIRECT_RE.search(text)
    )


def fallback_priority(score: float, due_hint: str, *, text: str = "") -> int:
    """规则兜底优先级: 紧急词 / 明确当天-明天-具体时点 / 高分 默认高优先级。"""
    if (
        score >= 75
        or FALLBACK_URGENT_DUE_RE.search(due_hint)
        or (text and FALLBACK_URGENT_WORDS_RE.search(text))
    ):
        return 1
    return 2


def fallback_due_hint(text: str) -> str:
    """从文本里抽出截止时间提示 (最多 2 个, 空格连接)。"""
    matches = [m.group(0).strip() for m in FALLBACK_DUE_RE.finditer(text) if m.group(0).strip()]
    return " ".join(matches[:2])


def fallback_title(text: str) -> str:
    """从消息文本生成待办标题 (清洗 @ / 客套词 / 截断)。"""
    cleaned = re.sub(r"@\S+", "", text)
    cleaned = re.sub(r"^(请|麻烦|记得|大家|各位|同学们|老师们)[，,\s]*", "", cleaned)
    cleaned = re.split(r"[。！？!?；;\n]", cleaned, maxsplit=1)[0].strip()
    cleaned = re.sub(r"开个会", "开会", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) > 42:
        cleaned = cleaned[:42].rstrip() + "…"
    return cleaned


__all__ = [
    "AT_ME_RE",
    "FALLBACK_ACTION_RE",
    "FALLBACK_DUE_RE",
    "FALLBACK_NEGATIVE_EXCEPTION_RE",
    "FALLBACK_NEGATIVE_RE",
    "FALLBACK_STRONG_DIRECT_RE",
    "FALLBACK_URGENT_DUE_RE",
    "FALLBACK_URGENT_WORDS_RE",
    "fallback_due_hint",
    "fallback_priority",
    "fallback_title",
    "looks_like_rule_todo",
]
