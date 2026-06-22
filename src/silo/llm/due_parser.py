"""中文截止时间字符串 → datetime 解析器。

三层覆盖:
1. 相对时间: 今天/明天/后天/下周/本周/N天后
2. 绝对时间: 12月25日 / 12-25 / 周五 / 周一上午
3. 时段词: 上午(10:00) / 下午(15:00) / 晚上(20:00) / eod(23:59)

规则层与 LLM 层共用, 保证 due_hint 字符串被解析为 due_at 时间戳,
让 TodoCard 倒计时真正生效 (现状 due_hint 是字符串, 倒计时永远不算)。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

# 相对时间映射 (单位: 天)
_RELATIVE_DAYS = {
    "今天": 0,
    "今日": 0,
    "今晚": 0,
    "明天": 1,
    "明日": 1,
    "明晚": 1,
    "后天": 2,
    "大后天": 3,
}

# 时段词 → 默认小时
_PERIOD_HOURS = {
    "上午": 10,
    "中午": 12,
    "下午": 15,
    "傍晚": 18,
    "晚上": 20,
    "夜里": 22,
    "深夜": 23,
    "eod": 23,
}

# 星期映射 (中文)
_WEEKDAY_CN = {
    "一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6,
}
_WEEKDAY_EN = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
}


def _now() -> datetime:
    """当前时间 (可被测试 monkeypatch)。"""
    return datetime.now()


def _eod(dt: datetime) -> datetime:
    """把时间设到当天 23:59:00 (无明确时点时的默认)。"""
    return dt.replace(hour=23, minute=59, second=0, microsecond=0)


def parse_due_hint(hint: str) -> tuple[float | None, str]:
    """解析中文截止时间字符串为 Unix 时间戳。

    Args:
        hint: 截止时间字符串, 如 "明天上午" / "周五" / "12月25日 3点"。

    Returns:
        ``(due_at_unix_timestamp, parsed_text)``。
        due_at 为 None 表示无法解析; parsed_text 是被实际解析的子串
        (可能短于 hint, 如 "明天上午10点" 整体被解析)。
    """
    if not hint or not hint.strip():
        return None, ""

    text = hint.strip()

    # 1. 相对时间 (今天/明天/后天/今晚...)
    due_at = _try_relative(text)
    if due_at is not None:
        return due_at.timestamp(), text

    # 2. 下周/本周/下个月
    due_at = _try_week_scope(text)
    if due_at is not None:
        return due_at.timestamp(), text

    # 3. 星期 (周五/周一/礼拜三/friday)
    due_at = _try_weekday(text)
    if due_at is not None:
        return due_at.timestamp(), text

    # 4. 绝对日期 (12月25日 / 12-25 / 12/25)
    due_at = _try_absolute_date(text)
    if due_at is not None:
        return due_at.timestamp(), text

    # 4.5 裸时段词 (eod / 上午)
    due_at = _try_period_only(text)
    if due_at is not None:
        return due_at.timestamp(), text

    # 5. 月底/年底
    due_at = _try_month_year_scope(text)
    if due_at is not None:
        return due_at.timestamp(), text

    return None, ""


def _try_relative(text: str) -> datetime | None:
    """解析相对时间: 今天/明天/后天 + 可选时段词 + 可选具体时点。"""
    for word, days in _RELATIVE_DAYS.items():
        if word in text:
            base = _now() + timedelta(days=days)
            # 尝试提取具体时点 (HH:MM / HH点)
            hour, minute = _extract_time(text)
            if hour is not None:
                return base.replace(hour=hour, minute=minute or 0, second=0, microsecond=0)
            # 尝试时段词
            period_hour = _extract_period(text)
            if period_hour is not None:
                return base.replace(hour=period_hour, minute=0, second=0, microsecond=0)
            # 今晚特殊: 默认 20:00
            if word == "今晚":
                return base.replace(hour=20, minute=0, second=0, microsecond=0)
            # 明晚特殊: 默认 20:00
            if word == "明晚":
                return base.replace(hour=20, minute=0, second=0, microsecond=0)
            # 其他: 默认当天结束
            return _eod(base)
    return None


def _try_week_scope(text: str) -> datetime | None:
    """解析 "下周" / "本周" / "下个月" / "下月"。"""
    if "下周" in text or "下星期" in text:
        # 下周一 (或 + 具体星期)
        base = _now() + timedelta(days=7)
        weekday = _extract_weekday_from_text(text)
        if weekday is not None:
            target = base - timedelta(days=base.weekday()) + timedelta(days=weekday)
        else:
            target = base - timedelta(days=base.weekday())  # 下周一
        return _apply_time_or_eod(target, text)
    if "本周" in text or "这周" in text or "这星期" in text:
        base = _now()
        weekday = _extract_weekday_from_text(text)
        if weekday is not None:
            target = base - timedelta(days=base.weekday()) + timedelta(days=weekday)
            if target < base:
                target += timedelta(days=7)
        else:
            target = base + timedelta(days=6 - base.weekday())  # 本周日
        return _apply_time_or_eod(target, text)
    if "下个月" in text or "下月" in text:
        base = _now()
        if base.month == 12:
            # 12月 → 次年 1 月同日 (若 31 日在 1 月不存在, 用末日)
            try:
                target = base.replace(year=base.year + 1, month=1)
            except ValueError:
                target = base.replace(year=base.year + 1, month=1, day=31)
        else:
            try:
                target = base.replace(month=base.month + 1)
            except ValueError:
                # 当前日 (如 31) 在下月不存在, 取下月最后一天
                nm = base.month + 1
                target = (base.replace(day=1, month=nm) + timedelta(days=31)).replace(day=1) - timedelta(days=1)
        return _apply_time_or_eod(target, text)
    return None


def _try_weekday(text: str) -> datetime | None:
    """解析 "周五" / "周一" / "礼拜三" / "friday"。"""
    # 中文: 周X / 星期X / 礼拜X
    m = re.search(r"(?:周|星期|礼拜)([一二三四五六日天])", text)
    if m:
        target_wd = _WEEKDAY_CN[m.group(1)]
        return _weekday_to_date(target_wd, text)
    # 英文
    lower = text.lower()
    for word, wd in _WEEKDAY_EN.items():
        if word in lower:
            return _weekday_to_date(wd, text)
    return None


def _weekday_to_date(target_wd: int, text: str) -> datetime:
    """把目标星期转成最近的未来日期 (同一天算下周)。"""
    now = _now()
    delta = (target_wd - now.weekday()) % 7
    if delta == 0:
        delta = 7  # 同一天算下周
    target = now + timedelta(days=delta)
    return _apply_time_or_eod(target, text)


def _try_absolute_date(text: str) -> datetime | None:
    """解析 "12月25日" / "12-25" / "12/25" + 可选时点。"""
    # M月D日 / M月D号
    m = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]?", text)
    if not m:
        # M-D / M/D / M.D
        m = re.search(r"(\d{1,2})\s*[/\-\.]\s*(\d{1,2})(?:\s*[日号]?)", text)
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    now = _now()
    year = now.year
    try:
        target = datetime(year, month, day)
    except ValueError:
        return None
    # 已过去的日期推到明年
    if target < now - timedelta(days=1):
        try:
            target = datetime(year + 1, month, day)
        except ValueError:
            return None
    return _apply_time_or_eod(target, text)


def _try_period_only(text: str) -> datetime | None:
    """裸时段词 / eod / 上午 / 下午 → 今天对应时点。"""
    lower = text.strip().lower()
    if lower == "eod":
        # eod = end of day, 当天 23:59
        return _eod(_now())
    if lower in {w.lower() for w in _PERIOD_HOURS if w.lower() != "eod"}:
        # 中文时段词保留原样比较 (lower 不影响中文)
        hour = _PERIOD_HOURS.get(text.strip())
        if hour is not None:
            return _now().replace(hour=hour, minute=0, second=0, microsecond=0)
    return None


def _try_month_year_scope(text: str) -> datetime | None:
    """解析 "月底" / "年底"。"""
    now = _now()
    if "月底" in text or "月末" in text:
        if now.month == 12:
            target = datetime(now.year, 12, 31)
        else:
            next_m = now.month + 1
            ny = now.year if next_m <= 12 else now.year + 1
            nm = next_m if next_m <= 12 else 1
            target = datetime(ny, nm, 1) - timedelta(days=1)
        return _apply_time_or_eod(target, text)
    if "年底" in text:
        return _eod(datetime(now.year, 12, 31))
    return None


def _extract_time(text: str) -> tuple[int | None, int | None]:
    """从文本提取 HH:MM / HH点MM分 / HH点 / HH点半。"""
    # HH:MM 或 HH：MM (全角冒号)
    m = re.search(r"(\d{1,2})\s*[:：]\s*(\d{1,2})", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return h, mi
    # HH点MM分
    m = re.search(r"(\d{1,2})\s*[点點]\s*(\d{1,2})\s*[分]?", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return h, mi
    # HH点 / HH点半 / HH點
    m = re.search(r"(\d{1,2})\s*[点點](半)?", text)
    if m:
        h = int(m.group(1))
        if 0 <= h <= 23:
            half = bool(m.group(2))
            return h, 30 if half else 0
    return None, None


def _extract_period(text: str) -> int | None:
    """从文本提取时段词 → 小时。"""
    lower = text.lower()
    for word, hour in _PERIOD_HOURS.items():
        if word in lower:
            return hour
    return None


def _extract_weekday_from_text(text: str) -> int | None:
    """从 '下周五' / '本周三' 提取星期几 (整数 0-6)。"""
    # 必须同时有 "周/星期/礼拜" 标记 + 中文数字
    if not any(mark in text for mark in ("周", "星期", "礼拜")):
        return None
    m = re.search(r"([一二三四五六日天])", text)
    if m:
        return _WEEKDAY_CN.get(m.group(1))
    return None


def _apply_time_or_eod(dt: datetime, text: str) -> datetime:
    """如果有具体时点/时段, 应用; 否则 EOD。"""
    hour, minute = _extract_time(text)
    if hour is not None:
        return dt.replace(hour=hour, minute=minute or 0, second=0, microsecond=0)
    period_hour = _extract_period(text)
    if period_hour is not None:
        return dt.replace(hour=period_hour, minute=0, second=0, microsecond=0)
    return _eod(dt)


__all__ = ["parse_due_hint"]
