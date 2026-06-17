"""UI 文本格式化助手。

集中处理相对时间 / 截止倒计时 / 文件大小等"人类可读"格式,
让卡片 / 状态栏 / 通知复用同一套规则, 避免散落各处的 strftime。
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

    if delta < 60:
        return "刚刚"
    if delta < 3600:
        return f"{int(delta // 60)} 分钟前"
    if delta < 86400:
        hours = int(delta // 3600)
        return f"{hours} 小时前"
    if delta < 86400 * 2:
        # 昨天
        return "昨天 " + datetime.fromtimestamp(ts).strftime("%H:%M")
    if delta < 86400 * 7:
        return f"{int(delta // 86400)} 天前"
    # 超过一周, 显示日期
    return datetime.fromtimestamp(ts).strftime("%m-%d")


def format_countdown(due_ts: float, *, now: float | None = None) -> str:
    """把截止时间格式化成倒计时 ("还剩 2 小时" / "已逾期 1 天")。

    用于待办卡片的 due 提示, 让用户一眼看出紧迫度。
    """
    if not due_ts:
        return ""
    now = now if now is not None else time.time()
    delta = due_ts - now

    if delta < 0:
        # 已逾期
        overdue = -delta
        if overdue < 3600:
            return f"已逾期 {int(overdue // 60)} 分钟"
        if overdue < 86400:
            return f"已逾期 {int(overdue // 3600)} 小时"
        return f"已逾期 {int(overdue // 86400)} 天"
    if delta < 3600:
        return f"还剩 {int(delta // 60)} 分钟"
    if delta < 86400:
        return f"还剩 {int(delta // 3600)} 小时"
    return f"还剩 {int(delta // 86400)} 天"


def format_short_time(ts: float) -> str:
    """短时间格式 "HH:MM"。"""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def format_short_date(ts: float) -> str:
    """短日期格式 "MM-DD HH:MM"。"""
    if not ts:
        return ""
    return datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")


def format_size(size_bytes: int) -> str:
    """人类可读文件大小 ("1.5 MB")。"""
    if not size_bytes:
        return "0 B"
    for unit in ("B", "KB", "MB", "GB"):
        if abs(size_bytes) < 1024.0:
            if unit == "B":
                return f"{int(size_bytes)} {unit}"
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return f"{size_bytes:.1f} TB"


__all__ = [
    "format_countdown",
    "format_relative",
    "format_short_date",
    "format_short_time",
    "format_size",
]
