"""QSS 主题系统 (替代原项目 themes.py)。

提供三套主题 (dark / light / midnight) 通过 Qt Style Sheet 实现。
主题以变量化配色定义, 运行时生成 QSS 字符串。

与原项目 ``themes.py`` 的对应:
- midnight (原默认) -> 本项目 MIDNIGHT
- compact (原预留) -> 合并到 DARK
- light -> LIGHT
"""

from __future__ import annotations

from dataclasses import dataclass

from silo.core.config import ThemeName


@dataclass(frozen=True, slots=True)
class Palette:
    """主题配色方案。"""

    # 背景
    bg: str  # 主背景
    bg_card: str  # 卡片背景
    bg_hover: str  # 悬停背景
    bg_bar: str  # 悬浮条背景

    # 边框
    border: str
    bar_border: str

    # 文字
    text: str  # 主文字
    text_dim: str  # 次要文字
    text_faint: str  # 最弱文字

    # 强调色
    accent: str  # 主强调 (蓝)
    accent_2: str  # 次强调 (青)

    # 语义色
    red: str  # 高优 / 错误
    yellow: str  # 中优 / 警告
    green: str  # 低优 / 成功
    pink: str  # 文件

    # 透明度 (0.0-1.0)
    opacity: float = 0.95


# ---------------------------------------------------------------------------
# 三套配色
# ---------------------------------------------------------------------------

MIDNIGHT = Palette(
    bg="#1a1b26",
    bg_card="#24283b",
    bg_hover="#2d3250",
    bg_bar="#16161e",
    border="#3b4261",
    bar_border="#565f89",
    text="#c0caf5",
    text_dim="#9aa5ce",
    text_faint="#565f89",
    accent="#7aa2f7",
    accent_2="#7dcfff",
    red="#f7768e",
    yellow="#e0af68",
    green="#9ece6a",
    pink="#bb9af7",
    opacity=0.96,
)

DARK = Palette(
    bg="#1e1e2e",
    bg_card="#2a2b3d",
    bg_hover="#353650",
    bg_bar="#181825",
    border="#45475a",
    bar_border="#585b70",
    text="#cdd6f4",
    text_dim="#a6adc8",
    text_faint="#6c7086",
    accent="#89b4fa",
    accent_2="#94e2d5",
    red="#f38ba8",
    yellow="#f9e2af",
    green="#a6e3a1",
    pink="#cba6f7",
    opacity=0.95,
)

LIGHT = Palette(
    bg="#fafafa",
    bg_card="#ffffff",
    bg_hover="#f0f0f5",
    bg_bar="#f5f5f8",
    border="#e0e0e8",
    bar_border="#c0c0d0",
    text="#2c2c3a",
    text_dim="#606070",
    text_faint="#a0a0b0",
    accent="#2563eb",
    accent_2="#0891b2",
    red="#dc2626",
    yellow="#d97706",
    green="#16a34a",
    pink="#9333ea",
    opacity=0.98,
)


# ---------------------------------------------------------------------------
# 主题注册
# ---------------------------------------------------------------------------


_THEMES: dict[ThemeName, Palette] = {
    ThemeName.MIDNIGHT: MIDNIGHT,
    ThemeName.DARK: DARK,
    ThemeName.LIGHT: LIGHT,
}


def get_palette(theme: ThemeName | str) -> Palette:
    """获取主题配色。

    Args:
        theme: 主题名 (枚举或字符串)。

    Returns:
        :class:`Palette`。未知主题回退到 MIDNIGHT。
    """
    try:
        tn = ThemeName(theme)
    except ValueError:
        tn = ThemeName.MIDNIGHT
    return _THEMES.get(tn, MIDNIGHT)


def all_themes() -> dict[ThemeName, Palette]:
    """返回所有主题。"""
    return dict(_THEMES)


def next_theme(current: ThemeName | str) -> ThemeName:
    """返回下一个主题 (循环)。"""
    try:
        tn = ThemeName(current)
    except ValueError:
        tn = ThemeName.MIDNIGHT
    order = [ThemeName.MIDNIGHT, ThemeName.DARK, ThemeName.LIGHT]
    idx = order.index(tn)
    return order[(idx + 1) % len(order)]


# ---------------------------------------------------------------------------
# QSS 生成
# ---------------------------------------------------------------------------


def generate_qss(palette: Palette) -> str:
    """根据配色生成完整 QSS 样式表。

    Args:
        palette: :class:`Palette` 配色。

    Returns:
        QSS 字符串, 可用 ``QApplication.setStyleSheet()`` 应用。
    """
    return f"""
/* === 思路 Silo 全局样式 === */

QWidget {{
    background-color: {palette.bg};
    color: {palette.text};
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}}

/* 主窗口 */
QMainWindow, QDialog {{
    background-color: {palette.bg};
}}

/* 滚动区域 */
QScrollArea {{
    background-color: {palette.bg};
    border: none;
}}

QScrollBar:vertical {{
    background: {palette.bg};
    width: 8px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: {palette.border};
    border-radius: 4px;
    min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{
    background: {palette.accent};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

/* 卡片 */
QFrame#card {{
    background-color: {palette.bg_card};
    border: 1px solid {palette.border};
    border-radius: 8px;
}}
QFrame#card:hover {{
    border-color: {palette.accent};
}}

/* 按钮 */
QPushButton {{
    background-color: {palette.bg_card};
    color: {palette.text};
    border: 1px solid {palette.border};
    border-radius: 6px;
    padding: 6px 14px;
    min-height: 20px;
}}
QPushButton:hover {{
    background-color: {palette.bg_hover};
    border-color: {palette.accent};
}}
QPushButton:pressed {{
    background-color: {palette.border};
}}
QPushButton#primary {{
    background-color: {palette.accent};
    color: {palette.bg};
    border: none;
    font-weight: bold;
}}
QPushButton#primary:hover {{
    background-color: {palette.accent_2};
}}
QPushButton#danger {{
    color: {palette.red};
    border-color: {palette.red};
}}
QPushButton#danger:hover {{
    background-color: {palette.red};
    color: {palette.bg};
}}

/* 标签 */
QLabel#title {{
    font-size: 16px;
    font-weight: bold;
    color: {palette.accent};
}}
QLabel#section {{
    font-size: 12px;
    font-weight: bold;
    color: {palette.accent_2};
}}
QLabel#dim {{
    color: {palette.text_dim};
}}
QLabel#faint {{
    color: {palette.text_faint};
}}

/* 输入框 */
QLineEdit, QTextEdit, QPlainTextEdit {{
    background-color: {palette.bg_card};
    color: {palette.text};
    border: 1px solid {palette.border};
    border-radius: 6px;
    padding: 6px 8px;
}}
QLineEdit:focus, QTextEdit:focus {{
    border-color: {palette.accent};
}}

/* 下拉框 */
QComboBox {{
    background-color: {palette.bg_card};
    color: {palette.text};
    border: 1px solid {palette.border};
    border-radius: 6px;
    padding: 6px 10px;
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox QAbstractItemView {{
    background-color: {palette.bg_card};
    color: {palette.text};
    selection-background-color: {palette.accent};
    border: 1px solid {palette.border};
}}

/* 复选框 */
QCheckBox {{
    color: {palette.text};
    spacing: 8px;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border: 1px solid {palette.border};
    border-radius: 3px;
    background: {palette.bg_card};
}}
QCheckBox::indicator:checked {{
    background: {palette.accent};
    border-color: {palette.accent};
}}

/* 工具按钮 */
QToolButton {{
    background: transparent;
    border: none;
    padding: 4px;
    border-radius: 4px;
}}
QToolButton:hover {{
    background: {palette.bg_hover};
}}

/* 分组分隔线 */
QFrame#separator {{
    background-color: {palette.border};
    max-height: 1px;
}}

/* 进度条 */
QProgressBar {{
    background-color: {palette.bg_card};
    border: 1px solid {palette.border};
    border-radius: 4px;
    text-align: center;
    color: {palette.text};
}}
QProgressBar::chunk {{
    background-color: {palette.accent};
    border-radius: 3px;
}}

/* 提示 */
QToolTip {{
    background-color: {palette.bg_card};
    color: {palette.text};
    border: 1px solid {palette.border};
    border-radius: 4px;
    padding: 4px;
}}
""".strip()


def get_qss(theme: ThemeName | str) -> str:
    """便捷: 主题名 -> QSS 字符串。"""
    return generate_qss(get_palette(theme))


__all__ = [
    "DARK",
    "LIGHT",
    "MIDNIGHT",
    "Palette",
    "all_themes",
    "generate_qss",
    "get_palette",
    "get_qss",
    "next_theme",
]
