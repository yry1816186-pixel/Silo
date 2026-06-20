"""快速记录待办。

让 Silo 在未配置数据源或模型不可用时仍然能作为一个可用的待办工具。
"""

from __future__ import annotations

import hashlib
import logging
import re
import time
from dataclasses import dataclass

from silo.core.due_date import parse_due_date
from silo.core.models import Priority
from silo.core.repository import Repository

log = logging.getLogger(__name__)

_HIGH_PRIORITY_RE = re.compile(
    r"(紧急|马上|立刻|立即|尽快|今晚|今天|今日|明天|明日|截止|ddl|urgent|asap|eod|tomorrow)",
    re.IGNORECASE,
)
_MEDIUM_PRIORITY_RE = re.compile(
    r"(本周|这周|周[一二三四五六日天]|星期[一二三四五六日天]|月底|下周|soon)",
    re.IGNORECASE,
)
_TIME_STRIP_RE = re.compile(
    r"(大后天|今天|今日|今晚|今早|明天|明日|明晚|明早|后天|"
    r"下下周[一二三四五六日天]|下周[一二三四五六日天]|这周[一二三四五六日天]|"
    r"本周[一二三四五六日天]|周[一二三四五六日天]|星期[一二三四五六日天]|"
    r"月底前?|年底前?|周末|这周末|下周末|"
    r"\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}[日号]?|"
    r"\d{1,2}[-/.月]\d{1,2}[日号]?|"
    r"(?:上午|下午|晚上|中午|早上|凌晨)?\s*\d{1,2}\s*[:：点]\s*\d{0,2}\s*(?:分)?)"
)
_FILLER_RE = re.compile(r"^(请|麻烦|帮我|帮忙|记得|提醒我|需要|要|todo[:：]?)\s*", re.IGNORECASE)
# 时间词位于开头时连同尾随空格/分隔符一并去除, 避免留下孤立的前导动词
# (如 "周五交季度报告" -> "交季度报告" 而非干净的 "交季度报告" 前留空格)。
_LEADING_TIME_RE = re.compile(rf"^\s*(?:{_TIME_STRIP_RE.pattern})\s*[:：、，,\s]*")


@dataclass(frozen=True, slots=True)
class QuickTodoResult:
    """快速记录结果。"""

    added: bool
    title: str
    priority: Priority
    due_hint: str
    due_at: float | None


def _coerce_priority(
    value: str | Priority | int | None, *, text: str, due_at: float | None
) -> Priority:
    if isinstance(value, Priority):
        return value
    if isinstance(value, int):
        try:
            return Priority(value)
        except ValueError:
            return Priority.LOW
    if isinstance(value, str) and value:
        normalized = value.strip().lower()
        aliases = {
            "high": Priority.HIGH,
            "h": Priority.HIGH,
            "高": Priority.HIGH,
            "urgent": Priority.HIGH,
            "medium": Priority.MEDIUM,
            "m": Priority.MEDIUM,
            "中": Priority.MEDIUM,
            "normal": Priority.MEDIUM,
            "low": Priority.LOW,
            "l": Priority.LOW,
            "低": Priority.LOW,
        }
        if normalized in aliases:
            return aliases[normalized]
    if _HIGH_PRIORITY_RE.search(text):
        return Priority.HIGH
    if due_at is not None or _MEDIUM_PRIORITY_RE.search(text):
        return Priority.MEDIUM
    return Priority.LOW


def _clean_title(text: str) -> str:
    title = text.strip()
    # 反复剥离前导"时间词 + 客套词", 直到稳定 (最多 5 轮)。
    # 两者可能交替出现: "提醒我明天开会" (客套→时间), "明天10点交报告" (时间→时间),
    # "请帮忙回复" (客套→客套)。单次替换会漏掉第二轮。
    for _ in range(5):
        new = _LEADING_TIME_RE.sub("", title).strip()
        new = _FILLER_RE.sub("", new).strip()
        if new == title:
            break
        title = new
    # 折叠多余空白 + 去除首尾标点
    title = re.sub(r"\s+", " ", title).strip(" ,，。.;；:：")
    return title or text.strip()


def create_quick_todo(
    repo: Repository,
    text: str,
    *,
    detail: str = "",
    priority: str | Priority | int | None = None,
    due_hint: str = "",
) -> QuickTodoResult:
    """创建一条手动待办, 自动推断标题、截止时间与优先级。"""
    raw_text = " ".join(str(text or "").split())
    if not raw_text:
        raise ValueError("待办内容不能为空")

    due_text = due_hint.strip()
    if due_text:
        parsed_due_at, matched_hint = parse_due_date(due_text)
        due_text = matched_hint or due_text
    else:
        parsed_due_at, matched_hint = parse_due_date(raw_text)
        due_text = matched_hint

    title = _clean_title(raw_text)
    pri = _coerce_priority(priority, text=f"{raw_text} {due_text}", due_at=parsed_due_at)
    created = time.time()
    fp_src = f"{created:.6f}|{title}|{detail}|{due_text}"
    fingerprint = "quick:" + hashlib.sha1(fp_src.encode("utf-8")).hexdigest()
    added = repo.add_todo(
        fingerprint=fingerprint,
        title=title,
        detail=detail,
        source_chat="快速记录",
        source_wxid="manual:quick",
        source_sender="我",
        source_sender_id="self",
        source_msg_ts=int(created),
        priority=pri,
        due_hint=due_text,
        due_at=parsed_due_at,
        confidence=1.0,
    )
    if added:
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(EventType.TODOS_ADDED, count=1, source="quick_add")
        except Exception:
            log.debug("快速新增待办事件发布失败", exc_info=True)
    return QuickTodoResult(
        added=added,
        title=title,
        priority=pri,
        due_hint=due_text,
        due_at=parsed_due_at,
    )


__all__ = ["QuickTodoResult", "create_quick_todo"]
