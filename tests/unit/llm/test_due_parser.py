"""due_parser 单测 — 中文截止时间 → datetime 解析。"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest


@pytest.fixture
def frozen_now(monkeypatch):
    """固定 now = 2026-06-22 周一 14:30, 让测试可重现。"""
    fixed = datetime(2026, 6, 22, 14, 30)
    from silo.llm import due_parser
    monkeypatch.setattr(due_parser, "_now", lambda: fixed)
    return fixed


# ---------------------------------------------------------------------------
# 相对时间
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_tomorrow(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, parsed_text = parse_due_hint("明天")
    expected = (frozen_now + timedelta(days=1)).replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()
    assert parsed_text == "明天"


@pytest.mark.unit
def test_parse_today(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("今天")
    assert due_at == frozen_now.replace(hour=23, minute=59, second=0, microsecond=0).timestamp()


@pytest.mark.unit
def test_parse_day_after_tomorrow(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("后天")
    expected = (frozen_now + timedelta(days=2)).replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_specific_time(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("明天 10:30")
    expected = (frozen_now + timedelta(days=1)).replace(hour=10, minute=30, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_period_morning(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("明天上午")
    expected = (frozen_now + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_period_evening(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("今晚")
    expected = frozen_now.replace(hour=20, minute=0, second=0, microsecond=0)
    assert due_at == expected.timestamp()


# ---------------------------------------------------------------------------
# 星期
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_weekday_friday(frozen_now):
    """frozen_now 是周一 (2026-06-22), 周五 = +4 天。"""
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("周五")
    expected = (frozen_now + timedelta(days=4)).replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_weekday_next_week(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("下周五")
    next_mon = frozen_now + timedelta(days=7)
    target = next_mon - timedelta(days=next_mon.weekday()) + timedelta(days=4)
    expected = target.replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_weekday_english(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("friday")
    expected = (frozen_now + timedelta(days=4)).replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()


# ---------------------------------------------------------------------------
# 绝对日期
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_absolute_date(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("12月25日")
    expected = datetime(2026, 12, 25, 23, 59, 0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_absolute_date_slash(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("12/25")
    expected = datetime(2026, 12, 25, 23, 59, 0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_absolute_date_with_time(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("12月25日 15点")
    expected = datetime(2026, 12, 25, 15, 0, 0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_past_date_pushes_next_year(frozen_now):
    """1月1日已过 → 推到明年。"""
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("1月1日")
    expected = datetime(2027, 1, 1, 23, 59, 0)
    assert due_at == expected.timestamp()


# ---------------------------------------------------------------------------
# 月底 / 年底
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_month_end(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("月底")
    expected = datetime(2026, 6, 30, 23, 59, 0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_year_end(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("年底")
    expected = datetime(2026, 12, 31, 23, 59, 0)
    assert due_at == expected.timestamp()


# ---------------------------------------------------------------------------
# 边界 / 错误
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_unparseable_returns_none():
    from silo.llm.due_parser import parse_due_hint

    due_at, parsed = parse_due_hint("有空的时候")
    assert due_at is None
    assert parsed == ""


@pytest.mark.unit
def test_parse_empty_returns_none():
    from silo.llm.due_parser import parse_due_hint

    due_at, parsed = parse_due_hint("")
    assert due_at is None
    assert parsed == ""


@pytest.mark.unit
def test_parse_eod(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("eod")
    expected = frozen_now.replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_half_hour(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("明天 15点半")
    expected = (frozen_now + timedelta(days=1)).replace(hour=15, minute=30, second=0, microsecond=0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_next_month(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("下个月")
    expected = datetime(2026, 7, 22, 23, 59, 0)
    assert due_at == expected.timestamp()


@pytest.mark.unit
def test_parse_this_week(frozen_now):
    from silo.llm.due_parser import parse_due_hint

    due_at, _ = parse_due_hint("本周")
    # frozen_now 周一, 本周日 = +6 天
    expected = (frozen_now + timedelta(days=6)).replace(hour=23, minute=59, second=0, microsecond=0)
    assert due_at == expected.timestamp()
