"""中文截止时间解析器 (R1 新增)。

把 ``Todo.due_hint`` 中的自然语言时间描述解析为结构化的 ``due_at`` 时间戳。

支持格式 (中文为主, 兼顾少量英文):
    - 相对日期: 今天 / 明天 / 后天 / 大后天 / 下周X / 这周五 / 月底 / 年底
    - 绝对日期: 3月15日 / 3月15号 / 03-15 / 2026-03-15
    - 相对时间: 上午10点 / 下午3点 / 晚上8:30 / 3点 / 14:00
    - 组合: 明天下午3点 / 下周五 上午10点 / 3月15日 14:00

设计要点:
    1. **本地时区**: 用应用配置的 timezone (默认 Asia/Shanghai), 不写死 UTC
    2. **未来偏向**: "周五" 永远指下一个周五 (今天就是周五则指今天)
    3. **保守降级**: 解析不出来返回 None, 不臆造时间
    4. **可测**: 纯函数, 注入 now 与 tz 即可单元测试
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

# 相对天数映射
_REL_DAY_MAP = {
    "今天": 0,
    "今日": 0,
    "今晚": 0,
    "今早": 0,
    "明天": 1,
    "明日": 1,
    "明晚": 1,
    "明早": 1,
    "后天": 2,
    "大后天": 3,
}

# 中文星期 → isoweekday (1=Mon ... 7=Sun)
_WEEKDAY_MAP = {
    "周一": 1,
    "星期一": 1,
    "礼拜一": 1,
    "周二": 2,
    "星期二": 2,
    "礼拜二": 2,
    "周三": 3,
    "星期三": 3,
    "礼拜三": 3,
    "周四": 4,
    "星期四": 4,
    "礼拜四": 4,
    "周五": 5,
    "星期五": 5,
    "礼拜五": 5,
    "周六": 6,
    "星期六": 6,
    "礼拜六": 6,
    "周日": 7,
    "周天": 7,
    "星期日": 7,
    "星期天": 7,
    "礼拜日": 7,
    "礼拜天": 7,
}

# 模式: 相对天数 (今天/明天/后天/大后天)
_RE_REL_DAY = re.compile(r"(大后天|今天|今日|今晚|今早|明天|明日|明晚|明早|后天)")
# 模式: 上/下周 + 星期
_RE_WEEK = re.compile(
    r"(下下|下|这|本)?(周[一二三四五六日天]|星期[一二三四五六日天]|礼拜[一二三四五六日天])"
)
# 模式: 月底/年底/月初/年初
_RE_BOUND = re.compile(r"(月底|月底前|年底|年底前|月初|年初|周末|这周末|下周末)")
# 模式: 绝对日期 3月15日 / 3月15号 / 03-15 / 2026-03-15
_RE_ABS_DATE = re.compile(r"(?:(\d{4})[年\-/\.])?(\d{1,2})\s*[月/\-\.](\d{1,2})\s*[日号]?")
# 模式: 时间 - 必须有时段词或明确的 ":"/"点" 标记。
# 不接受裸数字, 避免把 "3月15日" 的 "3" 误判成 03:00。
_RE_TIME = re.compile(
    r"(?:(上午|下午|晚上|今晚|明晚|中午|早上|今早|明早|凌晨)\s*(\d{1,2})\s*(?:[:：点](\d{0,2}))?\s*(?:分)?"
    r"|(?<![\d月/\-.])(\d{1,2})\s*[:：点]\s*(\d{0,2})?\s*(?:分)?)"
)


def _resolve_weekday(
    target: int,
    now: datetime,
    *,
    weeks_ahead: int = 0,
    current_week: bool = False,
) -> datetime:
    """从 now 计算到 target isoweekday 的下一个日期。"""
    delta = target - now.isoweekday()
    if weeks_ahead:
        delta += weeks_ahead * 7
    elif not current_week and delta < 0:
        delta += 7
    # delta == 0 表示今天就是这一天 → 取今天
    return (now + timedelta(days=delta)).replace(hour=0, minute=0, second=0, microsecond=0)


def _apply_time(base: datetime, hour: int, minute: int, period: str | None) -> datetime:
    """把时间信息应用到日期 base 上。"""
    h = hour
    if period in {"下午", "晚上", "今晚", "明晚"} and h < 12:
        h += 12
    elif period == "中午" and h < 12:
        h = 12 if h == 0 else h
    elif period == "凌晨" and h >= 12:
        # 凌晨12点 = 0 点
        h -= 12
    return base.replace(hour=h, minute=minute, second=0, microsecond=0)


def _resolve_base_date(text: str, now: datetime, zone: ZoneInfo) -> tuple[datetime | None, str]:
    """从文本中解析日期部分, 不处理具体时分。"""
    m = _RE_REL_DAY.search(text)
    if m:
        days = _REL_DAY_MAP[m.group(1)]
        return (
            (now + timedelta(days=days)).replace(hour=0, minute=0, second=0, microsecond=0),
            m.group(0),
        )

    m = _RE_WEEK.search(text)
    if m:
        prefix, day_str = m.group(1) or "", m.group(2)
        target_wd = _WEEKDAY_MAP.get(day_str)
        if target_wd:
            if prefix == "下下":
                weeks_ahead = 2
            elif prefix == "下":
                weeks_ahead = 1
            else:
                weeks_ahead = 0
            return (
                _resolve_weekday(
                    target_wd,
                    now,
                    weeks_ahead=weeks_ahead,
                    current_week=prefix in {"这", "本"},
                ),
                m.group(0),
            )

    m = _RE_BOUND.search(text)
    if m:
        kw = m.group(1)
        if "月底" in kw:
            if now.month == 12:
                base = now.replace(month=12, day=31, hour=23, minute=59, second=0, microsecond=0)
            else:
                next_mo = now.replace(
                    month=now.month + 1, day=1, hour=23, minute=59, second=0, microsecond=0
                )
                base = next_mo - timedelta(days=1)
        elif "年底" in kw:
            base = now.replace(month=12, day=31, hour=23, minute=59, second=0, microsecond=0)
        elif "月初" in kw:
            base = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        elif "年初" in kw:
            base = now.replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
        else:
            base = _resolve_weekday(
                6,
                now,
                weeks_ahead=1 if "下" in kw else 0,
                current_week="这" in kw,
            )
        return base, m.group(0)

    m = _RE_ABS_DATE.search(text)
    if m:
        year = int(m.group(1)) if m.group(1) else now.year
        month = int(m.group(2))
        day = int(m.group(3))
        try:
            base = datetime(year, month, day, 0, 0, 0, tzinfo=zone)
            if not m.group(1) and base < now:
                base = base.replace(year=year + 1)
            return base, m.group(0)
        except ValueError:
            return None, ""

    return None, ""


def parse_due_date(
    text: str,
    *,
    now: datetime | None = None,
    tz: str = "Asia/Shanghai",
) -> tuple[float | None, str]:
    """解析截止时间字符串为 Unix 时间戳。

    Args:
        text: 含时间描述的自然语言文本 (可能是整条消息或 LLM 提取的 due_hint)。
        now: 参考时间 (测试注入)。None 用当前时间。
        tz: 时区名 (默认 Asia/Shanghai)。

    Returns:
        ``(due_at_ts, matched_text)`` 元组。``due_at_ts`` 为 None 表示没解析出来。
        ``matched_text`` 是被匹配的时间片段 (便于回溯/调试)。
    """
    if not text:
        return None, ""

    zone = ZoneInfo(tz)
    if now is None:
        now = datetime.now(zone)
    # 确保 now 带时区
    elif now.tzinfo is None:
        now = now.replace(tzinfo=zone)

    # === 第一阶段: 抽取日期 ===
    base_date, matched = _resolve_base_date(text, now, zone)

    # 没有日期信息就返回 None
    if base_date is None:
        return None, ""

    # === 第二阶段: 在 base_date 基础上叠加时间 ===
    m = _RE_TIME.search(text)
    if m:
        period = m.group(1)
        if period:
            hour = int(m.group(2))
            minute = int(m.group(3)) if m.group(3) else 0
        else:
            hour = int(m.group(4))
            minute = int(m.group(5)) if m.group(5) else 0
        try:
            base_date = _apply_time(base_date, hour, minute, period)
            matched = f"{matched} {m.group(0)}".strip()
        except (ValueError, OverflowError):
            pass

    # 转回应用时区的时间戳
    if base_date.tzinfo is None:
        base_date = base_date.replace(tzinfo=zone)

    return base_date.timestamp(), matched


def parse_hint_to_due_at(due_hint: str, *, tz: str = "Asia/Shanghai") -> float | None:
    """便捷封装: 只返回时间戳 (None=未解析出)。

    供 :class:`Repository.add_todo` 在持久化时调用。
    """
    if not due_hint:
        return None
    try:
        ts, _ = parse_due_date(due_hint, tz=tz)
        return ts
    except Exception:
        log.exception("解析 due_hint 失败: %r", due_hint)
        return None


__all__ = [
    "parse_due_date",
    "parse_hint_to_due_at",
]
