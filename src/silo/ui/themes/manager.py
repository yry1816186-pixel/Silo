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


# v4: 减少动效偏好 (前庭障碍 / 晕动症用户)
# 三态: None=未检测, True=用户要减少动效, False=正常
# 由 prefers_reduced_motion() 首次调用时检测 OS 偏好, 可被 set_reduced_motion 覆盖
_reduced_motion_override: bool | None = None


def prefers_reduced_motion() -> bool:
    """是否启用"减少动效"模式 (前庭障碍用户偏好)。

    检测顺序:
    1. 显式覆盖 (set_reduced_motion / SILO_REDUCED_MOTION 环境变量)
    2. OS 系统偏好 (Windows 动画设置 / macOS 减少动效 / GNOME)
    3. 默认 False

    动画代码应查询本函数, True 时跳过非必要动画 (保留 opacity 过渡,
    去掉位移/缩放/shimmer)。
    """
    global _reduced_motion_override
    import os

    # 1. 环境变量 (测试/无障碍工具用)
    env = os.environ.get("SILO_REDUCED_MOTION", "").lower()
    if env in ("1", "true", "yes"):
        return True
    if env in ("0", "false", "no"):
        return False
    # 2. 显式覆盖
    if _reduced_motion_override is not None:
        return _reduced_motion_override
    # 3. OS 偏好
    return _os_prefers_reduced_motion()


def set_reduced_motion(enabled: bool | None) -> None:
    """显式设置减少动效偏好 (None=恢复 OS 检测)。

    供设置对话框/a11y 入口调用, 持久化由调用方负责。
    """
    global _reduced_motion_override
    _reduced_motion_override = enabled


def _os_prefers_reduced_motion() -> bool:
    """检测 OS 减少动效偏好 (best-effort, 失败返回 False)。"""
    import sys

    try:
        if sys.platform == "win32":
            return _win_prefers_reduced_motion()
        if sys.platform == "darwin":
            return _mac_prefers_reduced_motion()
        return _linux_prefers_reduced_motion()
    except Exception:
        return False


def _win_prefers_reduced_motion() -> bool:  # pragma: no cover - 平台特定
    """Windows: 检查 SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION)。"""
    import ctypes

    # SPI_GETCLIENTAREAANIMATION = 0x1042
    value = ctypes.c_int(0)
    ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
    if ok:
        # value=0 表示关闭动画 → 用户偏好减少动效
        return value.value == 0
    return False


def _mac_prefers_reduced_motion() -> bool:  # pragma: no cover - 平台特定
    """macOS: 读 NSWorkspace.shared.accessibilityDisplayShouldReduceMotion。"""
    import subprocess

    r = subprocess.run(
        ["defaults", "read", "-g", "com.apple.swing.beep.enabled"],
        capture_output=True, text=True, timeout=2,
    )
    # 真实键是 accessibilityDisplayShouldReduceMotion, 用更通用的检测
    r2 = subprocess.run(
        ["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
        capture_output=True, text=True, timeout=2,
    )
    return r2.returncode == 0 and "1" in r2.stdout


def _linux_prefers_reduced_motion() -> bool:  # pragma: no cover - 平台特定
    """Linux GNOME: gsettings org.gnome.desktop interface toolkit-accessibility。"""
    import subprocess

    r = subprocess.run(
        ["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
        capture_output=True, text=True, timeout=2,
    )
    if r.returncode == 0:
        return "false" in r.stdout.lower()
    return False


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


# ---------------------------------------------------------------------------
# Palette / 配色实例 / 解析逻辑已拆至 themes/palettes.py。
# 这里重新导出以保持向后兼容 (大量代码 from silo.ui.themes.manager import Palette)。
# ---------------------------------------------------------------------------
from silo.ui.themes.palettes import (  # noqa: F401, E402  — 有意放在 tokens 定义后
    _DARK_BASE,
    _LIGHT_BASE,
    _THEMES,
    DARK,
    HIGH_CONTRAST,
    LIGHT,
    LIGHT_COOL,
    LIGHT_WARM,
    MIDNIGHT,
    NORD,
    SOLARIZED,
    Palette,
    all_themes,
    get_palette,
    next_theme,
    resolve_system_palette,
)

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
/* v4: 键盘导航焦点环 (J/K 移动时显示, 与鼠标 hover 区分) */
QFrame#card[kb_focused="true"] {{
    border: 2px solid {p.accent};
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
/* 2.2: 覆盖所有可聚焦控件 (含 QTextEdit / QSpinBox / QDoubleSpinBox),
   用 outline 不影响布局尺寸, 颜色用 accent 保证全主题对比度 ≥ 3:1 */
QPushButton:focus, QToolButton:focus, QLineEdit:focus,
QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus, QCheckBox:focus, QRadioButton:focus,
QListWidget:focus, QTabBar:focus, QTabWidget:focus {{
    outline: 2px solid {p.accent};
    outline-offset: 1px;
}}

/* 焦点环颜色用 accent 色, 确保全主题对比度 ≥ 3:1 (深色主题 accent 高亮, 浅色主题 accent 深饱和) */
/* 输入框聚焦时同时加 border 强调 (与 outline 叠加, 视觉更明显) */
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus,
QSpinBox:focus, QDoubleSpinBox:focus {{
    border: 2px solid {p.accent};
}}
QComboBox:focus {{
    border: 2px solid {p.accent};
}}
QTabBar:focus {{
    border: 2px solid {p.accent};
    border-radius: {t.r_sm};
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
    "HIGH_CONTRAST",
    "LIGHT",
    "LIGHT_COOL",
    "LIGHT_WARM",
    "MIDNIGHT",
    "MOTION",
    "NORD",
    "SOLARIZED",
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
    "prefers_reduced_motion",
    "resolve_system_palette",
    "set_reduced_motion",
    "tokens_for_density",
]
