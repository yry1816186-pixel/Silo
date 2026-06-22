"""重要度评分系统 (R1 重做)。

核心思想: 不是所有消息都值得分析。通过评分过滤掉噪声,
只把真正可能包含待办的消息喂给 LLM, 大幅减少误判。

两层评分:
    1. 会话权重 (``chat_weights`` 表): 0-100, 可被反馈学习调整
    2. 消息分 (实时计算): 基于内容特征 (是否@我/截止时间/广告等)

v2 改进:
    - 所有阈值与信号权重抽到 :class:`ScoringConfig`, 可从配置文件覆盖
    - **修复 @me 子串匹配 bug**: v1 用 ``self_username in target`` 导致
      用户名 "Li" 误匹配 "@Lily"; v2 改为精确等值 + 规范化后等值比较
    - **修复 dismiss pattern 子串匹配 bug**: v1 用 ``pat in norm`` 导致
      "提交报告" 误杀 "请勿提交报告"; v2 改为 token 重叠率 >= 0.6 才命中
    - 正则模式按语言切换 (中文 / 英文), 不再写死中文
    - 仍然纯函数 + 无副作用, 便于测试
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from silo.core.message_types import RawMessage  # v4: 解 core→datasources 分层泄漏
from silo.core.repository import Repository
from silo.core.scoring_config import ScoringConfig

# ---------------------------------------------------------------------------
# 向后兼容: 保留模块级阈值常量 (老代码可能 import)
# ---------------------------------------------------------------------------

CHAT_ANALYZE_THRESHOLD = 10.0  # 会话权重低于此值, 不分析
MSG_ANALYZE_THRESHOLD = 25  # 消息分低于此值, 不进 LLM


def _normalize_id(s: str) -> str:
    """规范化标识符用于精确比较。

    去空白、小写、NFKC 归一化 (全角→半角)。
    用于 @me 与 dismiss pattern 匹配, 避免 "Li" 子串误匹配 "@Lily"。
    """
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", s).strip().lower()
    # 去掉所有空白 (处理 "John Smith" / "张 三" 这类名字)
    return re.sub(r"\s+", "", s)


def _is_at_me(
    text: str,
    *,
    self_username: str,
    self_display: str,
    at_pattern: re.Pattern[str],
) -> bool:
    """判断消息文本里是否 @ 了当前用户。

    v2 修复: v1 用 ``self_username in target`` (子串匹配) 导致用户名 "Li"
    会误匹配 "@Lily" / "@Oliver" 等, 产生大量假正。

    v2 改为: 规范化后的精确等值比较 (允许全角/大小写/空白差异)。
    """
    if not self_username and not self_display:
        return False

    targets = at_pattern.findall(text)
    if not targets:
        return False

    norm_user = _normalize_id(self_username)
    # "me" 是默认占位, 不能用作匹配依据 (否则会匹配到所有 @me 字面量)
    norm_disp = _normalize_id(self_display) if self_display and self_display != "me" else ""

    for tgt in targets:
        # findall 可能返回组元组或字符串, 统一取第一个组或整体
        if isinstance(tgt, tuple):
            tgt = tgt[0] if tgt else ""  # noqa: PLW2901
        # 去掉开头的 @
        if tgt.startswith("@"):
            tgt = tgt[1:]  # noqa: PLW2901
        norm_tgt = _normalize_id(tgt)
        if not norm_tgt:
            continue
        # 精确等值比较 (修子串 bug)
        if norm_user and norm_tgt == norm_user:
            return True
        if norm_disp and norm_tgt == norm_disp:
            return True
        # 仅当显示名足够长 (>=3 字符) 才允许包含匹配, 避免 "Li" 匹配 "Lily"
        if norm_disp and len(norm_disp) >= 3 and (norm_disp in norm_tgt or norm_tgt in norm_disp):
            return True

    return False


def _tokenize(s: str) -> set[str]:
    """粗分词: 按非字母数字汉字字符切分, 用于 dismiss pattern 重叠匹配。

    中文按 2-3 字滑窗, 英文按单词。
    """
    if not s:
        return set()
    # 英文单词
    en_tokens = {w.lower() for w in re.findall(r"[A-Za-z]{2,}", s) if len(w) >= 2}
    # 中文 2-3 字滑窗 (粗粒度)
    cn_chars = re.findall(r"[\u4e00-\u9fff]", s)
    cn_tokens: set[str] = set()
    for n in (2, 3):
        for i in range(len(cn_chars) - n + 1):
            cn_tokens.add("".join(cn_chars[i : i + n]))
    return en_tokens | cn_tokens


def _matches_dismiss_pattern(text: str, dismiss_patterns: set[str]) -> tuple[bool, float]:
    """判断文本是否匹配被忽略过的模式 (token 重叠法 + 否定检测)。

    v2 修复: v1 用 ``pat in norm`` 子串匹配导致 "提交报告" 误杀 "请勿提交报告"。
    v2 双重保护:
        1. token 重叠率 >= 0.6 才命中
        2. 若文本以**否定标记**开头或紧邻 pattern 起始处, 不命中
           (处理 "请勿X" / "不要X" / "别X" / "无需X" 等语义翻转)

    Returns:
        (是否命中, 重叠率)
    """
    if not dismiss_patterns:
        return False, 0.0

    norm_text = _normalize_id(text)
    if not norm_text:
        return False, 0.0

    # 否定标记 (中文常见) — 出现在文本开头表示语义翻转
    negation_prefixes = ("请勿", "不要", "不用", "无需", "别", "严禁", "禁止", "切忌", "万万不")

    text_tokens = _tokenize(text)

    best_overlap = 0.0
    for pat in dismiss_patterns:
        if not pat:
            continue
        norm_pat = _normalize_id(pat)
        # 否定检测: 若 pattern 出现在文本中且前面紧跟否定词 → 跳过
        if norm_pat and norm_pat in norm_text:
            idx = norm_text.find(norm_pat)
            prefix = norm_text[:idx]
            if any(neg in prefix for neg in negation_prefixes):
                continue  # 语义翻转, 不命中
        pat_tokens = _tokenize(pat)
        if not pat_tokens:
            if norm_pat and norm_pat == norm_text[: len(norm_pat)]:
                return True, 1.0
            continue
        overlap = len(text_tokens & pat_tokens) / len(pat_tokens)
        best_overlap = max(best_overlap, overlap)
    return best_overlap >= 0.6, best_overlap


def score_message(
    text: str,
    sender_display: str,
    is_group: bool,
    self_username: str,
    self_display: str = "me",
    chat_weight: float = 50.0,
    dismiss_patterns: set[str] | None = None,
    sender_trust: float = 1.0,
    *,
    config: ScoringConfig | None = None,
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
        config: 评分配置 (None 用默认中文配置)

    Returns:
        0-100 的分数, 越高越值得分析。
    """
    if not text:
        return 0.0
    cfg = config or ScoringConfig.for_language("zh-CN")
    patterns = cfg.patterns
    text_stripped = text.strip()
    if not text_stripped:
        return 0.0

    # === 强负信号 (直接 0 分) ===
    if patterns.fragment.match(text_stripped):
        return 0.0
    if patterns.system_msg.match(text_stripped):
        return 0.0
    if patterns.emoji_only.match(text_stripped):
        return 0.0
    if patterns.ad.search(text_stripped) and len(text_stripped) < cfg.ad_short_threshold:
        return 0.0
    # 自己发的消息不分析 (精确比较, 避免误判)
    norm_sender = _normalize_id(sender_display)
    if norm_sender and norm_sender in {_normalize_id(self_display), "me"}:
        return 0.0
    # 太短 (基本是噪声)
    if len(text_stripped) <= cfg.min_text_length:
        return 0.0

    score = 0.0

    # === 会话基础分 ===
    score += chat_weight * cfg.chat_weight_factor

    # === 正信号 ===
    # @我 (精确匹配, 修子串 bug)
    if (
        is_group
        and (self_username or self_display)
        and _is_at_me(
            text_stripped,
            self_username=self_username,
            self_display=self_display,
            at_pattern=patterns.at_mention,
        )
    ):
        score += cfg.at_mention_bonus

    # 老师/领导发的
    if patterns.authority.search(sender_display):
        score += cfg.authority_bonus

    # 含截止时间
    if patterns.deadline.search(text_stripped):
        score += cfg.deadline_bonus

    # 含动作动词
    if patterns.action.search(text_stripped):
        score += cfg.action_bonus

    # 含问号 (需要回复)
    if "？" in text_stripped or "?" in text_stripped:
        score += cfg.question_bonus

    # === 负信号 ===
    # 纯链接
    if patterns.link_only.match(text_stripped):
        score -= cfg.link_only_penalty
    # 广告 (长文本含广告词)
    if patterns.ad.search(text_stripped):
        score -= cfg.ad_penalty
    # 被反馈忽略过的模式 (token 重叠法, 修子串 bug)
    if dismiss_patterns:
        hit, _ = _matches_dismiss_pattern(text_stripped, dismiss_patterns)
        if hit:
            score -= cfg.dismiss_pattern_penalty
    # 太长 (可能是转发文章)
    if len(text_stripped) > cfg.long_text_threshold:
        score -= cfg.long_text_penalty

    # 发送人可信度衰减: trust < 0.5 衰减, trust > 0.5 接近不衰减
    # 最终 factor = min_factor + (1-min_factor) * trust
    # trust=0 → 0.3; trust=0.5 → 0.65; trust=1.0 → 1.0
    trust_factor = cfg.sender_trust_min_factor + (1.0 - cfg.sender_trust_min_factor) * max(
        0.0, min(1.0, sender_trust)
    )
    score *= trust_factor

    return max(0.0, min(100.0, score))


def should_analyze_chat(
    username: str,
    is_group: bool,
    repo: Repository,
    threshold: float = CHAT_ANALYZE_THRESHOLD,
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
    *,
    config: ScoringConfig | None = None,
    sender_trust_map: dict[str, float] | None = None,
) -> list[tuple[RawMessage, float]]:
    """过滤消息, 只保留值得分析的。

    Args:
        messages: :class:`RawMessage` 列表
        is_group: 是否群聊
        self_username: 当前用户 wxid
        chat_weight: 会话权重
        repo: 持久层
        source_wxid: 会话 wxid (用于查反馈规则)
        msg_threshold: 消息分门槛
        config: 评分配置

    Returns:
        ``(message, score)`` 元组列表, 只含通过门槛的消息。
    """
    cfg = config or ScoringConfig.for_language("zh-CN")
    dismiss_patterns = repo.get_dismiss_patterns(source_wxid)
    self_display = "me"  # 数据源层已把自己的 sender_display 设为 "me"

    kept: list[tuple[RawMessage, float]] = []
    for m in messages:
        # 评分文本、文件、链接消息
        if m.msg_type.value not in {"text", "file", "link"}:
            continue
        # 查发送人可信度 (无 map 或无该发送人时用 1.0=不衰减, 保持向后兼容)
        sender_trust = 1.0
        if sender_trust_map and m.sender_id:
            sender_trust = sender_trust_map.get(m.sender_id, 1.0)
        score = score_message(
            text=m.text or "",
            sender_display=m.sender_display or "",
            is_group=is_group,
            self_username=self_username,
            self_display=self_display,
            chat_weight=chat_weight,
            dismiss_patterns=dismiss_patterns,
            sender_trust=sender_trust,
            config=cfg,
        )
        if score >= msg_threshold:
            kept.append((m, score))

    return kept


# 向后兼容: 暴露默认中文模式 (老代码可能 import)
_DEFAULT_PATTERNS = ScoringConfig.for_language("zh-CN").patterns
ACTION_RE = _DEFAULT_PATTERNS.action
AD_RE = _DEFAULT_PATTERNS.ad
AT_MENTION_RE = _DEFAULT_PATTERNS.at_mention
AUTHORITY_RE = _DEFAULT_PATTERNS.authority
DEADLINE_RE = _DEFAULT_PATTERNS.deadline
EMOJI_ONLY_RE = _DEFAULT_PATTERNS.emoji_only
FRAGMENT_RE = _DEFAULT_PATTERNS.fragment
LINK_ONLY_RE = _DEFAULT_PATTERNS.link_only
SYSTEM_MSG_RE = _DEFAULT_PATTERNS.system_msg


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
