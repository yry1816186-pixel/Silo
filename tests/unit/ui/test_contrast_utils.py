"""contrast_utils 单测 — WCAG 对比度计算 + 全主题数值断言。"""
from __future__ import annotations

import pytest

from silo.ui.themes.contrast_utils import (
    contrast_ratio,
    meets_wcag_aa,
    meets_wcag_aaa,
    relative_luminance,
)

# ---------------------------------------------------------------------------
# 公式正确性 (WCAG 2.1 已知值)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_black_white_ratio_21():
    """黑白对比度 = 21.0 (WCAG 最大值)。"""
    assert abs(contrast_ratio("#000000", "#FFFFFF") - 21.0) < 0.1


@pytest.mark.unit
def test_same_color_ratio_1():
    """同色对比度 = 1.0 (最小)。"""
    assert abs(contrast_ratio("#888888", "#888888") - 1.0) < 0.01


@pytest.mark.unit
def test_luminance_black_zero():
    """黑色相对亮度 = 0。"""
    assert abs(relative_luminance("#000000") - 0.0) < 0.001


@pytest.mark.unit
def test_luminance_white_one():
    """白色相对亮度 = 1。"""
    assert abs(relative_luminance("#FFFFFF") - 1.0) < 0.001


@pytest.mark.unit
def test_short_hex_form():
    """#RGB 三字符简写正确解析。"""
    assert abs(contrast_ratio("#000", "#FFF") - 21.0) < 0.1


@pytest.mark.unit
def test_rgb_function_form():
    """rgb(r,g,b) 格式解析。"""
    assert abs(contrast_ratio("rgb(0,0,0)", "rgb(255,255,255)") - 21.0) < 0.1


@pytest.mark.unit
def test_ratio_symmetric():
    """对比度与颜色顺序无关。"""
    r1 = contrast_ratio("#333333", "#EEEEEE")
    r2 = contrast_ratio("#EEEEEE", "#333333")
    assert abs(r1 - r2) < 0.001


# ---------------------------------------------------------------------------
# WCAG 等级判定
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_meets_aa_normal_text():
    assert meets_wcag_aa("#000000", "#FFFFFF") is True  # 21:1
    assert meets_wcag_aa("#888888", "#FFFFFF") is False  # ~3.5:1 < 4.5


@pytest.mark.unit
def test_meets_aa_large_text_lower_threshold():
    """大文字 AA 阈值 3:1 (比正常文字 4.5:1 宽松)。"""
    # #888 on white ~3.5:1, 正常文字不达标, 大文字达标
    assert meets_wcag_aa("#888888", "#FFFFFF", large_text=True) is True
    assert meets_wcag_aa("#888888", "#FFFFFF", large_text=False) is False


@pytest.mark.unit
def test_meets_aaa_stricter():
    """AAA 比 AA 严格 (正常文字 7:1)。"""
    assert meets_wcag_aaa("#000000", "#FFFFFF") is True  # 21:1
    # #444 on white ~9:1, AA 通过, AAA 也通过
    assert meets_wcag_aaa("#444444", "#FFFFFF") is True


# ---------------------------------------------------------------------------
# 全主题数值断言 — 锁住 WCAG AA 不回退
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_all_themes_text_on_bg_meets_aa():
    """全主题: 主文字 (text) on 主背景 (bg) ≥ 4.5:1 (WCAG AA 正常文字)。"""
    from silo.ui.themes.manager import (
        DARK,
        LIGHT,
        LIGHT_COOL,
        LIGHT_WARM,
        MIDNIGHT,
        NORD,
        SOLARIZED,
    )

    themes = {
        "MIDNIGHT": MIDNIGHT, "DARK": DARK,
        "LIGHT": LIGHT, "LIGHT_COOL": LIGHT_COOL, "LIGHT_WARM": LIGHT_WARM,
        "NORD": NORD, "SOLARIZED": SOLARIZED,
    }
    failures = []
    for name, p in themes.items():
        ratio = contrast_ratio(p.text, p.bg)
        if ratio < 4.5:
            failures.append(f"{name}: text({p.text}) on bg({p.bg}) = {ratio:.2f}:1 < 4.5")
    assert not failures, "WCAG AA 失败:\n" + "\n".join(failures)


@pytest.mark.unit
def test_all_themes_text_on_card_meets_aa():
    """全主题: 主文字 on 卡片背景 ≥ 4.5:1。"""
    from silo.ui.themes.manager import (
        DARK,
        LIGHT,
        LIGHT_COOL,
        LIGHT_WARM,
        MIDNIGHT,
        NORD,
        SOLARIZED,
    )

    themes = {
        "MIDNIGHT": MIDNIGHT, "DARK": DARK,
        "LIGHT": LIGHT, "LIGHT_COOL": LIGHT_COOL, "LIGHT_WARM": LIGHT_WARM,
        "NORD": NORD, "SOLARIZED": SOLARIZED,
    }
    failures = []
    for name, p in themes.items():
        ratio = contrast_ratio(p.text, p.bg_card)
        if ratio < 4.5:
            failures.append(f"{name}: text({p.text}) on bg_card({p.bg_card}) = {ratio:.2f}:1 < 4.5")
    assert not failures, "WCAG AA 失败:\n" + "\n".join(failures)


@pytest.mark.unit
def test_all_themes_text_dim_on_bg_meets_aa_large():
    """全主题: 次要文字 (text_dim) on bg ≥ 3:1 (大文字 AA, 次要文字放宽)。"""
    from silo.ui.themes.manager import (
        DARK,
        LIGHT,
        LIGHT_COOL,
        LIGHT_WARM,
        MIDNIGHT,
        NORD,
        SOLARIZED,
    )

    themes = {
        "MIDNIGHT": MIDNIGHT, "DARK": DARK,
        "LIGHT": LIGHT, "LIGHT_COOL": LIGHT_COOL, "LIGHT_WARM": LIGHT_WARM,
        "NORD": NORD, "SOLARIZED": SOLARIZED,
    }
    failures = []
    for name, p in themes.items():
        ratio = contrast_ratio(p.text_dim, p.bg)
        if ratio < 3.0:
            failures.append(f"{name}: text_dim({p.text_dim}) on bg({p.bg}) = {ratio:.2f}:1 < 3.0")
    assert not failures, "WCAG AA (大文字/次要) 失败:\n" + "\n".join(failures)


@pytest.mark.unit
def test_all_themes_accent_on_bg_meets_focus_3to1():
    """全主题: accent on bg ≥ 3:1 (焦点环/图标对比度要求)。"""
    from silo.ui.themes.manager import (
        DARK,
        LIGHT,
        LIGHT_COOL,
        LIGHT_WARM,
        MIDNIGHT,
        NORD,
        SOLARIZED,
    )

    themes = {
        "MIDNIGHT": MIDNIGHT, "DARK": DARK,
        "LIGHT": LIGHT, "LIGHT_COOL": LIGHT_COOL, "LIGHT_WARM": LIGHT_WARM,
        "NORD": NORD, "SOLARIZED": SOLARIZED,
    }
    failures = []
    for name, p in themes.items():
        ratio = contrast_ratio(p.accent, p.bg)
        if ratio < 3.0:
            failures.append(f"{name}: accent({p.accent}) on bg({p.bg}) = {ratio:.2f}:1 < 3.0")
    assert not failures, "焦点对比度失败:\n" + "\n".join(failures)
