"""规则兜底提取的纯正则与函数 (从 analyzer.py 拆出)。

这些是 LLM 不可用 / 置信度不足时的"规则层"待办识别。

v3 改进 (基于真实场景测试):
- **放宽私聊门槛**: 私聊里动作词命中即可 (不再强制要截止词)。真实微信里
  "记得打卡""别忘了带钥匙""帮忙转发一下" 这些无截止的动作请求非常多。
- **@所有人 = @我**: 群聊里 @all / @所有人 / @全体成员 视为定向请求, 与 @我
  同等对待 (都指向我)。
- **扩充强定向词**: 加入"看一下/帮忙/催/提醒/转发" 等高频请求动词。
- **扩充否定/闲聊过滤**: 加入"分享/转发文章/撤回/红包/点赞/投票" 等噪声,
  防止放宽门槛后误报。
- **长度阈值放宽到 200**: 真实待办可能稍长 (含上下文)。

所有函数都是纯函数, 可独立单测 (见 test_analyzer_rules.py)。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------------------
# 正则常量 (LLM 不可用时的规则兜底)
# ---------------------------------------------------------------------------

FALLBACK_ACTION_RE = re.compile(
    r"(请|麻烦|记得|需要|务必|帮我|帮忙|安排|提交|上交|交一下|交|完成|处理|确认|回复|发送|发我|发给我|"
    r"上传|报名|缴费|开会|开个会|会议|准备|整理|更新|同步|交一下|看一下|看下|"
    r"合并|修改|检查|审核|审批|归还|领取|转发|打卡|签到|签字|打印|带上|负责|写个|写一份|"
    r"催|提醒|带|取|领|签|"
    r"submit|send|reply|confirm|finish|complete|review|merge|remind|upload|check|update|approve)",
    re.IGNORECASE,
)
FALLBACK_DUE_RE = re.compile(
    r"(今天|今晚|明天|明晚|后天|大后天|本周|这周|下周|下个月|下月|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]|礼拜[一二三四五六日天]|"
    r"月底|年底|周末|截止|ddl|必须|前|之前|以内|之内|"
    r"\d{1,2}\s*[月/\-\.]\s*\d{1,2}\s*[日号]?|"
    r"\d{1,2}\s*[:：点]\s*\d{0,2}|before|by\s+\w+|due|eod|today|tonight|tomorrow)",
    re.IGNORECASE,
)
FALLBACK_NEGATIVE_RE = re.compile(
    r"(不用|无需|不需要|不要|取消|忽略|已完成|已经处理|收到|好的|ok|OK|"
    r"有人知道|谁知道|有人了解|有人有|请问.{0,8}(吗|么|\?)|"
    r"什么.{0,12}(吗|么|\?)|有没有.{0,8}(吗|么|\?)|"
    r"别\s*(?:做|发|发送|交|提交|处理|确认|回复|上传|报名|缴费|开会|准备|"
    r"整理|更新|同步|管|弄|改|催|提醒|安排|去|去了|再|了)|"
    r"撤回了一条消息|撤回了|红包|点赞|投票|分享|已读|已收到|已发)"
)
FALLBACK_NEGATIVE_EXCEPTION_RE = re.compile(r"(不要忘|别忘|别忘了|别忘记|请勿忘|记得别忘)")
FALLBACK_STRONG_DIRECT_RE = re.compile(
    r"(发给我|发我|给我看|回复我|确认一下|处理一下|看一下|看下|帮我看|"
    r"贴给我|贴我|帮我看下|帮忙看|整理一下|整理下|审核一下|审核完|审批|检查完|检查一下|"
    r"把.{0,24}(合同|报告|材料|文件|表|报名表|论文|设计稿|报销).{0,12}(发|发送|交|提交|给我|贴)|"
    r"把.{0,20}(PR|代码|分支).{0,8}(合并|merge)|"
    r"写个.{0,12}(文档|方案|总结|复盘|说明)|"
    r"你.{0,8}(帮|帮忙|看一下|看下|确认|回复|处理|整理|检查|负责)|"
    r"(归还|领取|上传|下载|打印|签字|报名|缴费|打卡|签到|同步|合并|修改|更新)|"
    r"send\s+me|send\s+the|please\s+submit|please\s+send|could\s+you)",
    re.IGNORECASE,
)
FALLBACK_URGENT_DUE_RE = re.compile(
    r"(今天|今晚|明天|明晚|上午|下午|晚上|\d{1,2}\s*[:：点]|today|tonight|tomorrow|eod|by\s+tomorrow)",
    re.IGNORECASE,
)
# 群聊里被 @ (中文 @我/@昵称 / 英文 @me) 或 @所有人 视为强定向请求, 等同私聊。
AT_ME_RE = re.compile(r"@\s*(?:我|me)\b", re.IGNORECASE)
# @所有人 / @all / @全体成员 (群聊里指向所有人 = 也指向我)
AT_ALL_RE = re.compile(r"@\s*(?:所有人|全体成员|all)\b", re.IGNORECASE)
# 紧急词: 出现即默认高优先级 (与截止时间无关, 如 "尽快把报销单贴给我")。
FALLBACK_URGENT_WORDS_RE = re.compile(
    r"(尽快|赶紧|快点|快|马上|立刻|立即|加急|紧急|急|催|urgent|asap|immediately)",
    re.IGNORECASE,
)
# 明确的指令性祈使句开头 (即使无截止词也该是待办)
# 注意: 不含"能不能/可以/你先/你来" 这类反问/商量语气 (容易误判闲聊)
FALLBACK_IMPERATIVE_RE = re.compile(r"^(请|麻烦|记得|别忘了|务必|帮我|帮忙)")


# ---------------------------------------------------------------------------
# 纯函数 (原 Analyzer 的 @staticmethod)
# ---------------------------------------------------------------------------


def looks_like_rule_todo(text: str, *, is_group: bool = False) -> bool:
    """规则层判断: 这段文本像不像一个待办。

    v3 判定逻辑 (分层, 避免一刀切):
    1. 否定词命中 (且无例外) → 不是待办
    2. **强信号直接命中**: @我/@所有人 + 动作词 → 是待办 (无论有无截止)
    3. **动作词 + 截止词** → 是待办 (经典组合)
    4. **私聊里动作词 + 强定向词** → 是待办 (即使无截止, 如"把文件发我")
    5. **私聊里祈使句开头 + 动作词** → 是待办 ("请/记得/别忘了" 开头)
    6. 群聊无 @ 时保持保守 (避免把面向所有人的闲聊提成待办)

    Args:
        text: 消息文本。
        is_group: 是否群聊。

    Returns:
        是否像待办。
    """
    if not text or len(text) > 200:
        return False

    # 否定词优先 (即使有动作词也排除)
    if FALLBACK_NEGATIVE_RE.search(text) and not FALLBACK_NEGATIVE_EXCEPTION_RE.search(text):
        return False

    # 反问/商量语气过滤: "你能...吗""可以...吗""能不能...""帮我问一下吗"
    # 这类通常不是严肃待办, 而是闲聊/试探
    if _is_rhetorical_question(text):
        return False

    has_action = bool(FALLBACK_ACTION_RE.search(text))
    has_due = bool(FALLBACK_DUE_RE.search(text))
    has_strong = bool(FALLBACK_STRONG_DIRECT_RE.search(text))
    has_imperative = bool(FALLBACK_IMPERATIVE_RE.search(text))

    # 群聊里被 @ (中文 @我 / 英文 @me) 或 @所有人 都算定向到我
    at_me = bool(AT_ME_RE.search(text))
    at_all = bool(AT_ALL_RE.search(text))
    targeted = bool(not is_group or at_me or at_all)

    # 规则 2: @我/@所有人 + 动作词 → 强信号, 直接命中
    if (at_me or at_all) and has_action:
        return True

    # 规则 2.5: 紧急催促词 + 动作词/动作暗示 → 直接命中
    # ("快点交" "赶紧回复" "尽快发我" 这类, 即使单字动词也要抓)
    has_urgent = bool(FALLBACK_URGENT_WORDS_RE.search(text))
    if has_urgent and (has_action or _has_verb_after_urgent(text)):
        return True

    # 规则 3: 动作词 + 截止词 → 经典待办组合
    if has_action and has_due:
        return True

    # 规则 4: 定向 + 动作词 + 强定向词 (如 "把文件发我")
    if targeted and has_action and has_strong:
        return True

    # 规则 5: 私聊里祈使句开头 + 动作词 ("请...""记得...""别忘了...")
    return bool(not is_group and has_imperative and has_action)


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


def _is_rhetorical_question(text: str) -> bool:
    """判断是否为反问/商量语气 (通常不是严肃待办)。

    匹配 "你能...吗" / "可以...吗" / "能不能..." / "能不能帮我..." 这类试探性问句。
    但保留"能不能快点"(催促, 是待办) 这种纯命令式反问。
    """
    # 以"你能/可以/能不能/能不能帮我"开头 + 以"吗/么/?"结尾 → 商量语气
    if not re.search(
        r"^(你能|你可以|能不能|可不可以|能不能帮我|能帮我).{0,20}(吗|么|\?|？)$", text
    ):
        return False
    # 但 "能不能快点/赶紧/尽快" 这种催促是命令, 不是商量
    return not bool(re.search(r"(快点|赶紧|尽快|马上|立刻)", text))


# 紧急词后常跟的单字动词 (快点交 / 赶紧回 / 尽快发 / 马上做)
_URGENT_VERB_RE = re.compile(
    r"(快点|赶紧|尽快|马上|立刻|立即|加急).{0,4}(交|回|发|做|弄|搞|办|给|贴|报|传|改|定|签|送|拿|走|来|去|完|给)"
)


def _has_verb_after_urgent(text: str) -> bool:
    """紧急词后是否跟了动词 (即使单字, 如"快点交"的"交")。"""
    return bool(_URGENT_VERB_RE.search(text))


def fallback_title(text: str) -> str:
    """从消息文本生成待办标题 (清洗 @ / 客套词 / 截断)。"""
    cleaned = re.sub(r"@\S+", "", text)
    cleaned = re.sub(r"^(请|麻烦|记得|大家|各位|同学们|老师们)[，,\s]*", "", cleaned)
    cleaned = re.split(r"[。！？!?；;\n]", cleaned, maxsplit=1)[0].strip()
    cleaned = re.sub(r"开个会", "开会", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    # v4: 过 title_norm 做最终归一化 (去客套/抽核心动作/截断/指纹友好)
    from silo.llm.title_norm import canonicalize_title

    return canonicalize_title(cleaned) or cleaned


def fallback_due_at(text: str, due_hint: str = "") -> float | None:
    """从文本/due_hint 解析出 due_at 时间戳。

    优先用已有的 due_hint (已抽出); 没有则从 text 全量尝试解析。
    解析失败返回 None (调用方保留 due_hint 字符串, 卡片回退显示)。
    """
    from silo.llm.due_parser import parse_due_hint

    target = due_hint or text
    if not target:
        return None
    due_at, _ = parse_due_hint(target)
    return due_at


__all__ = [
    "AT_ALL_RE",
    "AT_ME_RE",
    "FALLBACK_ACTION_RE",
    "FALLBACK_DUE_RE",
    "FALLBACK_IMPERATIVE_RE",
    "FALLBACK_NEGATIVE_EXCEPTION_RE",
    "FALLBACK_NEGATIVE_RE",
    "FALLBACK_STRONG_DIRECT_RE",
    "FALLBACK_URGENT_DUE_RE",
    "FALLBACK_URGENT_WORDS_RE",
    "fallback_due_at",
    "fallback_due_hint",
    "fallback_priority",
    "fallback_title",
    "looks_like_rule_todo",
]
