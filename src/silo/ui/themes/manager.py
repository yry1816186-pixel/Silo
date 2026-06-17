"""QSS 主题系统 (替代原项目 themes.py)。

提供四套主题 (dark / light / midnight / system) 通过 Qt Style Sheet 实现。
主题以变量化配色 + design token 定义, 运行时生成 QSS 字符串。

设计 token (v3):
    - 配色 (Palette): 颜色族 + 语义色 + 状态色
    - 排版 (Typography): 字号 / 字重 / 行高
    - 间距 (Spacing): 4/8/12/16/24/32 倍数体系
    - 圆角 (Radius): sm/md/lg/xl
    - 阴影 (Shadow): 用边框 + 微亮模拟 (Qt 无 box-shadow)

与原项目 ``themes.py`` 的对应:
- midnight (原默认) -> 本项目 MIDNIGHT
- compact (原预留) -> 合并到 DARK
- light -> LIGHT
- system -> 跟随操作系统的暗/亮
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from silo.core.config import ThemeName

# ---------------------------------------------------------------------------
# Design tokens (与配色无关的全局度量)
# ---------------------------------------------------------------------------


class DensityMode(StrEnum):
    """信息密度模式 (v4.0.0)。

    - ``comfortable`` (默认): 当前留白, 阅读舒适, 适合屏幕宽敞
    - ``compact``: 间距 ×0.72, 字号略缩, 控件更紧, 适合小屏 / 信息密集场景
    """

    COMFORTABLE = "comfortable"
    COMPACT = "compact"


@dataclass(frozen=True, slots=True)
class MotionTokens:
    """动效 token (v4.0.0): 时长 + 缓动。

    所有时长为毫秒 (ms)。遵循 Material / iOS 的"快速反馈、慢速转场"原则。
    单位 ms 而非 px, 故独立于 :class:`Tokens` 的 spacing 体系。
    """

    dur_instant: int = 80  # 微交互 (颜色变化)
    dur_fast: int = 120  # 悬停 / 小元素入场
    dur_base: int = 200  # 标准过渡 (淡入淡出 / 尺寸)
    dur_slow: int = 320  # 页面转场 / 大元素位移
    dur_skeleton: int = 1400  # 骨架屏 shimmer 周期

    # Qt QEasingCurve 名称 (generate_qss 不直接用, 由动画代码引用)
    ease_out: str = "OutCubic"
    ease_in_out: str = "InOutCubic"
    ease_out_back: str = "OutBack"  # 轻微回弹 (弹出/浮层)
    ease_out_quint: str = "OutQuint"  # 强减速 (重磅入场)


# 动效全局单例 (与主题无关)
MOTION = MotionTokens()


@dataclass(frozen=True, slots=True)
class Tokens:
    """设计 token: 排版 / 间距 / 圆角 / 动效 / 截断。

    所有数值为像素 (px)。spacing 遵循 4 的倍数体系, 让 UI 紧凑而一致。

    v4.0.0 变更:
    - 字体首选改为 Inter + HarmonyOS Sans SC (跨机器一致)
    - 新增 density 字段, 通过 :func:`tokens_for_density` 派生紧凑变体
    - 新增统一截断常量 (消灭散落各处的魔法数 [:20]/[:60]/max_len=34)
    """

    # ---- 密度 (影响 sp_*/h_* 实际取值的缩放) ----
    density: DensityMode = DensityMode.COMFORTABLE

    # ---- 排版 ----
    font_family: str = (
        '"Inter", "HarmonyOS Sans SC", "Microsoft YaHei UI", "PingFang SC", '
        '"Segoe UI Variable", "Segoe UI", system-ui, sans-serif'
    )
    font_mono: str = '"JetBrains Mono", "Cascadia Code", Consolas, monospace'
    fs_xs: int = 11  # 元数据 / hint
    fs_sm: int = 12  # 副文本 / 按钮
    fs_base: int = 13  # 正文
    fs_md: int = 14  # 卡片标题
    fs_lg: int = 16  # 区块标题
    fs_xl: int = 20  # 页面标题
    fw_regular: int = 400
    fw_medium: int = 500
    fw_semibold: int = 600
    fw_bold: int = 700

    # ---- 间距 (4 的倍数) ----
    sp_0: int = 0
    sp_1: int = 4
    sp_2: int = 8
    sp_3: int = 12
    sp_4: int = 16
    sp_5: int = 20
    sp_6: int = 24
    sp_8: int = 32

    # ---- 圆角 ----
    r_xs: int = 4
    r_sm: int = 6
    r_md: int = 8
    r_lg: int = 12
    r_xl: int = 16
    r_full: int = 999

    # ---- 控件高度 ----
    h_sm: int = 26  # 紧凑按钮
    h_md: int = 32  # 标准按钮 / 输入框
    h_lg: int = 38  # 主按钮

    # ---- 截断 (统一各处魔法数 [:20]/[:60]/max_len=34) ----
    truncate_name: int = 20  # 联系人 / 群名
    truncate_detail: int = 80  # 待办详情一行
    truncate_meta: int = 60  # 元数据 (extra 行)
    truncate_status: int = 48  # 状态栏单条消息

    # ---- 图标尺寸预设 ----
    icon_xs: int = 14
    icon_sm: int = 16
    icon_md: int = 20
    icon_lg: int = 24


# 全局单例 token (与主题无关)
TOKENS = Tokens()


def tokens_for_density(density: DensityMode | str, base: Tokens = TOKENS) -> Tokens:
    """按密度模式派生 token。

    compact 模式: 间距 ×0.72, 控件高度 ×0.85, 字号 -1。配色/字体不变。
    """
    try:
        d = DensityMode(density)
    except ValueError:
        d = DensityMode.COMFORTABLE
    if d == DensityMode.COMFORTABLE:
        return base

    # compact: 缩放间距 / 高度 / 字号 (圆角与截断保留)
    def sp(v: int) -> int:
        return max(0, round(v * 0.72))

    def h(v: int) -> int:
        return max(0, round(v * 0.85))

    def fs(v: int) -> int:
        return max(9, v - 1)

    return replace(
        base,
        density=d,
        sp_1=sp(base.sp_1),
        sp_2=sp(base.sp_2),
        sp_3=sp(base.sp_3),
        sp_4=sp(base.sp_4),
        sp_5=sp(base.sp_5),
        sp_6=sp(base.sp_6),
        sp_8=sp(base.sp_8),
        h_sm=h(base.h_sm),
        h_md=h(base.h_md),
        h_lg=h(base.h_lg),
        fs_xs=fs(base.fs_xs),
        fs_sm=fs(base.fs_sm),
        fs_base=fs(base.fs_base),
        fs_md=fs(base.fs_md),
        fs_lg=fs(base.fs_lg),
        fs_xl=fs(base.fs_xl),
    )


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


# ---------------------------------------------------------------------------
# QSS 生成
# ---------------------------------------------------------------------------


def _hex_alpha(hex_color: str, alpha: int) -> str:
    """给 ``#RRGGBB`` 颜色叠加透明度, 返回 ``rgba(...)``。"""
    if hex_color.startswith("rgba") or hex_color.startswith("rgb("):
        return hex_color
    h = hex_color.lstrip("#")
    if len(h) != 6:
        return hex_color
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha / 100:.2f})"


def generate_qss(palette: Palette, tokens: Tokens = TOKENS) -> str:
    """根据配色生成完整 QSS 样式表。

    Args:
        palette: :class:`Palette` 配色。
        tokens: 设计度量 token。

    Returns:
        QSS 字符串, 可用 ``QApplication.setStyleSheet()`` 应用。
    """
    p = palette
    t = tokens
    return f"""
/* === 思路 Silo 全局样式 === */

QWidget {{
    background-color: {p.bg};
    color: {p.text};
    font-family: {t.font_family};
    font-size: {t.fs_base}px;
}}

/* 顶层窗口 */
QMainWindow, QDialog {{
    background-color: {p.bg};
}}

/* ---- 滚动条 (细而克制) ---- */
QScrollArea {{
    background-color: transparent;
    border: none;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
    border: none;
}}
QScrollBar::handle:vertical {{
    background: {p.border_strong};
    border-radius: {t.r_full};
    min-height: 32px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p.text_faint};
}}
QScrollBar::handle:vertical:pressed {{
    background: {p.accent};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
    background: none;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
    border: none;
}}
QScrollBar::handle:horizontal {{
    background: {p.border_strong};
    border-radius: {t.r_full};
    min-width: 32px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p.text_faint};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
    background: none;
}}

/* ---- 卡片 ---- */
QFrame#card {{
    background-color: {p.bg_card};
    border: 1px solid {p.border};
    border-radius: {t.r_md};
}}
QFrame#card:hover {{
    border-color: {p.border_strong};
    background-color: {p.bg_hover};
}}
QFrame#card[selected="true"] {{
    border-color: {p.accent};
    background-color: {p.accent_soft};
}}

/* 首屏总览指标 */
QFrame#overview {{
    background-color: transparent;
    border: none;
}}
QFrame#metric {{
    background-color: {p.bg_inset};
    border: 1px solid {p.border_subtle};
    border-radius: {t.r_sm};
}}
QFrame#metric:hover {{
    border-color: {p.border};
    background-color: {p.bg_card};
}}

/* 凹陷分隔块 */
QFrame#inset {{
    background-color: {p.bg_inset};
    border: 1px solid {p.border_subtle};
    border-radius: {t.r_md};
}}

/* ---- 按钮 (四种层级) ---- */
QPushButton {{
    background-color: {p.bg_card};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_sm};
    padding: 6px 14px;
    min-height: {t.h_md - 12}px;
    font-size: {t.fs_sm}px;
}}
QPushButton:hover {{
    background-color: {p.bg_hover};
    border-color: {p.border_strong};
}}
QPushButton:pressed {{
    background-color: {p.bg_active};
}}
QPushButton:disabled {{
    color: {p.text_faint};
    background-color: transparent;
    border-color: {p.border_subtle};
}}

/* 主按钮 */
QPushButton#primary {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border: none;
    font-weight: {t.fw_semibold};
}}
QPushButton#primary:hover {{
    background-color: {p.accent_hover};
}}
QPushButton#primary:pressed {{
    background-color: {p.accent};
}}
QPushButton#primary:disabled {{
    background-color: {p.border};
    color: {p.text_faint};
}}

/* 危险按钮 */
QPushButton#danger {{
    color: {p.red};
    border-color: {p.red};
    background: transparent;
}}
QPushButton#danger:hover {{
    background-color: {p.red};
    color: {p.text_on_accent};
    border-color: {p.red};
}}

/* 幽灵按钮 (无边框, 仅 hover 反馈) */
QPushButton#ghost {{
    background: transparent;
    border: none;
    color: {p.text_dim};
    padding: 6px 10px;
}}
QPushButton#ghost:hover {{
    background-color: {p.bg_hover};
    color: {p.text};
    border-radius: {t.r_sm};
}}

/* 图标按钮 (32x32 方块, 用于工具栏) */
QPushButton#iconBtn {{
    background: transparent;
    border: none;
    border-radius: {t.r_sm};
    padding: 0px;
    min-width: 32px;
    min-height: 32px;
    max-width: 32px;
    max-height: 32px;
    font-size: {t.fs_md}px;
}}
QPushButton#iconBtn:hover {{
    background-color: {p.bg_hover};
}}
QPushButton#iconBtn:pressed {{
    background-color: {p.bg_active};
}}

/* ---- 标签 ---- */
QLabel {{
    background: transparent;
    border: none;
}}
QLabel#pageTitle {{
    font-size: {t.fs_xl}px;
    font-weight: {t.fw_bold};
    color: {p.text};
}}
QLabel#title {{
    font-size: {t.fs_lg}px;
    font-weight: {t.fw_bold};
    color: {p.text};
}}
QLabel#section {{
    font-size: {t.fs_sm}px;
    font-weight: {t.fw_semibold};
    color: {p.text_dim};
    letter-spacing: 0.3px;
    padding-top: {t.sp_2}px;
}}
QLabel#dim {{
    color: {p.text_dim};
    font-size: {t.fs_sm}px;
}}
QLabel#faint {{
    color: {p.text_faint};
    font-size: {t.fs_xs}px;
}}
QLabel#caption {{
    color: {p.text_faint};
    font-size: {t.fs_xs}px;
}}
QLabel#accentText {{
    color: {p.accent};
    font-weight: {t.fw_semibold};
}}

/* ---- 输入框 ---- */
QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox {{
    background-color: {p.bg_inset};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_sm};
    padding: 7px 10px;
    selection-background-color: {p.accent};
    selection-color: {p.text_on_accent};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus {{
    border-color: {p.accent};
    background-color: {p.bg_card};
}}
QLineEdit:disabled, QTextEdit:disabled {{
    color: {p.text_faint};
    background-color: {p.bg};
}}
QLineEdit[placeholderText]:!focus {{
    color: {p.text_faint};
}}

/* ---- 下拉框 ---- */
QComboBox {{
    background-color: {p.bg_inset};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_sm};
    padding: 6px 10px;
    min-height: {t.h_md - 14}px;
}}
QComboBox:hover {{
    border-color: {p.border_strong};
}}
QComboBox:focus {{
    border-color: {p.accent};
}}
QComboBox::drop-down {{
    border: none;
    width: 24px;
}}
QComboBox::down-arrow {{
    image: none;
    width: 0px;
    height: 0px;
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 5px solid {p.text_dim};
    margin-right: 8px;
}}
QComboBox QAbstractItemView {{
    background-color: {p.bg_elevated};
    color: {p.text};
    selection-background-color: {p.accent_soft};
    selection-color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_sm};
    padding: 4px;
    outline: none;
}}

/* ---- 复选框 / 单选 ---- */
QCheckBox, QRadioButton {{
    color: {p.text};
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 16px;
    height: 16px;
    border: 1.5px solid {p.border_strong};
    background: {p.bg_inset};
}}
QCheckBox::indicator {{
    border-radius: {t.r_xs};
}}
QRadioButton::indicator {{
    border-radius: {t.r_full};
}}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{
    border-color: {p.accent};
}}
QCheckBox::indicator:checked {{
    background: {p.accent};
    border-color: {p.accent};
}}
QRadioButton::indicator:checked {{
    background: {p.accent};
    border: 4px solid {p.bg_inset};
    border-color: {p.accent};
}}

/* ---- 分组框 ---- */
QGroupBox {{
    background-color: {p.bg_card};
    border: 1px solid {p.border};
    border-radius: {t.r_md};
    margin-top: {t.sp_4}px;
    padding-top: {t.sp_3}px;
    font-weight: {t.fw_semibold};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: {t.sp_3}px;
    padding: 0 {t.sp_2}px;
    color: {p.text_dim};
}}

/* ---- 工具按钮 ---- */
QToolButton {{
    background: transparent;
    border: none;
    padding: 4px;
    border-radius: {t.r_sm};
}}
QToolButton:hover {{
    background: {p.bg_hover};
}}
QToolButton:pressed {{
    background: {p.bg_active};
}}
QToolButton:checked {{
    background: {p.accent_soft};
}}

/* ---- Tab (主窗口侧栏导航复用) ---- */
QTabWidget::pane {{
    border: none;
    background: transparent;
}}
QTabBar {{
    background: transparent;
}}
QTabBar::tab {{
    background: transparent;
    color: {p.text_dim};
    border: none;
    border-bottom: 2px solid transparent;
    padding: 8px 14px;
    font-weight: {t.fw_medium};
}}
QTabBar::tab:hover {{
    color: {p.text};
    background: {p.bg_hover};
    border-top-left-radius: {t.r_sm};
    border-top-right-radius: {t.r_sm};
}}
QTabBar::tab:selected {{
    color: {p.accent};
    border-bottom: 2px solid {p.accent};
}}

/* ---- 分隔线 ---- */
QFrame#separator {{
    background-color: {p.border_subtle};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* ---- 进度条 ---- */
QProgressBar {{
    background-color: {p.bg_inset};
    border: none;
    border-radius: {t.r_full};
    text-align: center;
    color: {p.text};
    min-height: 8px;
    max-height: 8px;
    font-size: 0px;
}}
QProgressBar::chunk {{
    background-color: {p.accent};
    border-radius: {t.r_full};
}}

/* ---- 列表 ---- */
QListWidget {{
    background-color: {p.bg_inset};
    border: 1px solid {p.border};
    border-radius: {t.r_sm};
    outline: none;
    padding: 2px;
}}
QListWidget::item {{
    color: {p.text};
    padding: 6px 8px;
    border-radius: {t.r_xs};
}}
QListWidget::item:hover {{
    background-color: {p.bg_hover};
}}
QListWidget::item:selected {{
    background-color: {p.accent_soft};
    color: {p.text};
}}

/* ---- 提示气泡 (Toast) ---- */
QFrame#toast {{
    background-color: {p.bg_elevated};
    border: 1px solid {p.border_strong};
    border-radius: {t.r_md};
}}
QFrame#toast[severity="success"] {{ border-color: {p.green}; }}
QFrame#toast[severity="error"]   {{ border-color: {p.red}; }}
QFrame#toast[severity="info"]    {{ border-color: {p.accent}; }}
QFrame#toast[severity="warning"] {{ border-color: {p.yellow}; }}

/* ---- 聊天气泡 (AI 助手 / 上下文) ---- */
QFrame#user_bubble {{
    background-color: {p.accent};
    color: {p.text_on_accent};
    border-radius: {t.r_lg};
}}
QFrame#ai_bubble {{
    background-color: {p.bg_card};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_lg};
}}
QFrame#msg_mine {{
    background-color: {p.accent_soft};
    color: {p.text};
    border-radius: {t.r_md};
}}
QFrame#msg_other {{
    background-color: {p.bg_card};
    color: {p.text};
    border: 1px solid {p.border};
    border-radius: {t.r_md};
}}
QFrame#msg_highlight {{
    background-color: {p.yellow_soft};
    color: {p.text};
    border: 1px solid {p.yellow};
    border-radius: {t.r_md};
}}

/* ---- Tooltip ---- */
QToolTip {{
    background-color: {p.bg_elevated};
    color: {p.text};
    border: 1px solid {p.border_strong};
    border-radius: {t.r_xs};
    padding: 5px 8px;
    font-size: {t.fs_xs}px;
}}

/* ---- 菜单 (右键 / 操作菜单) ---- */
QMenu {{
    background-color: {p.bg_elevated};
    border: 1px solid {p.border_strong};
    border-radius: {t.r_sm};
    padding: 4px;
}}
QMenu::item {{
    color: {p.text};
    padding: 6px 22px 6px 14px;
    border-radius: {t.r_xs};
}}
QMenu::item:selected {{
    background-color: {p.accent_soft};
}}
QMenu::separator {{
    height: 1px;
    background: {p.border_subtle};
    margin: 4px 6px;
}}
QMenu::icon {{
    padding-left: 8px;
}}

/* ---- 骨架屏 (v4.0.0, 真动效由 Skeleton widget 提供 shimmer) ---- */
QFrame#Skeleton {{
    background-color: {p.skeleton_base};
    border: none;
    border-radius: {t.r_sm};
}}

/* ---- 可访问性: 键盘焦点环 (v4.0.0) ---- */
/* 仅在键盘聚焦时显示, 鼠标点击不触发 (Qt 用 :focus 兼顾, 此处用 outline) */
QPushButton:focus, QToolButton:focus, QLineEdit:focus,
QComboBox:focus, QCheckBox:focus, QRadioButton:focus,
QListWidget:focus, QTabBar:focus {{
    outline: 2px solid {p.accent};
    outline-offset: 1px;
}}

/* ---- 命令面板 (v4.0.0 ⌘K) ---- */
QFrame#commandPalette {{
    background-color: {p.bg_elevated};
    border: 1px solid {p.border_strong};
    border-radius: {t.r_lg};
}}
QFrame#cmdItem {{
    background: transparent;
    border: none;
    border-radius: {t.r_sm};
    padding: {t.sp_2}px {t.sp_3}px;
}}
QFrame#cmdItem:hover, QFrame#cmdItem[selected="true"] {{
    background-color: {p.accent_soft};
}}
QFrame#cmdItem[group="header"] {{
    background: transparent;
}}
QLabel#cmdItemTitle {{
    color: {p.text};
    font-size: {t.fs_base}px;
}}
QLabel#cmdItemHint {{
    color: {p.text_faint};
    font-size: {t.fs_xs}px;
}}
QLabel#cmdItemShortcut {{
    color: {p.text_dim};
    font-size: {t.fs_xs}px;
    font-family: {t.font_mono};
}}

/* ---- 错误横幅 (v4.0.0, 替代截断 toast) ---- */
QFrame#errorBanner {{
    background-color: {p.red_soft};
    border: 1px solid {p.red};
    border-radius: {t.r_sm};
}}
QFrame#errorBanner QLabel#errText {{
    color: {p.red};
}}
QFrame#errorBanner QLabel#errDetail {{
    color: {p.text_dim};
    font-size: {t.fs_xs}px;
}}
""".strip()


def get_qss(theme: ThemeName | str) -> str:
    """便捷: 主题名 -> QSS 字符串。"""
    return generate_qss(get_palette(theme))


__all__ = [
    "DARK",
    "LIGHT",
    "LIGHT_COOL",
    "LIGHT_WARM",
    "MIDNIGHT",
    "MOTION",
    "TOKENS",
    "DensityMode",
    "MotionTokens",
    "Palette",
    "Tokens",
    "all_themes",
    "generate_qss",
    "get_palette",
    "get_qss",
    "next_theme",
    "resolve_system_palette",
    "tokens_for_density",
]
