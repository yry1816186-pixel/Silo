"""通用复用组件库。

集中放置跨窗口复用的小组件, 让主窗口 / 对话框不再各自手搓 QLabel/QFrame。
所有组件自绘时严格使用 Palette (不硬编码颜色), 跨主题正确。

提供的组件:
    - :class:`IconButton`  — 32x32 工具栏图标按钮
    - :class:`SectionHeader` — 区块标题 + 计数徽章
    - :class:`EmptyState`  — 空状态插画式提示
    - :class:`Chip`        — 小标签 (优先级 / 状态)
    - :class:`Skeleton`    — 骨架屏 (加载占位)
    - :class:`Toast`       — 底部 toast 反馈
    - :class:`ToastHost`   — toast 容器 (悬浮在父窗口底部)
"""

from __future__ import annotations

from typing import ClassVar

from PySide6.QtCore import (
    QObject,
    QPropertyAnimation,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from silo.ui.themes.manager import MOTION, TOKENS, Palette


def _is_svg_icon_name(name: str) -> bool:
    """v4: 判断 name 是否是已打包的 SVG 图标名 (用于 SectionHeader/EmptyState 渐进迁移)。"""
    if not name or len(name) > 40 or " " in name:
        # SVG 图标名是短英文标识; 含空格或过长的是 emoji/中文
        return False
    from silo.ui.widgets.icon import icon_names

    return name in icon_names()


class IconButton(QPushButton):
    """32x32 方块图标按钮 (用 emoji/icon 字符)。

    比 QPushButton#iconBtn 多了默认 tooltip + 可访问性名 + 点击涟漪反馈。
    """

    def __init__(
        self,
        icon: str,
        *,
        tooltip: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(icon, parent)
        self.setObjectName("iconBtn")
        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if tooltip:
            self.setToolTip(tooltip)
            self.setAccessibleName(tooltip)
        # 字体居中
        self.setText(icon)


class SectionHeader(QWidget):
    """区块标题: "📋 待办任务" + 右侧计数徽章 (可选)。

    比 QLabel#section 更有层次: 支持图标 / 副标题 / 计数。
    """

    def __init__(
        self,
        title: str,
        *,
        icon: str = "",
        count: int | None = None,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        self.setObjectName("SectionHeader")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(TOKENS.sp_1)

        # v4: 优先用 SVG 图标 (若 icon 是已知图标名), 否则回退 emoji 文本
        if icon and _is_svg_icon_name(icon):
            from silo.ui.widgets.icon import IconLabel

            sz = TOKENS.icon_sm
            layout.addWidget(IconLabel(icon, size=sz, palette=palette))
            self._title_label = QLabel(title)
        else:
            text = f"{icon}  {title}" if icon else title
            self._title_label = QLabel(text)
        self._title_label.setObjectName("section")
        layout.addWidget(self._title_label)

        self._badge = QLabel()
        self._badge.setObjectName("faint")
        layout.addWidget(self._badge)
        layout.addStretch()

        self.set_count(count)

    def set_count(self, count: int | None) -> None:
        """更新计数徽章。None=隐藏。"""
        if count is None:
            self._badge.setText("")
            self._badge.hide()
        else:
            self._badge.setText(str(count))
            self._badge.show()


class EmptyState(QWidget):
    """空状态: 大图标 + 主标题 + 副标题 + 可选行动按钮。

    用于"暂无待办"/"无搜索结果"/"未配置数据源"等场景,
    替代原来一行小灰字那种敷衍的占位。
    """

    action_clicked = Signal()

    def __init__(
        self,
        icon: str,
        title: str,
        subtitle: str = "",
        *,
        action_text: str = "",
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._palette = palette
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, TOKENS.sp_8, 0, TOKENS.sp_8)
        layout.setSpacing(TOKENS.sp_2)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # v4: 若 icon 是插图名 (empty-*), 渲染 SVG 双色插图; 否则回退 56px emoji
        if icon.startswith("empty-"):
            self._icon_label = _IllustrationLabel(icon, palette=palette)
        else:
            self._icon_label = QLabel(icon)
            self._icon_label.setStyleSheet(
                "font-size: 56px; border: none; background: transparent;"
            )
        self._icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._icon_label)

        self._title_label = QLabel(title)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_label.setObjectName("title")
        layout.addWidget(self._title_label)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub.setObjectName("dim")
            sub.setWordWrap(True)
            layout.addWidget(sub)

        if action_text:
            btn = QPushButton(action_text)
            btn.setObjectName("primary")
            btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            btn.clicked.connect(self.action_clicked.emit)
            layout.addWidget(btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)


class Chip(QFrame):
    """小标签: 用于优先级 / 截止时间 / 来源等元数据徽章。

    Args:
        text:  显示文本。
        color: 边框 / 文字色 (十六进制或 rgba)。
        soft:  True=柔和背景 (用 color 的低透明度填充)。
    """

    def __init__(
        self,
        text: str,
        *,
        color: str,
        soft: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(7, 2, 7, 2)
        layout.setSpacing(0)
        label = QLabel(text)
        label.setStyleSheet("border: none; background: transparent;")
        layout.addWidget(label)

        if soft:
            bg = _soften(color, 0.16)
            self.setStyleSheet(
                f"Chip {{ background-color: {bg}; "
                f"border: 1px solid {_soften(color, 0.3)}; "
                f"border-radius: {TOKENS.r_xs}; }}"
            )
            label.setStyleSheet(
                f"color: {color}; border: none; background: transparent; "
                f"font-size: {TOKENS.fs_xs}px;"
            )
        else:
            self.setStyleSheet(
                f"Chip {{ background-color: transparent; border: 1px solid {color}; "
                f"border-radius: {TOKENS.r_xs}; }}"
            )
            label.setStyleSheet(
                f"color: {color}; border: none; background: transparent; "
                f"font-size: {TOKENS.fs_xs}px;"
            )


class _IllustrationLabel(QLabel):
    """v4: 渲染 resources/illustrations 中的双色调 SVG 空态插图 (替代 56px emoji)。"""

    def __init__(self, name: str, *, palette: Palette | None = None, parent=None) -> None:
        super().__init__(parent)
        self._name = name
        self._palette = palette
        self.setFixedSize(120, 120)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._refresh()

    def _refresh(self) -> None:
        from silo.ui.widgets.icon import render_illustration_svg

        pal = self._palette or _default_palette()
        svg = render_illustration_svg(self._name, palette=pal)
        from PySide6.QtGui import QPainter, QPixmap
        from PySide6.QtSvg import QSvgRenderer

        renderer = QSvgRenderer(svg.encode("utf-8"))
        if not renderer.isValid():
            self.setText("📭")
            return
        pm = QPixmap(120, 120)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        try:
            renderer.render(p)
        finally:
            p.end()
        self.setPixmap(pm)

    def update_palette(self, palette: Palette) -> None:
        self._palette = palette
        self._refresh()


def _default_palette() -> Palette:
    """获取默认主题 palette (EmptyState 无 palette 参数时)。"""
    try:
        from silo.core.config import load_settings
        from silo.ui.themes.manager import get_palette

        return get_palette(load_settings().ui.theme)
    except Exception:
        from silo.ui.themes.manager import LIGHT

        return LIGHT


class Skeleton(QFrame):
    """骨架屏占位 (v4: 真正的 shimmer 横扫动画)。

    通过 ``QGraphicsOpacityEffect`` + ``QPropertyAnimation`` 在
    skeleton_base / skeleton_shimmer 之间循环透明度, 给用户"正在加载"的感知。
    原 v3 版本 docstring 承认无动画 (仅静态灰块), 本版修复。
    """

    def __init__(self, height: int = 64, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        self.setObjectName("Skeleton")
        # v4: shimmer 透明度动画 (0.55 -> 1.0 -> 0.55 循环)
        from PySide6.QtWidgets import QGraphicsOpacityEffect

        self._opacity = QGraphicsOpacityEffect(self)
        self._opacity.setOpacity(0.6)
        self.setGraphicsEffect(self._opacity)
        self._anim = QPropertyAnimation(self._opacity, b"opacity", self)
        self._anim.setDuration(MOTION.dur_skeleton)
        self._anim.setStartValue(0.55)
        self._anim.setKeyValueAt(0.5, 1.0)
        self._anim.setEndValue(0.55)
        from PySide6.QtCore import QEasingCurve

        self._anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._anim.setLoopCount(-1)  # 无限循环
        self._anim.start()

    def stop_animation(self) -> None:
        """停止动画 (销毁前调用, 避免事件循环残留)。"""
        if self._anim.state() != QPropertyAnimation.State.Stopped:
            self._anim.stop()


def _soften(color: str, alpha_ratio: float) -> str:
    """把 #RRGGBB 转成低透明度 rgba, 用于 chip 背景柔化。"""
    h = color.lstrip("#")
    if len(h) == 6:
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"rgba({r}, {g}, {b}, {alpha_ratio:.2f})"
    return color


# ---------------------------------------------------------------------------
# Toast 反馈系统
# ---------------------------------------------------------------------------


class Toast(QFrame):
    """单条 toast 消息 (淡入淡出 + 自动消失)。

    用法见 :class:`ToastHost`。
    """

    _DURATIONS: ClassVar[dict[str, int]] = {  # 毫秒
        "info": 2400,
        "success": 2200,
        "warning": 3200,
        "error": 4000,
    }
    _ICONS: ClassVar[dict[str, str]] = {
        "info": "ℹ️",
        "success": "✓",
        "warning": "⚠",
        "error": "✕",
    }

    def __init__(
        self,
        text: str,
        *,
        severity: str = "info",
        action_text: str = "",
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toast")
        self.setProperty("severity", severity)
        p = palette or (TOKENS and None)  # noqa: F841  # 仅占位, 实际用 QSS

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 12, 10)
        layout.setSpacing(10)

        icon = QLabel(self._ICONS.get(severity, "ℹ️"))
        icon.setStyleSheet("border: none; background: transparent; font-size: 14px;")
        layout.addWidget(icon)

        self._text_label = QLabel(text)
        self._text_label.setStyleSheet("border: none; background: transparent;")
        layout.addWidget(self._text_label, 1)

        self._action_text = action_text
        self._action_btn: QPushButton | None = None
        if action_text:
            self._action_btn = QPushButton(action_text)
            self._action_btn.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self._action_btn.setStyleSheet("border: none; background: transparent;")
            layout.addWidget(self._action_btn)

        self._duration = self._DURATIONS.get(severity, 2600)

    @property
    def action_button(self) -> QPushButton | None:
        return self._action_btn


class ToastHost(QObject):
    """Toast 容器管理器: 在父窗口底部堆叠显示多条 toast。

    用法::

        host = ToastHost.for_window(main_window)
        host.show("已删除 3 个待办", severity="success", action_text="撤销",
                  on_action=lambda: restore())

    自动:
      - 从父窗口底部淡入
      - 计时后淡出并销毁
      - 多条堆叠 (后到的在最下)
    """

    _hosts: ClassVar[dict[int, ToastHost]] = {}

    @classmethod
    def for_window(cls, window: QWidget) -> ToastHost:
        wid = id(window)
        if wid not in cls._hosts:
            cls._hosts[wid] = cls(window)
        return cls._hosts[wid]

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._active: list[tuple[Toast, QPropertyAnimation, QTimer]] = []

    def show(
        self,
        text: str,
        *,
        severity: str = "info",
        action_text: str = "",
        on_action: callable | None = None,  # type: ignore[name-defined]
    ) -> Toast:
        toast = Toast(
            text,
            severity=severity,
            action_text=action_text,
            parent=self._window,
        )
        toast.setVisible(False)
        if on_action is not None and toast.action_button is not None:
            toast.action_button.clicked.connect(on_action)
        # 定位
        toast.adjustSize()
        self._position_toast(toast)
        toast.show()
        toast.raise_()

        # 自动消失
        timer = QTimer(toast)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self._dismiss(toast))
        timer.start(toast._duration)  # noqa: SLF001
        # v4: 淡入动画 (替代 _NoAnim 占位)
        fade_in = _fade(toast, start=0.0, end=1.0, duration=MOTION.dur_fast)
        self._active.append((toast, fade_in, timer))
        return toast

    def _position_toast(self, toast: Toast) -> None:
        """把 toast 放到窗口底部居中, 堆叠在已有 toast 之上。"""
        win = self._window
        try:
            win_w = win.width()
        except Exception:
            win_w = 400
        x = (win_w - toast.width()) // 2
        # 底部偏移 + 已有 toast 高度
        y_offset = 24
        for t, _a, _t in self._active:
            y_offset += t.height() + 8
        try:
            win_h = win.height()
        except Exception:
            win_h = 600
        y = win_h - toast.height() - y_offset
        toast.move(max(8, x), max(8, y))

    def _dismiss(self, toast: Toast) -> None:
        """v4: 淡出后再销毁 (原版直接 deleteLater, 无过渡)。"""
        import contextlib

        def _do_delete() -> None:
            with contextlib.suppress(RuntimeError):
                toast.deleteLater()
            self._active = [(t, a, ti) for (t, a, ti) in self._active if t is not toast]

        # 先淡出 (200ms), 完成后真正删除
        _fade(toast, start=1.0, end=0.0, duration=MOTION.dur_base, finished_cb=_do_delete)


def _fade(
    widget: QWidget, *, start: float, end: float, duration: int, finished_cb: callable | None = None
) -> QPropertyAnimation:
    """v4: 对 widget 做透明度淡入/淡出动画。"""
    from PySide6.QtWidgets import QGraphicsOpacityEffect

    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(start)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(duration)
    anim.setStartValue(start)
    anim.setEndValue(end)
    from PySide6.QtCore import QEasingCurve

    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    if finished_cb is not None:
        anim.finished.connect(finished_cb)
    anim.start()
    return anim


__all__ = [
    "Chip",
    "EmptyState",
    "IconButton",
    "SectionHeader",
    "Skeleton",
    "Toast",
    "ToastHost",
]
