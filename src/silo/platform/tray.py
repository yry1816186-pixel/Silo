"""系统托盘图标 (R4 新增)。

v1 完全缺失此模块 (platform/__init__.py 和 README 都宣称有"系统托盘"),
但关闭窗口 = 退出整个应用, 没有托盘常驻。

v2 实现:
    - QSystemTrayIcon 常驻, 显示未读待办数 (badge)
    - 右键菜单: 显示主窗口 / 立即刷新 / 设置 / 退出
    - 双击托盘 = 显示/隐藏主窗口
    - 关闭窗口默认最小化到托盘 (而非退出)
    - 配合 :mod:`notifications` 实现原生通知

线程安全: 只能在主线程构造 (Qt 限制), 但通过信号可从任意线程控制。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from silo.ui.i18n import tr

if TYPE_CHECKING:
    from silo.ui.themes.manager import Palette

log = logging.getLogger(__name__)


def _make_badge_icon(count: int, *, base_palette: Palette | None = None) -> QIcon:
    """生成带未读数 badge 的托盘图标。

    没有应用图标资源时, 用程序化生成的彩色圆 + 数字。
    count=0 时显示空心圆, count>=99 显示 "99+"。
    """
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))  # 透明
    p = QPainter(pix)
    try:
        # 背景圆
        bg = QColor("#4A90E2") if base_palette is None else QColor(base_palette.accent)
        p.setBrush(bg)
        p.setPen(QColor("#2C5F8E"))
        p.drawEllipse(4, 4, 56, 56)
        # "S" 字母 (Silo)
        p.setPen(QColor("#FFFFFF"))
        font = QFont("Segoe UI", 28, QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(pix.rect(), 0x0084, "S")  # AlignCenter

        if count > 0:
            # 右上角 badge (红色圆 + 数字)
            badge_text = "99+" if count > 99 else str(count)
            p.setBrush(QColor("#E74C3C"))
            p.setPen(QColor("#FFFFFF"))
            badge_size = 32 if count < 10 else 40
            p.drawEllipse(64 - badge_size - 2, 2, badge_size, badge_size)
            badge_font = QFont("Segoe UI", badge_size // 2, QFont.Weight.Bold)
            p.setFont(badge_font)
            badge_rect = pix.rect().adjusted(64 - badge_size - 2, 2, -2, -(64 - badge_size - 2))
            p.drawText(badge_rect, 0x0084, badge_text)
    finally:
        p.end()
    return QIcon(pix)


class TrayController(QObject):
    """系统托盘控制器。

    Signals:
        show_window_requested(): 用户想显示主窗口 (双击/菜单)
        refresh_requested(): 用户点"立即刷新"
        settings_requested(): 用户点"设置"
        quit_requested(): 用户点"退出"

    用法::

        tray = TrayController(app=qapp)
        tray.show_window_requested.connect(window.show)
        tray.start()  # 显示托盘
        tray.update_badge(5)  # 5 个未读
    """

    show_window_requested = Signal()
    hide_window_requested = Signal()
    refresh_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(
        self,
        *,
        app: QApplication,
        palette: Palette | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self._palette = palette
        self._tray: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None
        self._count = 0

    @property
    def tray_icon(self) -> QSystemTrayIcon | None:
        """底层 QSystemTrayIcon (供 Notifier 绑定用)。"""
        return self._tray

    @property
    def available(self) -> bool:
        """系统是否支持托盘。"""
        return QSystemTrayIcon.isSystemTrayAvailable()

    def start(self) -> bool:
        """启动托盘。返回是否成功 (不支持则 False)。"""
        if not self.available:
            log.warning("系统不支持托盘图标, 跳过")
            return False
        if self._tray is not None:
            return True  # 已启动

        self._tray = QSystemTrayIcon(_make_badge_icon(0, base_palette=self._palette), self._app)
        self._tray.setToolTip(tr("思路 Silo"))

        # 菜单
        self._menu = QMenu()
        act_show = QAction(tr("显示主窗口"), self._menu)
        act_show.triggered.connect(self.show_window_requested.emit)
        act_refresh = QAction(tr("立即刷新"), self._menu)
        act_refresh.triggered.connect(self.refresh_requested.emit)
        act_settings = QAction(tr("设置..."), self._menu)
        act_settings.triggered.connect(self.settings_requested.emit)
        act_sep = QAction(self._menu)
        act_sep.setSeparator(True)
        act_quit = QAction(tr("退出 Silo"), self._menu)
        act_quit.triggered.connect(self.quit_requested.emit)

        self._menu.addAction(act_show)
        self._menu.addAction(act_refresh)
        self._menu.addAction(act_settings)
        self._menu.addAction(act_sep)
        self._menu.addAction(act_quit)

        self._tray.setContextMenu(self._menu)

        # 双击 = 显示窗口
        self._tray.activated.connect(self._on_activated)

        self._tray.show()
        log.info("系统托盘已启动")
        return True

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        """托盘激活回调。"""
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_window_requested.emit()

    def update_badge(self, count: int) -> None:
        """更新未读数 badge。count=0 显示无 badge。"""
        self._count = max(0, int(count))
        if self._tray is None:
            return
        self._tray.setIcon(_make_badge_icon(self._count, base_palette=self._palette))
        suffix = tr(" ({n} 待办)").format(n=self._count) if self._count > 0 else ""
        self._tray.setToolTip(tr("思路 Silo") + suffix)

    def update_palette(self, palette: Palette) -> None:
        """主题切换时更新图标配色。"""
        self._palette = palette
        self.update_badge(self._count)  # 重绘

    def retranslate_ui(self) -> None:
        """语言热重载: 重建托盘菜单 + tooltip 文本。

        Qt 不支持运行时刷新已显示菜单项的文本, 这里通过重建 QMenu 实现。
        必须在主线程调用。
        """
        if self._tray is None:
            return
        # tooltip (含 badge 计数文案)
        self.update_badge(self._count)
        # 重建菜单
        if self._menu is not None:
            self._menu.clear()
        else:
            self._menu = QMenu()
        act_show = QAction(tr("显示主窗口"), self._menu)
        act_show.triggered.connect(self.show_window_requested.emit)
        act_refresh = QAction(tr("立即刷新"), self._menu)
        act_refresh.triggered.connect(self.refresh_requested.emit)
        act_settings = QAction(tr("设置..."), self._menu)
        act_settings.triggered.connect(self.settings_requested.emit)
        act_sep = QAction(self._menu)
        act_sep.setSeparator(True)
        act_quit = QAction(tr("退出 Silo"), self._menu)
        act_quit.triggered.connect(self.quit_requested.emit)

        self._menu.addAction(act_show)
        self._menu.addAction(act_refresh)
        self._menu.addAction(act_settings)
        self._menu.addAction(act_sep)
        self._menu.addAction(act_quit)

        self._tray.setContextMenu(self._menu)

    def stop(self) -> None:
        """隐藏托盘。"""
        if self._tray is not None:
            self._tray.hide()
            self._tray = None
        if self._menu is not None:
            self._menu.deleteLater()
            self._menu = None


__all__ = ["TrayController", "_make_badge_icon"]
