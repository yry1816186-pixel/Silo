"""待办标题归一化 + 指纹生成。

解决的问题:
1. "提交月报" vs "把月报提交了" 现在生成不同 fingerprint → 去重失效。
   归一化后两者都变 "提交月报", 指纹相同。
2. "领导催你赶紧回复" 包含核心动作 "回复", 但当前规则层 fallback_title
   只做简单 re.sub, 抽不出核心动作。
3. "@张三 ..." / "请..." / "麻烦..." 等客套/称呼词污染标题。

规则层与 LLM 层共用, 保证行为一致。
"""
from __future__ import annotations

import hashlib
import re

# 开头客套词 (请/麻烦/记得/别忘了/各位...)
_LEADING_COURTESY_RE = re.compile(
    r"^(请|麻烦|劳驾|记得|别忘了|别忘记|大家|各位|同学们|老师们|亲|dear\s+|烦请|帮忙|拜托)",
    re.IGNORECASE,
)
# 开头主语/介词 (你/您/咱们/把/将/给/让)
_LEADING_SUBJECT_RE = re.compile(r"^(你|您|咱们|咱|把|将|给|让|被|对)们?")
# @ 提及
_AT_MENTION_RE = re.compile(r"@\S+\s*")
# 尾标点
_TRAILING_PUNCT_RE = re.compile(r"[。！？!?;；,，、~]+$")
# 多空白
_MULTI_WS_RE = re.compile(r"\s+")
# 尾部语气词 (了/的/呢/吧...)
_FILLER_TRAILING_RE = re.compile(r"(一下|下吧|吧|呢|啊|呀|哦|哈|呗|啦|噢|唉|了|的|咯|呗)+$")
# 核心动作词词典 (用于 "领导催你赶紧回复" → "回复" 这类抽取)
_CORE_ACTION_RE = re.compile(
    r"(提交|回复|确认|发送|完成|开会|签到|打卡|报名|缴费|上传|下载|"
    r"打印|签字|检查|修改|更新|整理|转发|合并|审批|审核|归还|领取|交|发|贴|报)"
)

# 长度上限 (超过则尝试抽核心动作, 仍长则截断)
_MAX_TITLE_LEN = 30
# 截断保留长度
_TRUNCATE_LEN = 29

# 时间词 (核心动作抽宾语时排除)
_TIME_WORDS = {
    "明天", "今天", "后天", "上午", "下午", "晚上", "之前", "以前",
    "明天上午", "今天下午", "今晚", "明晚",
}


def canonicalize_title(raw: str) -> str:
    """把原始标题归一化为标准形式。

    步骤:
    1. 去 @ 提及
    2. 去开头客套词 (请/麻烦/记得...) — 循环多次 (可能叠加)
    3. 去开头主语 (你/您)
    4. 去尾标点
    5. 折叠空白
    6. 去尾部填充词 (一下/吧/呢)
    7. 若过长, 尝试抽核心动作 + 宾语; 仍长则截断到 30 字 + "…"

    Args:
        raw: 原始标题 (规则层 fallback_title 或 LLM title 字段)。

    Returns:
        归一化标题 (可能为空字符串)。
    """
    if not raw or not raw.strip():
        return ""

    text = raw.strip()

    # 1. 去 @ 提及
    text = _AT_MENTION_RE.sub("", text)
    # 2. 去开头客套词 (可能多个, 循环去)
    for _ in range(3):
        new = _LEADING_COURTESY_RE.sub("", text)
        if new == text:
            break
        text = new
    # 3. 去开头主语
    text = _LEADING_SUBJECT_RE.sub("", text)
    # 4. 去尾标点
    text = _TRAILING_PUNCT_RE.sub("", text)
    # 5. 折叠空白
    text = _MULTI_WS_RE.sub("", text)
    # 6. 去尾部填充词
    text = _FILLER_TRAILING_RE.sub("", text)

    text = text.strip()
    if not text:
        return ""

    # 太长 → 尝试抽核心动作
    if len(text) > _MAX_TITLE_LEN:
        core = _extract_core_action(text)
        if core:
            return core

    # 仍长 → 截断
    if len(text) > _MAX_TITLE_LEN:
        return text[:_TRUNCATE_LEN].rstrip() + "…"

    return text


def _extract_core_action(text: str) -> str:
    """从长文本抽核心动作 + 简短宾语。

    例: "领导催你赶紧回复" → "回复"
        "明天上午十点前把季度报告整理好发给整个团队" → "整理报告" 或 "发送报告"
    """
    m = _CORE_ACTION_RE.search(text)
    if m:
        action = m.group(1)
        # 找动作后的宾语 (2-4 个连续汉字)
        rest = text[m.end():]
        obj_match = re.match(r"[^\u4e00-\u9fff]*([\u4e00-\u9fff]{2,4})", rest)
        if obj_match:
            obj = obj_match.group(1)
            # 过滤时间词 + 状态词 ("好"/"完"/"掉")
            if obj not in _TIME_WORDS and not obj.startswith(("好", "完", "掉")):
                return f"{action}{obj}"
        return action
    return ""


# 用于指纹的关键词抽取: 动作词 + 名词 (忽略语序/量词/虚词)
_ACTION_FOR_FP_RE = re.compile(
    r"(提交|回复|确认|发送|完成|开会|签到|打卡|报名|缴费|上传|下载|"
    r"打印|签字|检查|修改|更新|整理|转发|合并|审批|审核|归还|领取)"
)
# 名词 (2-4 字汉字串, 排除时间/状态词)
_NOUN_FOR_FP_RE = re.compile(r"([\u4e00-\u9fff]{2,4})")


def _keywords_for_fingerprint(text: str) -> list[str]:
    """从文本抽关键词 (动作词 + 名词), 排序后用于指纹。

    目的: "提交月报" / "月报提交" / "把月报提交了" 应抽到相同关键词集
    → 相同指纹。语序无关。

    名词抽取策略: 先把已知动作词替换为占位符, 再抽剩余的 2-4 字汉字串,
    避免把 "提交月报" 整体误当成名词。
    """
    actions = sorted(set(_ACTION_FOR_FP_RE.findall(text)))
    # 把动作词从文本里剔除, 剩下的汉字串才是真名词
    masked = _ACTION_FOR_FP_RE.sub(" ", text)
    # 抽剩余 2-4 字汉字串
    nouns_raw = _NOUN_FOR_FP_RE.findall(masked)
    # 过滤时间词 + 状态词
    bad = _TIME_WORDS | {"好", "完", "掉", "们"}
    nouns = sorted({n for n in nouns_raw if n not in bad and len(n) >= 2})
    # 合并 (动作优先, 名词次之)
    return actions + nouns


def title_fingerprint(raw: str) -> str:
    """生成归一化标题的指纹 (sha1 前 32 位)。

    指纹基于**关键词集合** (动作词 + 名词), 排序后哈希, 因此:
    - "提交月报" / "月报提交" → 关键词 {"提交", "月报"} → 相同指纹
    - "把月报提交了" → 同样抽到 {"提交", "月报"} → 相同指纹

    用于去重: Repository 已存在的 todo 用相同指纹, 新候选被丢弃。
    """
    canon = canonicalize_title(raw)
    # 关键词策略: 跨语序稳定
    keywords = _keywords_for_fingerprint(canon or raw)
    if keywords:
        key = "|".join(keywords)
    else:
        # 无关键词 (如纯英文/数字), 退化为归一化文本
        punct = "，。！？、；：''（）()【】[]{}.,!?;:'\"`~@#"
        key = "".join(c for c in (canon or raw) if c not in punct).lower()
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:32]


__all__ = ["canonicalize_title", "title_fingerprint"]
