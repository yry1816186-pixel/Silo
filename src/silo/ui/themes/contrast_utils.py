"""WCAG 对比度计算工具。

实现 WCAG 2.1 相对亮度 + 对比度比值公式, 供:
1. a11y 数值断言测试 (锁住全主题 text/bg 对比度 ≥ 4.5:1)
2. HIGH_CONTRAST 主题设计时验证
3. 焦点环对比度校验 (≥ 3:1)

公式 (WCAG 2.1 §1.4.3):
- 相对亮度 L = 0.2126*R + 0.7152*G + 0.0722*B (R/G/B 经 sRGB 线性化)
- 对比度 = (L_light + 0.05) / (L_dark + 0.05)
"""
from __future__ import annotations

import re


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """把 #RRGGBB / #RGB / rgb() 解析为 (r, g, b) 整数元组。"""
    hex_color = hex_color.strip()
    # rgba(r,g,b,a) / rgb(r,g,b)
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", hex_color)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    # #RRGGBB / #RGB
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = h[0] * 2 + h[1] * 2 + h[2] * 2
    if len(h) != 6:
        raise ValueError(f"无法解析颜色: {hex_color!r}")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _srgb_to_linear(channel: int) -> float:
    """sRGB 单通道 (0-255) → 线性 RGB (0-1)。"""
    c = channel / 255.0
    if c <= 0.03928:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    """计算 WCAG 相对亮度 (0.0 黑 ~ 1.0 白)。"""
    r, g, b = _hex_to_rgb(hex_color)
    return (
        0.2126 * _srgb_to_linear(r)
        + 0.7152 * _srgb_to_linear(g)
        + 0.0722 * _srgb_to_linear(b)
    )


def contrast_ratio(color1: str, color2: str) -> float:
    """计算两色的 WCAG 对比度比值 (1.0 ~ 21.0)。

    Args:
        color1/color2: #RRGGBB / #RGB / rgb() 格式。

    Returns:
        对比度比值, 范围 1.0 (同色) 到 21.0 (黑白)。
    """
    l1 = relative_luminance(color1)
    l2 = relative_luminance(color2)
    light, dark = max(l1, l2), min(l1, l2)
    return (light + 0.05) / (dark + 0.05)


def meets_wcag_aa(color_fg: str, color_bg: str, *, large_text: bool = False) -> bool:
    """是否满足 WCAG 2.1 AA 对比度要求。

    AA 要求:
    - 正常文字 (< 18pt / < 14pt bold): ≥ 4.5:1
    - 大文字 (≥ 18pt / ≥ 14pt bold): ≥ 3:1
    """
    ratio = contrast_ratio(color_fg, color_bg)
    threshold = 3.0 if large_text else 4.5
    return ratio >= threshold


def meets_wcag_aaa(color_fg: str, color_bg: str, *, large_text: bool = False) -> bool:
    """是否满足 WCAG 2.1 AAA 对比度要求 (≥ 7:1 正常 / ≥ 4.5:1 大文字)。"""
    ratio = contrast_ratio(color_fg, color_bg)
    threshold = 4.5 if large_text else 7.0
    return ratio >= threshold


__all__ = [
    "contrast_ratio",
    "meets_wcag_aa",
    "meets_wcag_aaa",
    "relative_luminance",
]
