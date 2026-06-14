"""重要度评分系统 (复用自原项目 ``importance.py``, 算法逐字保留)。

核心思想: 不是所有消息都值得分析。通过评分过滤掉噪声,
只把真正可能包含待办的消息喂给 LLM, 大幅减少误判。

两层评分:
    1. 会话权重 (``chat_weights`` 表): 0-100, 可被反馈学习调整
    2. 消息分 (实时计算): 基于内容特征 (是否@我/截止时间/广告等)

门槛:
    - 会话权重 < :data:`CHAT_ANALYZE_THRESHOLD` → 整个会话跳过
    - 消息分 < :data:`MSG_ANALYZE_THRESHOLD` → 不喂给 LLM

改动 (相对原项目):
- 接收 :class:`silo.datasources.base.RawMessage` 而非旧 ``Message``
- 门槛阈值参数化 (从 :class:`AnalysisConfig` 读), 不再硬编码
- 仍保持纯函数 + 无副作用, 便于测试
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from silo.core.repository import Repository
from silo.datasources.base import RawMessage

# ---------------------------------------------------------------------------
# 门槛 (默认值, 可被 AnalysisConfig 覆盖)
# ---------------------------------------------------------------------------

CHAT_ANALYZE_THRESHOLD = 10.0  # 会话权重低于此值, 不分析
MSG_ANALYZE_THRESHOLD = 25  # 消息分低于此值, 不进 LLM

# ---------------------------------------------------------------------------
# 信号模式 (与原项目完全一致)
# ---------------------------------------------------------------------------

# @提及当前用户 (最可靠的"与我相关"信号)
AT_MENTION_RE = re.compile(r"@(?:[A-Za-z\u4e00-\u9fa5][\w\u4e00-\u9fa5]{0,20})")

# 老师/领导/权威角色 (从发送者名判断)
AUTHORITY_RE = re.compile(
    r"老师|导员|辅导员|教授|主任|院长|书记|班长|组长|经理|老板|教练|师父|师傅"
)

# 截止时间关键词
DEADLINE_RE = re.compile(
    r"(今天|明天|后天|本周|下周|这周|周五|周一|周二|周三|周四|周六|周日|"
    r"月底|年底|\d{1,2}月\d{1,2}日|\d{1,2}号|截止|deadline|最后期限|"
    r"上午|下午|晚上|\d{1,2}点|\d{1,2}:\d{2})"
)

# 动作关键词 (需要"我"去做某事)
ACTION_RE = re.compile(
    r"(提交|上交|交一下|发给|发送|回复|确认|完成|做准备|准备|带上|填写|填一下|"
    r"报名|注册|上传|下载|打印|签字|签一下|检查|修改|更新|联系我|通知大家|"
    r"记得去|别忘了|赶紧去|尽快)"
)

# 负信号: 明显不是待办的内容
AD_RE = re.compile(
    r"(狂欢|促销|优惠|折扣|秒杀|抢购|福利|红包|抽奖|免费领|点击链接|关注公众号|扫码)"
)
FRAGMENT_RE = re.compile(
    r"^(好[的啊]?|嗯+|行|收到|知道[了啦]?|明白|了解|ok|OK|好|是的|对|嗯嗯|哈哈|"
    r"66+|牛|厉害|👍|✅|🙏)\s*[！!。~]*$"
)
LINK_ONLY_RE = re.compile(r"^https?://\S+$|^[\w\.\-]+\.(com|cn|org|net)\S*$", re.IGNORECASE)
SYSTEM_MSG_RE = re.compile(r"^(你已添加|以上是打招呼|撤回了一条|拍了拍|开启了朋友验证)")

# 表情包/图片占位
EMOJI_ONLY_RE = re.compile(r"^(\[表情\]|\[图片\]|\[语音\]|\[视频\]|\[动画表情\])\s*$")


def _normalize_text(text: str) -> str:
    """归一化文本用于模式匹配。"""
    return re.sub(r"\s+", "", text.lower().strip())


def score_message(
    text: str,
    sender_display: str,
    is_group: bool,
    self_username: str,
    self_display: str = "me",
    chat_weight: float = 50.0,
    dismiss_patterns: set[str] | None = None,
) -> float:
    """给单条消息打分 (0-100)。

    Args:
        text: 消息文本
        sender_display: 发送者显示名
        is_group: 是否群聊
        self_username: 当前用户 wxid (用于判断 @我)
        self_display: 当前用户显示名
        chat_weight: 会话权重 (基础分)
        dismiss_patterns: 被忽略过的文本模式 (反馈学习)

    Returns:
        0-100 的分数, 越高越值得分析。
    """
    if not text:
        return 0.0
    text_stripped = text.strip()
    if not text_stripped:
        return 0.0

    # === 强负信号 (直接 0 分) ===
    if FRAGMENT_RE.match(text_stripped):
        return 0.0
    if SYSTEM_MSG_RE.match(text_stripped):
        return 0.0
    if EMOJI_ONLY_RE.match(text_stripped):
        return 0.0
    if AD_RE.search(text_stripped) and len(text_stripped) < 80:
        return 0.0
    # 自己发的消息不分析
    if sender_display == self_display or sender_display == "me":
        return 0.0
    # 太短 (1-2 字, 基本是噪声)
    if len(text_stripped) <= 2:
        return 0.0

    score = 0.0

    # === 会话基础分 (乘以 0.3 作为基础) ===
    score += chat_weight * 0.3

    # === 正信号 ===
    # @我 (群聊里最可靠的信号)
    if is_group and self_username:
        at_matches = AT_MENTION_RE.findall(text_stripped)
        for at_target in at_matches:
            target = at_target[1:]  # 去掉 @
            if (
                self_username in target
                or target in self_username
                or (
                    self_display
                    and self_display != "me"
                    and (self_display in target or target in self_display)
                )
            ):
                score += 40
                break

    # 老师/领导发的
    if AUTHORITY_RE.search(sender_display):
        score += 25

    # 含截止时间
    if DEADLINE_RE.search(text_stripped):
        score += 20

    # 含动作动词
    if ACTION_RE.search(text_stripped):
        score += 10

    # 含问号 (需要回复)
    if "？" in text_stripped or "?" in text_stripped:
        score += 8

    # === 负信号 ===
    # 纯链接
    if LINK_ONLY_RE.match(text_stripped):
        score -= 40
    # 广告 (长文本含广告词)
    if AD_RE.search(text_stripped):
        score -= 30
    # 被反馈忽略过的模式
    norm = _normalize_text(text_stripped)
    if dismiss_patterns:
        for pat in dismiss_patterns:
            if pat and pat in norm:
                score -= 35
                break
    # 太长 (可能是转发文章, 不是待办)
    if len(text_stripped) > 400:
        score -= 15

    return max(0.0, min(100.0, score))


def should_analyze_chat(
    username: str, is_group: bool, repo: Repository, threshold: float = CHAT_ANALYZE_THRESHOLD
) -> tuple[bool, float]:
    """判断会话是否值得分析。

    Args:
        username: 会话 wxid
        is_group: 是否群聊
        repo: 持久层
        threshold: 门槛 (默认 :data:`CHAT_ANALYZE_THRESHOLD`)

    Returns:
        (是否分析, 会话权重)
    """
    weight = repo.get_chat_weight(username)
    if weight < threshold:
        return False, weight
    return True, weight


def filter_messages(
    messages: Sequence[RawMessage],
    is_group: bool,
    self_username: str,
    chat_weight: float,
    repo: Repository,
    source_wxid: str,
    msg_threshold: float = MSG_ANALYZE_THRESHOLD,
) -> list[tuple[RawMessage, float]]:
    """过滤消息, 只保留值得分析的。

    Args:
        messages: :class:`RawMessage` 列表
        is_group: 是否群聊
        self_username: 当前用户 wxid
        chat_weight: 会话权重
        repo: 持久层
        source_wxid: 会话 wxid (用于查反馈规则)
        msg_threshold: 消息分门槛 (默认 :data:`MSG_ANALYZE_THRESHOLD`)

    Returns:
        ``(message, score)`` 元组列表, 只含通过门槛的消息。
    """
    dismiss_patterns = repo.get_dismiss_patterns(source_wxid)
    self_display = "me"  # 数据源层已把自己的 sender_display 设为 "me"

    kept: list[tuple[RawMessage, float]] = []
    for m in messages:
        # 只评分文本和文件消息
        if m.msg_type.value not in {"text", "file", "link"}:
            continue
        score = score_message(
            text=m.text or "",
            sender_display=m.sender_display or "",
            is_group=is_group,
            self_username=self_username,
            self_display=self_display,
            chat_weight=chat_weight,
            dismiss_patterns=dismiss_patterns,
        )
        if score >= msg_threshold:
            kept.append((m, score))

    return kept


__all__ = [
    "ACTION_RE",
    "AD_RE",
    "AT_MENTION_RE",
    "AUTHORITY_RE",
    "CHAT_ANALYZE_THRESHOLD",
    "DEADLINE_RE",
    "EMOJI_ONLY_RE",
    "FRAGMENT_RE",
    "LINK_ONLY_RE",
    "MSG_ANALYZE_THRESHOLD",
    "SYSTEM_MSG_RE",
    "filter_messages",
    "score_message",
    "should_analyze_chat",
]
