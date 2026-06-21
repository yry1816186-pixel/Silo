"""UI 纯逻辑 + 对话框实例化覆盖率补充。"""

from __future__ import annotations

import time

# ---------------------------------------------------------------------------
# widgets/fmt.py — 纯格式化函数 (全覆盖)
# ---------------------------------------------------------------------------


class TestFormatRelative:
    def test_zero_returns_empty(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        assert format_relative(0) == ""

    def test_just_now(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        assert format_relative(now - 30, now=now) == "刚刚"

    def test_minutes_ago(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        assert "5 分钟前" in format_relative(now - 300, now=now)

    def test_hours_ago(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        assert "2 小时前" in format_relative(now - 7200, now=now)

    def test_yesterday(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        result = format_relative(now - 86400 - 100, now=now)
        assert "昨天" in result

    def test_days_ago(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        assert "3 天前" in format_relative(now - 3 * 86400, now=now)

    def test_over_week_shows_date(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        result = format_relative(now - 8 * 86400, now=now)
        assert "-" in result  # MM-DD 格式

    def test_future_time_calls_countdown(self) -> None:
        from silo.ui.widgets.fmt import format_relative

        now = 1000000.0
        result = format_relative(now + 3600, now=now)
        assert "还剩" in result


class TestFormatCountdown:
    def test_zero(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        assert format_countdown(0) == ""

    def test_overdue_minutes(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "已逾期 5 分钟" in format_countdown(now - 300, now=now)

    def test_overdue_hours(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "已逾期 2 小时" in format_countdown(now - 7200, now=now)

    def test_overdue_days(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "已逾期 3 天" in format_countdown(now - 3 * 86400, now=now)

    def test_remaining_minutes(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "还剩 30 分钟" in format_countdown(now + 1800, now=now)

    def test_remaining_hours(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "还剩 2 小时" in format_countdown(now + 7200, now=now)

    def test_remaining_days(self) -> None:
        from silo.ui.widgets.fmt import format_countdown

        now = 1000000.0
        assert "还剩 5 天" in format_countdown(now + 5 * 86400, now=now)


class TestFormatShortTime:
    def test_zero(self) -> None:
        from silo.ui.widgets.fmt import format_short_time

        assert format_short_time(0) == ""

    def test_valid(self) -> None:
        from silo.ui.widgets.fmt import format_short_time

        result = format_short_time(1000000)
        assert ":" in result


class TestFormatShortDate:
    def test_zero(self) -> None:
        from silo.ui.widgets.fmt import format_short_date

        assert format_short_date(0) == ""

    def test_valid(self) -> None:
        from silo.ui.widgets.fmt import format_short_date

        result = format_short_date(1000000)
        assert "-" in result


class TestFormatSize:
    def test_zero(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert format_size(0) == "0 B"

    def test_bytes(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert format_size(500) == "500 B"

    def test_kb(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert "KB" in format_size(2048)

    def test_mb(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert "MB" in format_size(2 * 1024 * 1024)

    def test_gb(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert "GB" in format_size(2 * 1024 * 1024 * 1024)

    def test_tb(self) -> None:
        from silo.ui.widgets.fmt import format_size

        assert "TB" in format_size(2 * 1024 * 1024 * 1024 * 1024)


# ---------------------------------------------------------------------------
# fonts.py — register_bundled_fonts (mock font dir)
# ---------------------------------------------------------------------------


class TestFonts:
    def test_register_bundled_fonts_no_crash(self, monkeypatch, tmp_path) -> None:
        from silo.ui import fonts

        # patch resources.FONTS_DIR 指向空目录 → 无字体加载, 不抛
        monkeypatch.setattr("silo.ui.resources.FONTS_DIR", tmp_path / "nofonts")
        result = fonts.register_bundled_fonts()
        assert isinstance(result, list)


# ---------------------------------------------------------------------------
# spinner.py — Spinner widget
# ---------------------------------------------------------------------------


class TestSpinner:
    def test_spinner_constructs(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        from silo.ui.widgets.spinner import Spinner

        spinner = Spinner()
        qtbot.addWidget(spinner)
        assert spinner is not None


# ---------------------------------------------------------------------------
# dialogs — instance construction (smoke tests)
# ---------------------------------------------------------------------------


class TestContextViewer:
    def test_constructs_with_todo(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        from silo.core.models import Priority, Todo, TodoStatus
        from silo.ui.dialogs.context_viewer import ContextViewerDialog

        todo = Todo(
            id=1,
            fingerprint="fp",
            title="测试待办",
            priority=Priority.MEDIUM,
            status=TodoStatus.OPEN,
            source_msg_ts=int(time.time()),
        )
        dlg = ContextViewerDialog(todo=todo, data_sources=[], parent=None)
        qtbot.addWidget(dlg)
        assert dlg is not None


class TestWizard:
    def test_constructs(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        from silo.ui.dialogs.wizard import OnboardingWizard

        wiz = OnboardingWizard()
        qtbot.addWidget(wiz)
        assert wiz is not None

    def test_build_settings_returns_dict_like(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        from silo.core.config import SiloSettings
        from silo.ui.dialogs.wizard import OnboardingWizard

        wiz = OnboardingWizard()
        qtbot.addWidget(wiz)
        base = SiloSettings()
        result = wiz.build_settings(base)
        assert result is not None


class TestTray:
    def test_make_badge_icon(self) -> None:
        """_make_badge_icon 生成 QIcon (纯函数, 不需 tray 实例)。"""
        from silo.platform.tray import _make_badge_icon

        icon = _make_badge_icon(5)
        assert icon is not None

    def test_make_badge_icon_zero(self) -> None:
        from silo.platform.tray import _make_badge_icon

        icon = _make_badge_icon(0)
        assert icon is not None

    def test_make_badge_icon_large(self) -> None:
        from silo.platform.tray import _make_badge_icon

        icon = _make_badge_icon(99)
        assert icon is not None


# ---------------------------------------------------------------------------
# i18n.py — supported_languages / locale_for
# ---------------------------------------------------------------------------


class TestI18nHelpers:
    def test_supported_languages_includes_zh(self) -> None:
        from silo.ui.i18n import supported_languages

        langs = supported_languages()
        assert "zh-CN" in langs

    def test_locale_for(self) -> None:
        from PySide6.QtCore import QLocale

        from silo.ui.i18n import locale_for

        loc = locale_for("en-US")
        assert isinstance(loc, QLocale)

    def test_current_language_default(self) -> None:
        from silo.ui.i18n import current_language

        assert isinstance(current_language(), str)
