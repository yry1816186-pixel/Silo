"""HIGH_CONTRAST 主题 + 减少动效偏好 测试。

锁住的行为:
1. HIGH_CONTRAST 主题存在且能 get_palette 取到
2. HIGH_CONTRAST 所有文字对比度 ≥ 7:1 (WCAG AAA, 远超 AA)
3. HIGH_CONTRAST 在 all_themes/next_theme 里
4. prefers_reduced_motion 三态 (环境变量 / 显式覆盖 / OS 检测)
"""
from __future__ import annotations

import pytest

from silo.ui.themes.contrast_utils import contrast_ratio, meets_wcag_aaa
from silo.ui.themes.manager import (
    HIGH_CONTRAST,
    all_themes,
    generate_qss,
    get_palette,
    next_theme,
    prefers_reduced_motion,
    set_reduced_motion,
)
from silo.core.config import ThemeName


# ---------------------------------------------------------------------------
# HIGH_CONTRAST 主题存在性
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_high_contrast_theme_exists():
    """HIGH_CONTRAST 主题已注册。"""
    assert HIGH_CONTRAST is not None
    assert HIGH_CONTRAST.bg == "#000000"
    assert HIGH_CONTRAST.text == "#FFFFFF"


@pytest.mark.unit
def test_get_palette_high_contrast():
    """get_palette('high_contrast') 返回 HIGH_CONTRAST 实例。"""
    p = get_palette("high_contrast")
    assert p is HIGH_CONTRAST
    p2 = get_palette(ThemeName.HIGH_CONTRAST)
    assert p2 is HIGH_CONTRAST


@pytest.mark.unit
def test_high_contrast_in_all_themes():
    """all_themes 包含 HIGH_CONTRAST。"""
    themes = all_themes()
    assert ThemeName.HIGH_CONTRAST in themes
    assert themes[ThemeName.HIGH_CONTRAST] is HIGH_CONTRAST


@pytest.mark.unit
def test_next_theme_cycles_to_high_contrast():
    """next_theme 循环包含 HIGH_CONTRAST (从 NORD → HIGH_CONTRAST)。"""
    nxt = next_theme(ThemeName.NORD)
    assert nxt == ThemeName.HIGH_CONTRAST
    # HIGH_CONTRAST → 回到 MIDNIGHT (循环)
    nxt2 = next_theme(ThemeName.HIGH_CONTRAST)
    assert nxt2 == ThemeName.MIDNIGHT


# ---------------------------------------------------------------------------
# HIGH_CONTRAST 对比度数值断言 (WCAG AAA)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_high_contrast_text_on_bg_aaa():
    """主文字 on bg ≥ 7:1 (AAA), 实际是 21:1 (纯黑白)。"""
    ratio = contrast_ratio(HIGH_CONTRAST.text, HIGH_CONTRAST.bg)
    assert ratio >= 20.0, f"黑底白字应 ~21:1, 实际 {ratio:.2f}:1"
    assert meets_wcag_aaa(HIGH_CONTRAST.text, HIGH_CONTRAST.bg)


@pytest.mark.unit
def test_high_contrast_text_on_card_aaa():
    """主文字 on 卡片 ≥ 7:1。"""
    ratio = contrast_ratio(HIGH_CONTRAST.text, HIGH_CONTRAST.bg_card)
    assert ratio >= 15.0, f"text on bg_card 应高对比, 实际 {ratio:.2f}:1"
    assert meets_wcag_aaa(HIGH_CONTRAST.text, HIGH_CONTRAST.bg_card)


@pytest.mark.unit
def test_high_contrast_text_dim_still_high():
    """次要文字 (text_dim) on bg 仍 ≥ 7:1 (AAA, 不因 'dim' 而降级)。"""
    ratio = contrast_ratio(HIGH_CONTRAST.text_dim, HIGH_CONTRAST.bg)
    assert ratio >= 15.0, f"text_dim 应保持高对比, 实际 {ratio:.2f}:1"


@pytest.mark.unit
def test_high_contrast_text_faint_meets_aa():
    """最弱文字 (text_faint) on bg ≥ 4.5:1 (AA, text_faint 是占位可放宽到 AA)。"""
    ratio = contrast_ratio(HIGH_CONTRAST.text_faint, HIGH_CONTRAST.bg)
    assert ratio >= 4.5, f"text_faint 应至少 AA, 实际 {ratio:.2f}:1"


@pytest.mark.unit
def test_high_contrast_accent_on_bg_meets_focus_3to1():
    """accent (黄) on bg (黑) ≥ 3:1 (焦点环)。"""
    ratio = contrast_ratio(HIGH_CONTRAST.accent, HIGH_CONTRAST.bg)
    assert ratio >= 3.0, f"accent on bg 应 ≥ 3:1, 实际 {ratio:.2f}:1"


@pytest.mark.unit
def test_high_contrast_text_on_accent_readable():
    """text_on_accent (黑) on accent (黄) ≥ 4.5:1 (黄底黑字可读)。"""
    ratio = contrast_ratio(HIGH_CONTRAST.text_on_accent, HIGH_CONTRAST.accent)
    assert ratio >= 4.5, f"黄底黑字应 ≥ 4.5:1, 实际 {ratio:.2f}:1"


# ---------------------------------------------------------------------------
# HIGH_CONTRAST 生成 QSS 不报错
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_high_contrast_generate_qss_no_error():
    """HIGH_CONTRAST 主题能生成 QSS (验证 palette 字段完整)。"""
    qss = generate_qss(HIGH_CONTRAST)
    assert qss, "QSS 不应为空"
    # 应包含 accent 色 (黄)
    assert HIGH_CONTRAST.accent in qss


# ---------------------------------------------------------------------------
# 减少动效偏好
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_reduced_motion_env_var_true(monkeypatch):
    """SILO_REDUCED_MOTION=1 → prefers_reduced_motion() = True。"""
    monkeypatch.setenv("SILO_REDUCED_MOTION", "1")
    set_reduced_motion(None)  # 清覆盖
    assert prefers_reduced_motion() is True


@pytest.mark.unit
def test_reduced_motion_env_var_false(monkeypatch):
    """SILO_REDUCED_MOTION=0 → False (即使 OS 偏好减少动效)。"""
    monkeypatch.setenv("SILO_REDUCED_MOTION", "0")
    set_reduced_motion(None)
    assert prefers_reduced_motion() is False


@pytest.mark.unit
def test_reduced_motion_explicit_override(monkeypatch):
    """set_reduced_motion(True) 覆盖环境变量和 OS 检测。"""
    monkeypatch.delenv("SILO_REDUCED_MOTION", raising=False)
    set_reduced_motion(True)
    try:
        assert prefers_reduced_motion() is True
    finally:
        set_reduced_motion(None)  # 清理


@pytest.mark.unit
def test_reduced_motion_override_none_falls_back(monkeypatch):
    """set_reduced_motion(None) 恢复到 OS 检测 (不抛异常)。"""
    monkeypatch.delenv("SILO_REDUCED_MOTION", raising=False)
    set_reduced_motion(None)
    # 不应抛异常, 返回 bool
    result = prefers_reduced_motion()
    assert isinstance(result, bool)
