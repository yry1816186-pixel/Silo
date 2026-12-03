"""图标系统 (v4.0.0): SVG 图标加载 + 主题着色。

替代全项目的 emoji-as-icon。核心能力:
- :func:`render_icon_pixmap`: 读取 SVG → 注入 palette 色 → 渲染 QPixmap (带 DPR 高清)
- :class:`IconLabel`: 显示单个着色图标的 QLabel
- :class:`IconButton`: 图标按钮 (替代顶栏 🎨🔄🤖⚙️ emoji 按钮)
- :func:`recolor_svg`: 纯字符串层着色 (供命令面板 / 富文本复用)

设计:
- SVG 源文件用 ``stroke="currentColor"`` 占位 (Lucide 约定)
- 渲染时把 ``currentColor`` 替换为目标 hex 色, ``__ACCENT__``/``__SUB__``
  替换为插图主/次色
- 渲染尺寸按 devicePixelRatio 放大, 避免高 DPI 模糊
- 缺失图标 fail-loud (FileNotFoundError), 不静默回退 emoji
- 着色结果按 (name, color, size, dpr) LRU 缓存, 主题切换时清空

线程安全: 仅在 GUI 主线程使用 (QPixmap 受限)。着色缓存有锁。
"""

from __future__ import annotations

import logging
import re
import threading
from functools import lru_cache

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QLabel, QPushButton

from silo.ui.resources import ICONS_DIR, resource_text
from silo.ui.themes.manager import TOKENS, Palette

log = logging.getLogger(__name__)

__all__ = [
    "ICON_NAMES",
    "IconButton",
    "IconLabel",
    "clear_icon_cache",
    "icon_names",
    "recolor_svg",
    "render_icon_pixmap",
    "render_illustration_svg",
]


# ---------------------------------------------------------------------------
# SVG 着色 (纯字符串层)
# ---------------------------------------------------------------------------

_CURRENT_COLOR_RE = re.compile(r"currentColor")
_ACCENT_PLACEHOLDER_RE = re.compile(r"__ACCENT__")
_SUB_PLACEHOLDER_RE = re.compile(r"__SUB__")


def recolor_svg(
    svg: str,
    *,
    color: str = "",
    accent: str = "",
    sub: str = "",
) -> str:
    """替换 SVG 中的颜色占位符。

    Args:
        svg: 原始 SVG 文本 (含 ``currentColor`` / ``__ACCENT__`` / ``__SUB__``)
        color: 替换 ``currentColor`` 的 hex/rgba 色; 空则不替换
        accent: 替换 ``__ACCENT__`` (插图主色)
        sub: 替换 ``__SUB__`` (插图次色)

    Returns:
        着色后的 SVG 文本。
    """
    out = svg
    if color:
        out = _CURRENT_COLOR_RE.sub(color, out)
    if accent:
        out = _ACCENT_PLACEHOLDER_RE.sub(accent, out)
    if sub:
        out = _SUB_PLACEHOLDER_RE.sub(sub, out)
    return out


# ---------------------------------------------------------------------------
# 图标清单 (白名单, 与 resources/icons/*.svg 一一对应)
# ---------------------------------------------------------------------------


# 由 fetch_icons.py 生成的图标名集合。运行时从磁盘列举, 保证与实际文件一致。
@lru_cache(maxsize=1)
def _scan_icon_names() -> frozenset[str]:
    try:
        return frozenset(p.stem for p in ICONS_DIR.glob("*.svg"))
    except OSError:
        return frozenset()


def icon_names() -> frozenset[str]:
    """已打包的图标名集合 (供校验 / 命令面板列出)。"""
    return _scan_icon_names()


# 便于 ``from silo.ui.widgets.icon import ICON_NAMES`` 的兼容别名
ICON_NAMES: frozenset[str] = _scan_icon_names()


# ---------------------------------------------------------------------------
# 像素渲染 (DPR 感知)
# ---------------------------------------------------------------------------

_render_lock = threading.Lock()


@lru_cache(maxsize=256)
def _render_cached(name: str, color: str, size: int, dpr: float) -> bytes:
    """渲染并返回 PNG bytes (可哈希缓存)。

    缓存键: (图标名, 颜色, 尺寸, DPR)。主题切换颜色变化即 miss, 自动重渲。
    """
    svg = resource_text("icons", f"{name}.svg")
    colored = recolor_svg(svg, color=color)
    renderer = QSvgRenderer(colored.encode("utf-8"))
    if not renderer.isValid():
        raise ValueError(f"SVG 无效: {name}.svg (color={color})")
    phys = round(size * dpr)
    pix = QPixmap(phys, phys)
    pix.fill(Qt.GlobalColor.transparent)
    from PySide6.QtGui import QPainter

    painter = QPainter(pix)
    try:
        renderer.render(painter)
    finally:
        painter.end()
    pix.setDevicePixelRatio(dpr)
    # 缓存为 PNG bytes (QPixmap 本身不可哈希)
    from PySide6.QtCore import QBuffer, QByteArray

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    pix.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def render_icon_pixmap(
    name: str,
    *,
    color: str = "",
    size: int | None = None,
    palette: Palette | None = None,
) -> QPixmap:
    """渲染一个着色图标为 :class:`QPixmap` (DPR 高清)。

    Args:
        name: 图标名 (对应 ``resources/icons/<name>.svg``)
        color: 描边色 (hex/rgba)。空则用 palette.text。
        size: 像素尺寸。None 用 :data:`Tokens.icon_md` (20px)。
        palette: 主题配色 (取默认色用)。None 用当前应用 palette。

    Returns:
        :class:`QPixmap`。缺失图标抛 :class:`FileNotFoundError`。
    """
    if palette is None:
        from PySide6.QtGui import QGuiApplication

        pal = QGuiApplication.palette()
        color = color or pal.windowText().color().name()
    else:
        color = color or palette.text
    if size is None:
        size = TOKENS.icon_md

    from PySide6.QtGui import QGuiApplication

    dpr = (
        QGuiApplication.primaryScreen().devicePixelRatio()
        if QGuiApplication.primaryScreen()
        else 1.0
    )
    with _render_lock:
        png = _render_cached(name, color, size, dpr)
    pix = QPixmap()
    pix.loadFromData(png, "PNG")
    return pix


def render_illustration_svg(
    name: str,
    *,
    palette: Palette,
) -> str:
    """读取空状态插图 SVG, 按主题注入 __ACCENT__ / __SUB__ 色。

    用于 :class:`~silo.ui.widgets.common.EmptyState`。

    Args:
        name: 插图名 (``empty-todos`` / ``empty-files`` / ...), 不含扩展名
        palette: 主题配色

    Returns:
        着色后的完整 SVG 文本 (可直接喂 QSvgRenderer)。
    """
    svg = resource_text("illustrations", f"{name}.svg")
    return recolor_svg(svg, accent=palette.accent, sub=palette.border_strong)


# ---------------------------------------------------------------------------
# Widget: IconLabel / IconButton
# ---------------------------------------------------------------------------


class IconLabel(QLabel):
    """显示单个着色 SVG 图标的标签。

    用法::

        lbl = IconLabel("refresh", size=20, palette=p)
        lbl.update_color(p.accent)   # 主题切换 / 状态变化时重着色

    属性:
        _name: 图标名
        _size: 尺寸 (px)
        _color: 当前描边色
    """

    def __init__(
        self,
        name: str,
        *,
        size: int | None = None,
        color: str = "",
        palette: Palette | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._name = name
        self._size = size or TOKENS.icon_md
        if palette is None:
            self._color = color or "#37352F"
        else:
            self._color = color or palette.text
        self._palette = palette
        self.setFixedSize(self._size, self._size)
        self.setScaledContents(False)
        self._refresh()

    def _refresh(self) -> None:
        pix = render_icon_pixmap(
            self._name, color=self._color, size=self._size, palette=self._palette
        )
        self.setPixmap(pix)

    def update_color(self, color: str) -> None:
        """改色重渲 (主题切换 / hover / 选中)。"""
        if color == self._color:
            return
        self._color = color
        self._refresh()

    def update_palette(self, palette: Palette) -> None:
        """主题切换时重渲 (用 palette.text 默认色)。"""
        self._palette = palette
        self._refresh()


class IconButton(QPushButton):
    """图标按钮 (替代顶栏 emoji 按钮)。

    内部用 :class:`IconLabel` 渲染图标, 支持 hover/pressed/disabled 着色。
    自动设置 accessibleName (可访问性)。

    用法::

        btn = IconButton("refresh", size=20, palette=p, tooltip="刷新")
        btn.update_palette(new_palette)
    """

    def __init__(
        self,
        name: str,
        *,
        size: int | None = None,
        color: str = "",
        palette: Palette | None = None,
        tooltip: str = "",
        accessible_name: str = "",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("iconBtn")
        self._name = name
        self._size = size or TOKENS.icon_md
        self._palette = palette
        self._base_color = color or (palette.text if palette else "#37352F")
        self._icon_label = IconLabel(name, size=self._size, color=self._base_color, palette=palette)
        # 把 icon label 嵌进 button
        layout = self._make_layout()
        layout.addWidget(self._icon_label)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self.setFixedSize(self._size + 12, self._size + 12)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        if tooltip:
            self.setToolTip(tooltip)
        self.setAccessibleName(accessible_name or tooltip or name)

    def _make_layout(self):
        # 局部 import 避免模块级 Qt 依赖
        from PySide6.QtWidgets import QHBoxLayout

        lay = QHBoxLayout()
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return lay

    def update_palette(self, palette: Palette) -> None:
        """主题切换时重渲图标 (保持当前着色逻辑)。"""
        self._palette = palette
        self._base_color = palette.text
        self._icon_label.update_palette(palette)

    def update_color(self, color: str) -> None:
        """手动改色 (如选中态变 accent)。"""
        self._icon_label.update_color(color)


def clear_icon_cache() -> None:
    """清空图标渲染缓存。主题切换时调用, 释放内存 + 强制重渲新配色。"""
    _render_cached.cache_clear()
