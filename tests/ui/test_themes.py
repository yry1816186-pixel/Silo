"""``silo.ui.themes.manager`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.config import ThemeName
from silo.ui.themes.manager import (
    DARK,
    LIGHT,
    MIDNIGHT,
    all_themes,
    generate_qss,
    get_palette,
    get_qss,
    next_theme,
)


@pytest.mark.unit
def test_three_themes_defined() -> None:
    """三套主题配色都已定义。"""
    assert MIDNIGHT.bg.startswith("#")
    assert DARK.bg.startswith("#")
    assert LIGHT.bg.startswith("#")


@pytest.mark.unit
def test_get_palette() -> None:
    """按主题名获取配色。"""
    assert get_palette(ThemeName.MIDNIGHT) is MIDNIGHT
    assert get_palette("dark") is DARK
    assert get_palette("light") is LIGHT
    # 未知主题回退 MIDNIGHT
    assert get_palette("nonexistent") is MIDNIGHT


@pytest.mark.unit
def test_next_theme_cycle() -> None:
    """主题循环切换。"""
    assert next_theme(ThemeName.MIDNIGHT) == ThemeName.DARK
    assert next_theme(ThemeName.DARK) == ThemeName.LIGHT
    assert next_theme(ThemeName.LIGHT) == ThemeName.MIDNIGHT


@pytest.mark.unit
def test_all_themes() -> None:
    """all_themes 返回全部 3 套。"""
    themes = all_themes()
    assert len(themes) == 3
    assert ThemeName.MIDNIGHT in themes


@pytest.mark.unit
def test_generate_qss_contains_palette_colors() -> None:
    """QSS 包含配色值。"""
    qss = generate_qss(MIDNIGHT)
    assert MIDNIGHT.bg in qss
    assert MIDNIGHT.accent in qss
    assert MIDNIGHT.text in qss
    assert "QWidget" in qss
    assert "QPushButton" in qss


@pytest.mark.unit
def test_generate_qss_different_per_theme() -> None:
    """不同主题的 QSS 不同。"""
    qss_dark = generate_qss(DARK)
    qss_light = generate_qss(LIGHT)
    assert qss_dark != qss_light


@pytest.mark.unit
def test_get_qss_shortcut() -> None:
    """get_qss 便捷函数。"""
    qss = get_qss("midnight")
    assert isinstance(qss, str)
    assert len(qss) > 100


@pytest.mark.unit
def test_palette_has_semantic_colors() -> None:
    """配色含语义色 (red/yellow/green/pink)。"""
    p = MIDNIGHT
    assert p.red.startswith("#")
    assert p.yellow.startswith("#")
    assert p.green.startswith("#")
    assert p.pink.startswith("#")
    assert 0.0 <= p.opacity <= 1.0
