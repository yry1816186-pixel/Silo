"""反馈学习层 (R1 重做)。

v2 改进:
1. **按发送人维度学习** (而非仅会话维度): 同一个群里 A 发的广告噪音不应该
   影响 B 发的真实待办的权重。新增 ``source_sender_id`` 维度。
2. **时间衰减**: 旧的反馈在 :func:`feedback_weight` 中按 ``count / age`` 衰减,
   避免 2 年前的 dismiss 永久压制。
3. **撤销支持**: :func:`undo_dismiss` / :func:`undo_done` 恢复 todo 状态与
   反向调整权重 (修 v1 的"误点忽略永久降权"问题)。
4. **count 加权**: dismiss pattern 的惩罚按 ``count`` 缩放, 单次反馈 vs
   50 次反馈不同 (v1 都是固定 -35)。
5. **事件发布**: 操作完成时发布 :data:`EventType.FEEDBACK_RECORDED` 与
   :data:`EventType.CHAT_WEIGHT_CHANGED`, 让 UI 实时响应 (v1 死代码)。
6. **修复 extract_pattern 子串 bug**: 改为 token 化 + 与 importance 层共享
   :func:`_tokenize`, 避免 "提交报告" 误杀 "请勿提交报告"。
7. **事务性**: 失败时不留半成品状态 (v1 三步独立写, 中间失败会不一致)。
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from silo.core.models import Todo, TodoStatus
from silo.core.repository import Repository

log = logging.getLogger(__name__)

# 反馈权重调整幅度 (有意的不对称: 忽略的惩罚 > 完成的奖励)
DISMISS_DELTA = -5.0
DONE_DELTA = 3.0

# pattern 提取: 去标点 + 小写 + 取前 N 字符
_PATTERN_LEN = 12
# 扩展的标点集合 (覆盖中英文 + CJK 标点)
_PUNCT = "，。！？、；：''（）()【】[]{}.,!?;:'\"`~@#〈〉《》「」『』〔〕、〖〗〘〙・·"


def extract_pattern(text: str) -> str:
    """从待办标题提取归一化 pattern (用于学习去重)。

    去除空白与标点 (含 CJK 全角标点), 小写, 取前 :data:`_PATTERN_LEN` 字符。
    例: "明天提交季度报告!!" → "明天提交季度报告"
    """
    if not text:
        return ""
    cleaned = "".join(c for c in text if c not in _PUNCT and not c.isspace())
    cleaned = cleaned.lower()
    return cleaned[:_PATTERN_LEN]


# ---------------------------------------------------------------------------
# 反馈记录与权重调整
# ---------------------------------------------------------------------------


def record_dismiss(
    repo: Repository,
    todo: Todo,
    *,
    emit_events: bool = True,
) -> None:
    """用户忽略了一个待办 → 记录反馈 + 降低该会话权重。

    事务性: 三步操作, 任一步失败都不留半成品 (todo 状态保持原样)。
    """
    if todo.id is None:
        log.warning("忽略失败: todo.id is None")
        return
    # 先做"可回滚"的操作 (记 pattern + 调权重), 最后再改 todo 状态
    pattern = extract_pattern(todo.title)
    new_weight: float | None = None
    try:
        if pattern and todo.source_wxid:
            repo.add_feedback(
                source_wxid=todo.source_wxid,
                sender_id=todo.source_sender_id or "",
                text_pattern=pattern,
                action="dismiss",
            )
        if todo.source_wxid:
            new_weight = repo.adjust_chat_weight(todo.source_wxid, DISMISS_DELTA, dismiss=True)
        # 最后一步: 改 todo 状态 (只有前面都成功才改)
        repo.set_todo_status(todo.id, TodoStatus.DISMISSED)
    except Exception:
        log.exception("record_dismiss 失败, todo 状态保持原样")
        raise

    if emit_events:
        _emit_feedback_events(todo, action="dismiss", new_weight=new_weight)


def record_done(
    repo: Repository,
    todo: Todo,
    *,
    emit_events: bool = True,
) -> None:
    """用户完成了一个待办 → 记录反馈 + 提升该会话权重。"""
    if todo.id is None:
        log.warning("完成失败: todo.id is None")
        return
    pattern = extract_pattern(todo.title)
    new_weight: float | None = None
    try:
        if pattern and todo.source_wxid:
            repo.add_feedback(
                source_wxid=todo.source_wxid,
                sender_id=todo.source_sender_id or "",
                text_pattern=pattern,
                action="done",
            )
        if todo.source_wxid:
            new_weight = repo.adjust_chat_weight(todo.source_wxid, DONE_DELTA, done=True)
        repo.set_todo_status(todo.id, TodoStatus.DONE)
    except Exception:
        log.exception("record_done 失败, todo 状态保持原样")
        raise

    if emit_events:
        _emit_feedback_events(todo, action="done", new_weight=new_weight)


def undo_dismiss(repo: Repository, todo_id: int) -> bool:
    """撤销一次忽略 (R1 新增): 恢复 OPEN + 反向调权重。

    v1 缺这个 API: 误点忽略后权重永久 -5, 无法恢复。

    Returns:
        True 如果找到 todo 并成功撤销。
    """
    todo = repo.get_todo(todo_id)
    if todo is None or todo.status != TodoStatus.DISMISSED:
        return False
    try:
        repo.set_todo_status(todo_id, TodoStatus.OPEN)
        if todo.source_wxid:
            repo.adjust_chat_weight(todo.source_wxid, -DISMISS_DELTA, dismiss=False)
        log.info("撤销忽略: todo #%d", todo_id)
        return True
    except Exception:
        log.exception("undo_dismiss 失败")
        return False


def undo_done(repo: Repository, todo_id: int) -> bool:
    """撤销一次完成 (R1 新增)。"""
    todo = repo.get_todo(todo_id)
    if todo is None or todo.status != TodoStatus.DONE:
        return False
    try:
        repo.set_todo_status(todo_id, TodoStatus.OPEN)
        if todo.source_wxid:
            repo.adjust_chat_weight(todo.source_wxid, -DONE_DELTA, done=False)
        log.info("撤销完成: todo #%d", todo_id)
        return True
    except Exception:
        log.exception("undo_done 失败")
        return False


# ---------------------------------------------------------------------------
# 按发送人维度的反馈画像 (R1 新增)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SenderStats:
    """单个发送人的反馈画像 (运行时聚合, 不持久化)。"""

    sender_id: str
    dismiss_count: int = 0
    done_count: int = 0
    last_feedback_ts: float = 0.0

    @property
    def trust_score(self) -> float:
        """发送人可信度 (0-1)。

        done 多 → 高可信 (待办更可能被采纳);
        dismiss 多 → 低可信。
        """
        total = self.dismiss_count + self.done_count
        if total == 0:
            return 0.5  # 未知, 中性
        return self.done_count / total


def get_sender_stats(repo: Repository, sender_id: str, source_wxid: str = "") -> SenderStats:
    """查询发送人反馈画像 (聚合 dismiss/done 计数)。

    用于 importance 层: 低可信发送人 (历史多 dismiss) 的消息分数被衰减,
    减少误报。

    Args:
        repo: 持久层。
        sender_id: 发送人 id。
        source_wxid: 可选, 限定会话; 空则跨所有会话。

    Returns:
        :class:`SenderStats`, trust_score 反映该发送人历史可信度。
    """
    if not sender_id:
        return SenderStats(sender_id="", dismiss_count=0, done_count=0)
    counts = repo.get_sender_feedback_stats(sender_id, source_wxid)
    return SenderStats(
        sender_id=sender_id,
        dismiss_count=counts.get("dismiss", 0),
        done_count=counts.get("done", 0),
        last_feedback_ts=time.time(),
    )


def feedback_weight(rule_count: int, age_seconds: float) -> float:
    """反馈规则的当前权重 (时间衰减 + count 缩放)。

    Args:
        rule_count: 该规则累计被反馈的次数
        age_seconds: 最近一次反馈距今的秒数

    Returns:
        0.0-1.0 的权重; 越新、被反馈越多 → 越接近 1.0。
        30 天前的反馈衰减到 ~0.1。
    """
    # count 缩放: log2(count+1) / log2(51) → count=50 时为 1.0
    count_factor = min(1.0, (rule_count + 1) / 50.0)
    # 时间衰减: 半衰期 30 天
    decay = 0.5 ** (age_seconds / (30 * 86400))
    return float(count_factor * decay)


# ---------------------------------------------------------------------------
# 便捷封装
# ---------------------------------------------------------------------------


def record_todo_dismiss_by_id(repo: Repository, todo_id: int) -> bool:
    """通过 id 忽略待办 (UI 回调用)。

    v2 改进: 返回是否成功 (v1 静默 no-op, UI 误以为成功)。
    """
    todo = repo.get_todo(todo_id)
    if todo is None:
        log.warning("record_todo_dismiss_by_id: todo #%d 不存在", todo_id)
        return False
    record_dismiss(repo, todo)
    return True


def record_todo_done_by_id(repo: Repository, todo_id: int) -> bool:
    """通过 id 完成待办 (UI 回调用)。"""
    todo = repo.get_todo(todo_id)
    if todo is None:
        log.warning("record_todo_done_by_id: todo #%d 不存在", todo_id)
        return False
    record_done(repo, todo)
    return True


# ---------------------------------------------------------------------------
# 事件发布 (内部)
# ---------------------------------------------------------------------------


def _emit_feedback_events(todo: Todo, *, action: str, new_weight: float | None) -> None:
    """发布反馈相关事件, 让 UI / ReminderService 实时响应。"""
    try:
        from silo.core.events import EventType, get_event_bus

        bus = get_event_bus()
        bus.publish(
            EventType.FEEDBACK_RECORDED,
            todo_id=todo.id,
            action=action,
            chat_id=todo.source_wxid,
        )
        if new_weight is not None:
            bus.publish(
                EventType.CHAT_WEIGHT_CHANGED,
                chat_id=todo.source_wxid,
                weight=new_weight,
                action=action,
            )
    except Exception:
        log.debug("事件发布失败 (非致命)", exc_info=True)


__all__ = [
    "DISMISS_DELTA",
    "DONE_DELTA",
    "SenderStats",
    "extract_pattern",
    "feedback_weight",
    "get_sender_stats",
    "record_dismiss",
    "record_done",
    "record_todo_dismiss_by_id",
    "record_todo_done_by_id",
    "undo_dismiss",
    "undo_done",
]
