"""``silo.core.due_date`` 单元测试 (R1 新增)。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from silo.core.due_date import parse_due_date, parse_hint_to_due_at


@pytest.fixture()
def now_wed_morning() -> datetime:
    """固定参考时间: 2026-06-17 (周三) 10:00 上海时间。

    用一个已知星期几的时刻方便测试"下周五"等相对日期。
    2026-06-17 是星期三。
    """
    return datetime(2026, 6, 17, 10, 0, 0, tzinfo=ZoneInfo("Asia/Shanghai"))


@pytest.mark.unit
def test_relative_days(now_wed_morning: datetime) -> None:
    """今天/明天/后天 解析正确。"""
    ts, matched = parse_due_date("今天下午3点交报告", now=now_wed_morning)
    assert ts is not None
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    assert (parsed.year, parsed.month, parsed.day) == (2026, 6, 17)
    assert parsed.hour == 15
    assert "今天" in matched

    ts, _ = parse_due_date("明天到期", now=now_wed_morning)
    assert ts is not None
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    assert (parsed.day) == 18


@pytest.mark.unit
def test_next_week(now_wed_morning: datetime) -> None:
    """下周五 解析为下周的周五。"""
    ts, matched = parse_due_date("下周五前提交", now=now_wed_morning)
    assert ts is not None
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    # 2026-06-17 是周三; 下周五 = 2026-06-26
    assert (parsed.month, parsed.day) == (6, 26)
    assert "下周五" in matched or "周五" in matched


@pytest.mark.unit
def test_absolute_date(now_wed_morning: datetime) -> None:
    """绝对日期 3月15日 解析正确。"""
    ts, _ = parse_due_date("请在 3月15日 提交", now=now_wed_morning)
    assert ts is not None
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    assert (parsed.month, parsed.day) == (3, 15)


@pytest.mark.unit
def test_time_period_afternoon(now_wed_morning: datetime) -> None:
    """下午3点 = 15 点。"""
    ts, _ = parse_due_date("明天下午3点", now=now_wed_morning)
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    assert parsed.hour == 15
    assert parsed.day == 18


@pytest.mark.unit
def test_time_with_colon(now_wed_morning: datetime) -> None:
    """14:30 格式。"""
    ts, _ = parse_due_date("明天 14:30", now=now_wed_morning)
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    assert parsed.hour == 14
    assert parsed.minute == 30


@pytest.mark.unit
def test_month_end(now_wed_morning: datetime) -> None:
    """月底 → 当月最后一天 23:59。"""
    ts, _ = parse_due_date("月底前完成", now=now_wed_morning)
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    # 6月底 = 6月30日
    assert (parsed.month, parsed.day) == (6, 30)
    assert parsed.hour == 23


@pytest.mark.unit
def test_no_date_info_returns_none(now_wed_morning: datetime) -> None:
    """没日期信息返回 None。"""
    ts, _ = parse_due_date("记得交报告", now=now_wed_morning)
    assert ts is None
    assert _ == ""


@pytest.mark.unit
def test_empty_input() -> None:
    """空字符串返回 None。"""
    assert parse_hint_to_due_at("") is None
    assert parse_hint_to_due_at("无时间") is None


@pytest.mark.unit
def test_invalid_date_graceful(now_wed_morning: datetime) -> None:
    """非法日期 (2月30日) 不崩。"""
    ts, _ = parse_due_date("2月30日提交", now=now_wed_morning)
    # 非法日期应返回 None (不抛异常)
    assert ts is None


@pytest.mark.unit
def test_past_date_rolls_to_next_year(now_wed_morning: datetime) -> None:
    """过去的无年份日期推到明年 (3月15日 在 6月之后, 但 1月15日 在 6月之前 → 推明年)."""
    ts, _ = parse_due_date("1月15日交", now=now_wed_morning)
    parsed = datetime.fromtimestamp(ts, tz=ZoneInfo("Asia/Shanghai"))
    # 1月15日 早于 6月17日 → 推到 2027 年
    assert parsed.year == 2027
    assert (parsed.month, parsed.day) == (1, 15)
