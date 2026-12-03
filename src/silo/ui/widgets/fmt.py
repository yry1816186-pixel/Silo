"""UI 文本格式化助手。

集中处理相对时间 / 截止倒计时 / 文件大小等"人类可读"格式,
让卡片 / 状态栏 / 通知复用同一套规则, 避免散落各处的 strftime。

Phase 4: 相对时间 / 倒计时文案用 :func:`tr` 包裹, 支持语言热重载。
日期格式化优先用 :class:`QLocale` (跟随系统/应用 locale)。
"""

from __future__ import annotations

import time
from datetime import datetime


def format_relative(ts: float, *, now: float | None = None) -> str:
    """把时间戳格式化成相对时间 ("刚刚" / "5 分钟前" / "昨天 14:30")。

    Args:
        ts: Unix 秒。
        now: 当前时间戳, 默认 :func:`time.time`。

    Returns:
        人类可读的相对时间字符串。
    """
    if not ts:
        return ""
    now = now if now is not None else time.time()
    delta = now - ts

    if delta < 0:
        # 未来时间
        return format_countdown(ts, now=now)

    # Phase 4: 文案用 tr() 包裹, 支持语言热重载
    from silo.ui.i18n import tr

    if delta < 60:
        return tr("刚刚")
    if delta < 3600:
        return tr("{n} 分钟前").format(n=int(delta // 60))
    if delta < 86400:
        return tr("{n} 小时前").format(n=int(delta // 3600))
    if delta < 86400 * 2:
        # 昨天
        return tr("昨天 {time}").format(time=_format_time_hm(ts))
    if delta < 86400 * 7:
        return tr("{n} 天前").format(n=int(delta // 86400))
    # 超过一周, 显示日期
    return _format_date_md(ts)


def format_countdown(due_ts: float, *, now: float | None = None) -> str:
    """把截止时间格式化成倒计时 ("还剩 2 小时" / "已逾期 1 天")。

    用于待办卡片的 due 提示, 让用户一眼看出紧迫度。
    """
    if not due_ts:
        return ""
    now = now if now is not None else time.time()
    delta = due_ts - now

    # Phase 4: 文案用 tr() 包裹, 支持语言热重载
    from silo.ui.i18n import tr

    if delta < 0:
        # 已逾期
        overdue = -delta
        if overdue < 3600:
            return tr("已逾期 {n} 分钟").format(n=int(overdue // 60))
        if overdue < 86400:
            return tr("已逾期 {n} 小时").format(n=int(overdue // 3600))
        return tr("已逾期 {n} 天").format(n=int(overdue // 86400))
    if delta < 3600:
        return tr("还剩 {n} 分钟").format(n=int(delta // 60))
    if delta < 86400:
        return tr("还剩 {n} 小时").format(n=int(delta // 3600))
    return tr("还剩 {n} 天").format(n=int(delta // 86400))


def format_short_time(ts: float) -> str:
    """短时间格式 "HH:MM"。"""
    if not ts:
        return ""
    return _format_time_hm(ts)


def format_short_date(ts: float) -> str:
    """短日期格式 "MM-DD HH:MM"。"""
    if not ts:
        return ""
    return _format_date_md_hm(ts)


def format_size(size_bytes: int) -> str:
    """人类可读文件大小 ("1.5 MB")。"""
    if not size_bytes:
        return "0 B"
    size: float = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if abs(size) < 1024.0:
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


# ---------------------------------------------------------------------------
# Phase 4: 日期/时间格式化 (优先用 QLocale, 跟随应用 locale)
# ---------------------------------------------------------------------------


def _format_time_hm(ts: float) -> str:
    """格式化为 "HH:MM" (优先用 QLocale, 失败回退 strftime)。"""
    try:
        from PySide6.QtCore import QDateTime, QLocale

        dt = QDateTime.fromSecsSinceEpoch(int(ts))
        return str(QLocale().toString(dt, "HH:mm"))
    except Exception:
        return datetime.fromtimestamp(ts).strftime("%H:%M")


def _format_date_md(ts: float) -> str:
    """格式化为 "MM-DD" (优先用 QLocale, 失败回退 strftime)。"""
    try:
        from PySide6.QtCore import QDateTime, QLocale

        dt = QDateTime.fromSecsSinceEpoch(int(ts))
        return str(QLocale().toString(dt, "MM-dd"))
    except Exception:
        return datetime.fromtimestamp(ts).strftime("%m-%d")


def _format_date_md_hm(ts: float) -> str:
    """格式化为 "MM-DD HH:MM" (优先用 QLocale, 失败回退 strftime)。"""
    try:
        from PySide6.QtCore import QDateTime, QLocale

        dt = QDateTime.fromSecsSinceEpoch(int(ts))
        return str(QLocale().toString(dt, "MM-dd HH:mm"))
    except Exception:
        return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")


__all__ = [
    "format_countdown",
    "format_relative",
    "format_short_date",
    "format_short_time",
    "format_size",
]
