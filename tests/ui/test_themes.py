"""``silo.ui.themes.manager`` 测试。"""

from __future__ import annotations

import pytest

from silo.core.config import ThemeName
from silo.ui.themes.manager import (
    DARK,
    LIGHT,
    MIDNIGHT,
    NORD,
    SOLARIZED,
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
    """主题循环切换 (MIDNIGHT → DARK → LIGHT → SOLARIZED → NORD → HIGH_CONTRAST → MIDNIGHT)。"""
    assert next_theme(ThemeName.MIDNIGHT) == ThemeName.DARK
    assert next_theme(ThemeName.DARK) == ThemeName.LIGHT
    assert next_theme(ThemeName.LIGHT) == ThemeName.SOLARIZED
    assert next_theme(ThemeName.SOLARIZED) == ThemeName.NORD
    assert next_theme(ThemeName.NORD) == ThemeName.HIGH_CONTRAST
    assert next_theme(ThemeName.HIGH_CONTRAST) == ThemeName.MIDNIGHT


@pytest.mark.unit
def test_all_themes() -> None:
    """all_themes 返回全部已注册主题 (含 system, 共 7 套)。"""
    themes = all_themes()
    assert len(themes) == 7
    assert ThemeName.MIDNIGHT in themes
    assert ThemeName.SYSTEM in themes
    assert ThemeName.SOLARIZED in themes
    assert ThemeName.NORD in themes
    assert ThemeName.HIGH_CONTRAST in themes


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


# ---- v4.0.0: LIGHT_WARM / DensityMode / MotionTokens ----


@pytest.mark.unit
def test_light_warm_is_default_light() -> None:
    """LIGHT 默认指向 Notion 温暖中性 (LIGHT_WARM)。"""
    from silo.ui.themes.manager import LIGHT, LIGHT_COOL, LIGHT_WARM

    assert LIGHT is LIGHT_WARM
    assert LIGHT.bg == "#FBFAF7"
    assert LIGHT.accent == "#2383E2"
    # 冷调浅色保留为独立别名
    assert LIGHT_COOL.bg == "#f6f7fa"
    assert LIGHT_COOL is not LIGHT_WARM


@pytest.mark.unit
def test_all_palettes_have_v4_semantic_fields() -> None:
    """v4 语义别名 / 优先级 / 骨架屏色在所有主题都已填充 (非空)。"""
    from silo.ui.themes.manager import DARK, LIGHT, LIGHT_COOL, MIDNIGHT

    for p in (MIDNIGHT, DARK, LIGHT, LIGHT_COOL):
        assert p.accent_info, f"{p} 缺 accent_info"
        assert p.accent_warning, f"{p} 缺 accent_warning"
        assert p.priority_high, f"{p} 缺 priority_high"
        assert p.priority_med, f"{p} 缺 priority_med"
        assert p.priority_low, f"{p} 缺 priority_low"
        assert p.skeleton_base, f"{p} 缺 skeleton_base"
        assert p.skeleton_shimmer, f"{p} 缺 skeleton_shimmer"


@pytest.mark.unit
def test_motion_tokens() -> None:
    """MotionTokens 提供合理的动效时长。"""
    from silo.ui.themes.manager import MOTION

    assert MOTION.dur_fast < MOTION.dur_base < MOTION.dur_slow
    assert MOTION.dur_instant <= MOTION.dur_fast
    assert MOTION.dur_skeleton >= 800  # shimmer 周期至少 0.8s
    assert MOTION.ease_out  # 缓动名非空


@pytest.mark.unit
def test_tokens_for_density_compact() -> None:
    """compact 密度: 间距 / 高度 / 字号 缩小, comfortable 原样返回。"""
    from silo.ui.themes.manager import TOKENS, DensityMode, tokens_for_density

    comfy = tokens_for_density(DensityMode.COMFORTABLE)
    assert comfy is TOKENS  # comfortable 原样

    compact = tokens_for_density(DensityMode.COMPACT)
    assert compact is not TOKENS
    assert compact.sp_4 < TOKENS.sp_4
    assert compact.h_md < TOKENS.h_md
    assert compact.fs_base < TOKENS.fs_base
    # 圆角与截断保留
    assert compact.r_md == TOKENS.r_md
    assert compact.truncate_name == TOKENS.truncate_name
    # 非法值回退 comfortable
    assert tokens_for_density("nonsense") is TOKENS


@pytest.mark.unit
def test_qss_includes_v4_rules() -> None:
    """v4 QSS 包含骨架屏 / 命令面板 / 焦点环规则。"""
    from silo.ui.themes.manager import generate_qss

    qss = generate_qss(MIDNIGHT)
    assert "#Skeleton" in qss
    assert "#commandPalette" in qss
    assert "#errorBanner" in qss
    assert "outline:" in qss  # 焦点环


@pytest.mark.unit
def test_skeleton_colors_contrast() -> None:
    """骨架屏 shimmer 比 base 亮 (保证可见动效)。"""
    from silo.ui.themes.manager import LIGHT_WARM, MIDNIGHT

    def lum(hex_color: str) -> int:
        h = hex_color.lstrip("#")
        return int(h[0:2], 16) + int(h[2:4], 16) + int(h[4:6], 16)

    # 浅色主题: shimmer (白) 应比 base 亮
    assert lum(LIGHT_WARM.skeleton_shimmer) >= lum(LIGHT_WARM.skeleton_base)
    # 深色主题: shimmer 应比 base 亮
    assert lum(MIDNIGHT.skeleton_shimmer) >= lum(MIDNIGHT.skeleton_base)


# ---- 4.6.0: palettes.py 拆分后的模块级回归 ----


@pytest.mark.unit
def test_palettes_module_reexports_match_manager() -> None:
    """palettes.py 与 manager.py 导出的 Palette/配色实例是同一对象 (拆分无分裂)。"""
    from silo.ui.themes import manager, palettes

    assert manager.Palette is palettes.Palette
    assert manager.MIDNIGHT is palettes.MIDNIGHT
    assert manager.DARK is palettes.DARK
    assert manager.LIGHT is palettes.LIGHT
    assert manager.LIGHT_WARM is palettes.LIGHT_WARM
    assert manager.LIGHT_COOL is palettes.LIGHT_COOL


@pytest.mark.unit
def test_palettes_resolve_system_does_not_crash(qapp) -> None:
    """resolve_system_palette 在有 QApplication 时能解析出 DARK 或 LIGHT。"""
    from silo.ui.themes.palettes import DARK, LIGHT, resolve_system_palette

    p = resolve_system_palette()
    assert p in (DARK, LIGHT)


# ---- 新增主题: Solarized Light / Nord ----


@pytest.mark.unit
def test_solarized_theme_defined() -> None:
    """Solarized Light 主题已定义并注册。"""
    assert SOLARIZED.bg == "#FDF6E3"
    assert SOLARIZED.text == "#073642"
    assert SOLARIZED.accent == "#268BD2"
    # 通过 ThemeName 枚举可获取
    assert get_palette(ThemeName.SOLARIZED) is SOLARIZED
    assert get_palette("solarized") is SOLARIZED


@pytest.mark.unit
def test_nord_theme_defined() -> None:
    """Nord 主题已定义并注册。"""
    assert NORD.bg == "#2E3440"
    assert NORD.text == "#ECEFF4"
    assert NORD.accent == "#88C0D0"
    # 通过 ThemeName 枚举可获取
    assert get_palette(ThemeName.NORD) is NORD
    assert get_palette("nord") is NORD


@pytest.mark.unit
def test_new_themes_in_all_themes_and_registry() -> None:
    """新主题已注册到 _THEMES 与 all_themes()。"""
    from silo.ui.themes.palettes import _THEMES

    assert _THEMES[ThemeName.SOLARIZED] is SOLARIZED
    assert _THEMES[ThemeName.NORD] is NORD
    assert all_themes()[ThemeName.SOLARIZED] is SOLARIZED
    assert all_themes()[ThemeName.NORD] is NORD


@pytest.mark.unit
def test_new_themes_have_v4_semantic_fields() -> None:
    """新主题的 v4 语义别名 / 优先级 / 骨架屏色都已填充。"""
    for p in (SOLARIZED, NORD):
        assert p.accent_info, f"{p} 缺 accent_info"
        assert p.accent_warning, f"{p} 缺 accent_warning"
        assert p.priority_high, f"{p} 缺 priority_high"
        assert p.priority_med, f"{p} 缺 priority_med"
        assert p.priority_low, f"{p} 缺 priority_low"
        assert p.skeleton_base, f"{p} 缺 skeleton_base"
        assert p.skeleton_shimmer, f"{p} 缺 skeleton_shimmer"


@pytest.mark.unit
def test_new_themes_generate_distinct_qss() -> None:
    """新主题生成的 QSS 与已有主题不同。"""
    qss_solar = generate_qss(SOLARIZED)
    qss_nord = generate_qss(NORD)
    assert SOLARIZED.bg in qss_solar
    assert NORD.bg in qss_nord
    assert qss_solar != qss_nord
    assert qss_solar != generate_qss(MIDNIGHT)
    assert qss_nord != generate_qss(DARK)


# ---- WCAG AA 对比度审计 ----


def _relative_luminance(hex_color: str) -> float:
    """计算 sRGB 颜色的相对亮度 (WCAG 2.x)。

    仅接受 ``#RRGGBB`` 格式。``rgba(...)`` 等格式返回 0 (用于本测试中不会出现的字段)。
    """
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return 0.0
    r = int(h[0:2], 16) / 255.0
    g = int(h[2:4], 16) / 255.0
    b = int(h[4:6], 16) / 255.0

    def _chan(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def _contrast_ratio(c1: str, c2: str) -> float:
    """WCAG 对比度比值 (1.0 ~ 21.0)。"""
    l1 = _relative_luminance(c1)
    l2 = _relative_luminance(c2)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


# WCAG AA: 普通文字 ≥ 4.5:1
WCAG_AA_THRESHOLD = 4.5


@pytest.mark.unit
def test_all_themes_text_contrast_meets_wcag_aa() -> None:
    """所有主题的 text/bg 与 text_dim/bg 对比度满足 WCAG AA (≥4.5:1)。"""
    from silo.ui.themes.palettes import _THEMES

    failures: list[str] = []
    for name, p in _THEMES.items():
        text_ratio = _contrast_ratio(p.text, p.bg)
        dim_ratio = _contrast_ratio(p.text_dim, p.bg)
        if text_ratio < WCAG_AA_THRESHOLD:
            failures.append(
                f"{name.value}: text={p.text} bg={p.bg} 对比度 {text_ratio:.2f} < 4.5"
            )
        if dim_ratio < WCAG_AA_THRESHOLD:
            failures.append(
                f"{name.value}: text_dim={p.text_dim} bg={p.bg} 对比度 {dim_ratio:.2f} < 4.5"
            )
    assert not failures, "WCAG AA 对比度未达标:\n" + "\n".join(failures)


@pytest.mark.unit
def test_solarized_contrast_ratios() -> None:
    """Solarized Light 对比度审计 (text ~11.9:1, text_dim ~4.97:1)。"""
    text_ratio = _contrast_ratio(SOLARIZED.text, SOLARIZED.bg)
    dim_ratio = _contrast_ratio(SOLARIZED.text_dim, SOLARIZED.bg)
    assert text_ratio >= WCAG_AA_THRESHOLD, f"text 对比度 {text_ratio:.2f}"
    assert dim_ratio >= WCAG_AA_THRESHOLD, f"text_dim 对比度 {dim_ratio:.2f}"


@pytest.mark.unit
def test_nord_contrast_ratios() -> None:
    """Nord 对比度审计 (text ~10.75:1, text_dim ~9.26:1)。"""
    text_ratio = _contrast_ratio(NORD.text, NORD.bg)
    dim_ratio = _contrast_ratio(NORD.text_dim, NORD.bg)
    assert text_ratio >= WCAG_AA_THRESHOLD, f"text 对比度 {text_ratio:.2f}"
    assert dim_ratio >= WCAG_AA_THRESHOLD, f"text_dim 对比度 {dim_ratio:.2f}"
