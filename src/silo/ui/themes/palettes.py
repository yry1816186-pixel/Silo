"""主题配色数据 + 解析 — 从 :mod:`silo.ui.themes.manager` 拆出。

把 :class:`Palette` 数据类、四套配色实例 (MIDNIGHT/DARK/LIGHT_COOL/LIGHT_WARM)、
主题注册表与解析函数 (get_palette/all_themes/next_theme/resolve_system_palette)
从 1105 行的 manager.py 剥离。manager.py 现在只保留设计 token 与 QSS 生成引擎。

拆分边界
    - 本模块: 配色 *数据* 与 *解析逻辑* (无 Qt 依赖, 除 _system_is_dark 探测)。
    - manager.py: 设计 *度量 token* (Tokens) 与 *QSS 引擎* (generate_qss)。
    Palette 类在本模块定义, manager.py 与 widgets 等通过本模块导入, 无循环依赖。
"""

from __future__ import annotations

from dataclasses import dataclass

from silo.core.config import ThemeName


@dataclass(frozen=True, slots=True)
class Palette:
    """主题配色方案 (语义化)。"""

    # ---- 背景层次 (从深到浅, 提供视觉纵深) ----
    bg: str  # 应用主背景 (最深)
    bg_elevated: str  # 浮起表面 (对话框 / 弹层)
    bg_card: str  # 卡片背景
    bg_hover: str  # 悬停反馈
    bg_active: str  # 选中 / 按下
    bg_inset: str  # 凹陷区 (输入框底色, 略深于 bg)

    # ---- 边框 ----
    border: str  # 常规边框
    border_strong: str  # 强调边框 (focus / hover)
    border_subtle: str  # 极弱分隔线

    # ---- 文字层次 ----
    text: str  # 主文字 (最高对比度)
    text_dim: str  # 次要文字
    text_faint: str  # 占位 / 最弱
    text_on_accent: str  # 强调色之上的文字

    # ---- 强调色 ----
    accent: str  # 主强调 (蓝)
    accent_hover: str  # 主强调 hover
    accent_2: str  # 次强调 (青/紫)
    accent_soft: str  # 强调色低饱和背景 (chip / 选中行)

    # ---- 语义色 ----
    red: str  # 高优 / 错误
    red_soft: str
    yellow: str  # 中优 / 警告
    yellow_soft: str
    green: str  # 低优 / 成功
    green_soft: str
    blue: str  # 信息
    blue_soft: str
    pink: str  # 文件 / 特殊

    # ---- 状态 ----
    overlay: str  # 半透明遮罩 (用 rgba)

    # 透明度 (0.0-1.0)
    opacity: float = 0.96

    # ---- 语义别名 (v4.0.0, 替代 settings.py 散落的硬编码 hex) ----
    accent_info: str = ""  # 信息强调 (替代 #3498DB / #5DADE2)
    accent_warning: str = ""  # 警告强调 (替代 #E67E22)
    # 优先级语义色 (替代 🔴🟡🟢 emoji 的着色逻辑)
    priority_high: str = ""  # 高优先级
    priority_med: str = ""  # 中优先级
    priority_low: str = ""  # 低优先级
    # 骨架屏 (v4.0.0 真动效)
    skeleton_base: str = ""  # 骨架底色
    skeleton_shimmer: str = ""  # shimmer 高亮扫过色


# ---------------------------------------------------------------------------
# 四套配色
# ---------------------------------------------------------------------------

MIDNIGHT = Palette(
    bg="#0f1117",
    bg_elevated="#1a1d27",
    bg_card="#1c1f2b",
    bg_hover="#252938",
    bg_active="#2d3250",
    bg_inset="#15171f",
    border="#2a2e3c",
    border_strong="#3d4256",
    border_subtle="#222531",
    text="#e4e7f0",
    text_dim="#9ca3b8",
    text_faint="#5a6075",
    text_on_accent="#0f1117",
    accent="#6aa9ff",
    accent_hover="#8bbdff",
    accent_2="#7ee0d0",
    accent_soft="rgba(106, 169, 255, 0.14)",
    red="#ff6b85",
    red_soft="rgba(255, 107, 133, 0.14)",
    yellow="#ffc857",
    yellow_soft="rgba(255, 200, 87, 0.14)",
    green="#5ed99b",
    green_soft="rgba(94, 217, 155, 0.14)",
    blue="#6aa9ff",
    blue_soft="rgba(106, 169, 255, 0.14)",
    pink="#c89bff",
    accent_info="#6aa9ff",
    accent_warning="#ffc857",
    priority_high="#ff6b85",
    priority_med="#ffc857",
    priority_low="#5ed99b",
    skeleton_base="#1c1f2b",
    skeleton_shimmer="#2d3250",
    overlay="rgba(0, 0, 0, 0.55)",
    opacity=0.97,
)

DARK = Palette(
    bg="#16181e",
    bg_elevated="#1e2128",
    bg_card="#21252e",
    bg_hover="#2a2f3a",
    bg_active="#323848",
    bg_inset="#181a20",
    border="#2c313b",
    border_strong="#3f4654",
    border_subtle="#252932",
    text="#dde1ec",
    text_dim="#9aa0b4",
    text_faint="#6b7185",  # v4: 提亮以满足 WCAG AA (原 #5b6175 对比度不足)
    text_on_accent="#16181e",
    accent="#7aa2f7",
    accent_hover="#9bbcff",
    accent_2="#94e2d5",
    accent_soft="rgba(122, 162, 247, 0.14)",
    red="#f38ba8",
    red_soft="rgba(243, 139, 168, 0.14)",
    yellow="#f9e2af",
    yellow_soft="rgba(249, 226, 175, 0.14)",
    green="#a6e3a1",
    green_soft="rgba(166, 227, 161, 0.14)",
    blue="#7aa2f7",
    blue_soft="rgba(122, 162, 247, 0.14)",
    pink="#cba6f7",
    accent_info="#7aa2f7",
    accent_warning="#f9e2af",
    priority_high="#f38ba8",
    priority_med="#f9e2af",
    priority_low="#a6e3a1",
    skeleton_base="#21252e",
    skeleton_shimmer="#323848",
    overlay="rgba(0, 0, 0, 0.5)",
    opacity=0.96,
)

# 原冷调浅色 (保留为别名, 供偏好冷色调的用户)
LIGHT_COOL = Palette(
    bg="#f6f7fa",
    bg_elevated="#ffffff",
    bg_card="#ffffff",
    bg_hover="#f0f2f7",
    bg_active="#e4e8f0",
    bg_inset="#f0f2f7",
    border="#e2e5ec",
    border_strong="#c8ced9",
    border_subtle="#eef0f5",
    text="#1f2330",
    text_dim="#5a6275",
    text_faint="#9aa0b4",
    text_on_accent="#ffffff",
    accent="#2563eb",
    accent_hover="#1d4ed8",
    accent_2="#0891b2",
    accent_soft="rgba(37, 99, 235, 0.10)",
    red="#dc2626",
    red_soft="rgba(220, 38, 38, 0.10)",
    yellow="#d97706",
    yellow_soft="rgba(217, 119, 6, 0.12)",
    green="#16a34a",
    green_soft="rgba(22, 163, 74, 0.10)",
    blue="#2563eb",
    blue_soft="rgba(37, 99, 235, 0.10)",
    pink="#9333ea",
    accent_info="#2563eb",
    accent_warning="#d97706",
    priority_high="#dc2626",
    priority_med="#d97706",
    priority_low="#16a34a",
    skeleton_base="#f0f2f7",
    skeleton_shimmer="#e4e8f0",
    overlay="rgba(15, 17, 23, 0.45)",
    opacity=0.99,
)

# Notion 温暖中性浅色 (v4.0.0 默认 hero 主题)
# 暖灰底 + Notion blue + 文字墨黑 #37352F, 视觉柔和、长时间阅读不疲劳
LIGHT_WARM = Palette(
    bg="#FBFAF7",  # Notion 经典暖白
    bg_elevated="#FFFFFF",
    bg_card="#F7F6F3",  # 卡片略沉, 与 elevated 形成层次
    bg_hover="#F1EFE9",
    bg_active="#E9E5DA",
    bg_inset="#F4F2EC",
    border="#E9E5DA",
    border_strong="#D3CEC0",
    border_subtle="#F0EDE5",
    text="#37352F",  # Notion 墨黑
    text_dim="#6B6963",
    text_faint="#9B9A97",
    text_on_accent="#FFFFFF",
    accent="#2383E2",  # Notion blue
    accent_hover="#0B6BCB",
    accent_2="#9065B0",  # Notion 紫
    accent_soft="rgba(35, 131, 226, 0.10)",
    red="#E03E3E",
    red_soft="rgba(224, 62, 62, 0.10)",
    yellow="#D9730D",
    yellow_soft="rgba(217, 115, 13, 0.12)",
    green="#4F8A6B",
    green_soft="rgba(79, 138, 107, 0.12)",
    blue="#2383E2",
    blue_soft="rgba(35, 131, 226, 0.10)",
    pink="#AD1A72",
    accent_info="#2383E2",
    accent_warning="#D9730D",
    priority_high="#E03E3E",
    priority_med="#D9730D",
    priority_low="#4F8A6B",
    skeleton_base="#F1EFE9",
    skeleton_shimmer="#FFFFFF",
    overlay="rgba(55, 53, 47, 0.32)",
    opacity=0.99,
)

# LIGHT 默认指向温暖中性 (向后兼容: ThemeName.LIGHT 仍是 "light" 枚举值)
LIGHT = LIGHT_WARM


# ---------------------------------------------------------------------------
# 主题注册
# ---------------------------------------------------------------------------

# 深色 / 浅色基础, 用于 system 主题解析
_DARK_BASE: dict[ThemeName, Palette] = {
    ThemeName.MIDNIGHT: MIDNIGHT,
    ThemeName.DARK: DARK,
}
_LIGHT_BASE: dict[ThemeName, Palette] = {
    ThemeName.LIGHT: LIGHT,
}

_THEMES: dict[ThemeName, Palette] = {
    ThemeName.MIDNIGHT: MIDNIGHT,
    ThemeName.DARK: DARK,
    ThemeName.LIGHT: LIGHT,
}


# ---------------------------------------------------------------------------
# 解析逻辑
# ---------------------------------------------------------------------------


def _system_is_dark() -> bool:
    """检测操作系统当前是否为深色模式。"""
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        scheme = QGuiApplication.styleHints().colorScheme()
        return scheme == Qt.ColorScheme.Dark
    except Exception:
        # 兜底: 读注册表 (Windows)
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
        except Exception:
            return True  # 默认深色


def resolve_system_palette() -> Palette:
    """解析 ``system`` 主题: 跟随 OS 暗色/浅色。"""
    return DARK if _system_is_dark() else LIGHT


def get_palette(theme: ThemeName | str) -> Palette:
    """获取主题配色。

    Args:
        theme: 主题名 (枚举或字符串)。``system`` 跟随 OS。

    Returns:
        :class:`Palette`。未知主题回退到 MIDNIGHT。
    """
    try:
        tn = ThemeName(theme)
    except ValueError:
        tn = ThemeName.MIDNIGHT
    if tn == ThemeName.SYSTEM:
        return resolve_system_palette()
    return _THEMES.get(tn, MIDNIGHT)


def all_themes() -> dict[ThemeName, Palette]:
    """返回所有已注册主题 (system 会被解析为当前 OS 方向)。"""
    return {
        ThemeName.MIDNIGHT: MIDNIGHT,
        ThemeName.DARK: DARK,
        ThemeName.LIGHT: LIGHT,
        ThemeName.SYSTEM: resolve_system_palette(),
    }


def next_theme(current: ThemeName | str) -> ThemeName:
    """返回下一个主题 (循环, 跳过 system 以保持稳定的切换体验)。"""
    try:
        tn = ThemeName(current)
    except ValueError:
        tn = ThemeName.MIDNIGHT
    order = [ThemeName.MIDNIGHT, ThemeName.DARK, ThemeName.LIGHT]
    idx = order.index(tn) if tn in order else 0
    return order[(idx + 1) % len(order)]


__all__ = [
    "DARK",
    "LIGHT",
    "LIGHT_COOL",
    "LIGHT_WARM",
    "MIDNIGHT",
    "Palette",
    "all_themes",
    "get_palette",
    "next_theme",
    "resolve_system_palette",
]
