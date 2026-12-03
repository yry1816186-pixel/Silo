"""加载旋转指示器 (v4.0.0)。

替代 "🧠 分析中 3/12" 文本状态。用 SVG ``loader`` 图标 + ``QPropertyAnimation``
旋转, 提供专业的加载反馈。

线程安全: 仅主线程使用 (QWidget)。
"""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QLabel, QWidget

from silo.ui.themes.manager import TOKENS, Palette
from silo.ui.widgets.icon import render_icon_pixmap

__all__ = ["Spinner"]


class Spinner(QLabel):
    """旋转加载指示器。

    用法::

        sp = Spinner(size=18, palette=p)
        sp.start()  # 开始旋转
        ...
        sp.stop()   # 停止

    实现: 每帧重画 (旋转角度递增), 用 QTimer 驱动 (60fps)。
    角度作为属性, 便于未来切换 QPropertyAnimation。
    """

    def __init__(
        self,
        *,
        size: int | None = None,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._size = size or TOKENS.icon_md
        self._palette = palette
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(16)  # ~60fps
        self._timer.timeout.connect(self._tick)
        self._pm_cache_key: tuple[str, str, int] = ("", "", 0)
        self._pm = None
        self.setFixedSize(self._size, self._size)
        self._refresh_pixmap()

    def _refresh_pixmap(self) -> None:
        color = self._palette.text if self._palette else "#9B9A97"
        key = ("loader", color, self._size)
        if key != self._pm_cache_key:
            self._pm = render_icon_pixmap(
                "loader", color=color, size=self._size, palette=self._palette
            )
            self._pm_cache_key = key

    def update_palette(self, palette: Palette) -> None:
        self._palette = palette
        self._refresh_pixmap()
        self.update()

    def start(self) -> None:
        """开始旋转。"""
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        """停止旋转并复位角度。"""
        self._timer.stop()
        self._angle = 0
        self.update()

    def is_running(self) -> bool:
        return self._timer.isActive()

    def _tick(self) -> None:
        # 每帧 +6° (16ms → ~6° = 100°/s, 约 3.6s 一圈, 舒适速度)
        self._angle = (self._angle + 6) % 360
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        if self._pm is None or self._pm.isNull():
            super().paintEvent(event)
            return
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            # 绕中心旋转
            p.translate(self._size / 2, self._size / 2)
            p.rotate(self._angle)
            p.translate(-self._size / 2, -self._size / 2)
            p.drawPixmap(0, 0, self._pm)
        finally:
            p.end()
