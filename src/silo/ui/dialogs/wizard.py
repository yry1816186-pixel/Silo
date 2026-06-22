"""首次运行初始化向导 (v4 重构: 3 步渐进式 Apple 级首屏)。

v3 是 4 步 ``QWizard``, 视觉平淡且 v2 多选 bug 修复后仍偏传统。
v4 重构为基于 ``QDialog`` + ``QStackedWidget`` 的 3 步渐进式体验:

    Step 1: 欢迎页 — 品牌动效 (淡入 + 上移) + 价值主张 + "开始"
    Step 2: 数据源配置 — 微信 / Ollama 后台检测 + 状态指示 + 跳过
    Step 3: 隐私偏好 — 本地优先 / 云端增强 (强制提示) + 完成

每步:
    - 顶部 3 圆点进度指示器 (当前步高亮, 已完成带勾选)
    - 底部按钮行 (上一步 / 下一步 / 跳过)
    - ``QStackedWidget`` 切换 + 淡入过渡

跳过逻辑: 每步 "跳过" 直接进入下一步; 全部跳过 = 默认配置
(本地优先 / 无数据源 / 无 LLM)。跳过时显示 Toast 提示。

对外接口保持兼容: ``OnboardingWizard`` 类名 + ``build_settings(base)``。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QSize,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QHideEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QShowEvent,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from silo.ui.i18n import tr
from silo.ui.resources import resource_text
from silo.ui.themes.manager import TOKENS, Palette, get_palette
from silo.ui.widgets.icon import IconLabel
from silo.ui.widgets.spinner import Spinner

if TYPE_CHECKING:
    from silo.core.config import SiloSettings

log = logging.getLogger(__name__)

__all__ = ["OnboardingWizard"]


# ---------------------------------------------------------------------------
# 工具: 入场动效
# ---------------------------------------------------------------------------


def _fade_in(
    widget: QWidget,
    *,
    delay_ms: int = 0,
    duration_ms: int = 300,
    start_opacity: float = 0.0,
    end_opacity: float = 1.0,
) -> QPropertyAnimation:
    """对 ``widget`` 应用淡入动效 (QGraphicsOpacityEffect + QPropertyAnimation)。

    Args:
        widget: 目标控件 (必须已构造, 尚未显示也行)
        delay_ms: 延迟启动毫秒 (用于错峰入场)
        duration_ms: 动画时长
        start_opacity: 起始透明度
        end_opacity: 结束透明度

    Returns:
        :class:`QPropertyAnimation` (已 start, 调用方需持有引用避免 GC)。
    """
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start_opacity)
    widget.setGraphicsEffect(effect)
    anim = QPropertyAnimation(effect, b"opacity", widget)
    anim.setDuration(duration_ms)
    anim.setStartValue(start_opacity)
    anim.setEndValue(end_opacity)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    if delay_ms > 0:
        QTimer.singleShot(delay_ms, anim.start)
    else:
        anim.start()
    return anim


# ---------------------------------------------------------------------------
# 进度指示器 (3 圆点 + 连接线)
# ---------------------------------------------------------------------------


class _ProgressIndicator(QWidget):
    """3 步进度指示器: 圆点 + 连接线 + 勾选标记。

    状态:
        - 当前步: accent 色 + 大尺寸 (12px)
        - 已完成: accent 色 + 小尺寸 (8px) + 勾选
        - 未完成: text_faint 色 + 小尺寸 (8px)
    """

    def __init__(
        self,
        *,
        total_steps: int = 3,
        current_step: int = 0,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._total = total_steps
        self._current = current_step
        self._palette = palette or get_palette("midnight")
        self._completed: set[int] = set()
        self.setFixedHeight(28)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self.update()

    def set_step(self, step: int) -> None:
        """设置当前步 (0-based), 之前的步自动标记为已完成。"""
        step = max(0, min(step, self._total - 1))
        if step < self._current:
            # 后退: 清除后续已完成标记
            self._completed = {i for i in self._completed if i < step}
        else:
            self._completed = set(range(step))
        self._current = step
        self.update()

    def step(self) -> int:
        return self._current

    def sizeHint(self) -> QSize:  # noqa: N802 - Qt override
        return QSize(self._total * 32 + (self._total - 1) * 24, 28)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 - Qt override
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        pal = self._palette
        w = self.width()
        h = self.height()
        cy = h // 2
        # 圆点直径
        d_current = 12
        d_done = 8
        d_pending = 8
        # 圆点间距
        gap = 24
        total_w = self._total * 12 + (self._total - 1) * gap
        x0 = (w - total_w) // 2
        centers: list[tuple[int, int]] = []
        for i in range(self._total):
            cx = x0 + i * (12 + gap) + 6
            centers.append((cx, cy))
        # 画连接线
        pen = QPen(QColor(pal.border_strong))
        pen.setWidth(1)
        p.setPen(pen)
        for i in range(self._total - 1):
            x1 = centers[i][0] + 6
            x2 = centers[i + 1][0] - 6
            p.drawLine(x1, cy, x2, cy)
        # 画圆点
        p.setPen(Qt.PenStyle.NoPen)
        for i, (cx, cyy) in enumerate(centers):
            if i == self._current:
                # 当前: accent + 大尺寸
                p.setBrush(QColor(pal.accent))
                p.drawEllipse(QPoint(cx, cyy), d_current // 2, d_current // 2)
            elif i in self._completed:
                # 已完成: accent + 小尺寸 + 勾选
                p.setBrush(QColor(pal.accent))
                p.drawEllipse(QPoint(cx, cyy), d_done // 2, d_done // 2)
                # 勾选标记 (text_on_accent 色)
                p.setPen(QPen(QColor(pal.text_on_accent), 1.5))
                p.drawLine(cx - 3, cyy, cx - 1, cyy + 2)
                p.drawLine(cx - 1, cyy + 2, cx + 3, cyy - 2)
                p.setPen(Qt.PenStyle.NoPen)
            else:
                # 未完成: text_faint + 小尺寸
                p.setBrush(QColor(pal.text_faint))
                p.drawEllipse(QPoint(cx, cyy), d_pending // 2, d_pending // 2)
        p.end()


# ---------------------------------------------------------------------------
# 品牌图标 (大尺寸 SVG 渲染, 着色)
# ---------------------------------------------------------------------------


class _BrandIcon(QLabel):
    """大尺寸品牌图标 (从 brand.svg 渲染, 着 accent 色)。"""

    def __init__(
        self,
        *,
        size: int = 128,
        palette: Palette | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._size = size
        self._palette = palette or get_palette("midnight")
        self.setFixedSize(size, size)
        self._refresh()

    def _refresh(self) -> None:
        svg = resource_text("icons", "brand.svg")
        # 注入 accent 色 (替换 currentColor)
        svg = svg.replace("currentColor", self._palette.accent)
        renderer = QSvgRenderer(svg.encode("utf-8"))
        if not renderer.isValid():
            log.warning("brand.svg 渲染失败")
            return
        dpr = (
            QGuiApplication.primaryScreen().devicePixelRatio()
            if QGuiApplication.primaryScreen()
            else 1.0
        )
        phys = round(self._size * dpr)
        pix = QPixmap(phys, phys)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        try:
            renderer.render(painter)
        finally:
            painter.end()
        pix.setDevicePixelRatio(dpr)
        self.setPixmap(pix)

    def set_palette(self, palette: Palette) -> None:
        self._palette = palette
        self._refresh()


# ---------------------------------------------------------------------------
# Step 1: 欢迎页
# ---------------------------------------------------------------------------


class _WelcomePage(QWidget):
    """欢迎页: 品牌动效 + 价值主张 + "开始" 按钮。"""

    start_requested = Signal()

    def __init__(self, *, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._anim_refs: list[QObject] = []  # 持有动画引用避免 GC
        self._build_ui()

    def _build_ui(self) -> None:
        t = TOKENS
        p = self._palette
        layout = QVBoxLayout(self)
        layout.setContentsMargins(t.sp_8, t.sp_8, t.sp_8, t.sp_8)
        layout.setSpacing(0)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 居中容器
        center = QVBoxLayout()
        center.setSpacing(t.sp_4)
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # 品牌图标 (128px)
        self._brand = _BrandIcon(size=128, palette=p)
        self._brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.addWidget(self._brand, alignment=Qt.AlignmentFlag.AlignCenter)

        # 标题 "思路 Silo"
        self._title = QLabel(tr("思路 Silo"))
        self._title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title.setStyleSheet(
            f"color: {p.text}; font-size: {round(t.fs_xl * 1.5)}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        center.addWidget(self._title, alignment=Qt.AlignmentFlag.AlignCenter)

        # 副标题
        self._subtitle = QLabel(tr("本地优先的智能事务助手"))
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_md}px; "
            f"border: none; background: transparent;"
        )
        center.addWidget(self._subtitle, alignment=Qt.AlignmentFlag.AlignCenter)

        # 间距
        center.addSpacing(t.sp_6)

        # "开始" 按钮
        self._start_btn = QPushButton(tr("开始"))
        self._start_btn.setObjectName("primary")
        self._start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._start_btn.setFixedHeight(t.h_lg)
        self._start_btn.setFixedWidth(180)
        self._start_btn.setStyleSheet(
            f"QPushButton#primary {{ background-color: {p.accent}; "
            f"color: {p.text_on_accent}; border: none; border-radius: {t.r_md}px; "
            f"font-size: {t.fs_md}px; font-weight: {t.fw_semibold}; padding: 0 24px; }}"
            f"QPushButton#primary:hover {{ background-color: {p.accent_hover}; }}"
        )
        self._start_btn.clicked.connect(self.start_requested.emit)
        center.addWidget(self._start_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addStretch(1)
        layout.addLayout(center)
        layout.addStretch(1)

    def play_entrance(self) -> None:
        """播放入场动效 (4 阶段错峰淡入)。

        - 0-300ms: 品牌图标淡入
        - 300-600ms: 标题淡入
        - 600-900ms: 副标题淡入
        - 900-1200ms: "开始" 按钮淡入 + 轻微缩放
        """
        self._anim_refs.clear()
        # 初始全部透明
        for w in (self._brand, self._title, self._subtitle, self._start_btn):
            eff = QGraphicsOpacityEffect(w)
            eff.setOpacity(0.0)
            w.setGraphicsEffect(eff)
        # 品牌图标淡入
        brand_anim = _fade_in(self._brand, delay_ms=0, duration_ms=300)
        self._anim_refs.append(brand_anim)
        # 标题淡入
        title_anim = _fade_in(self._title, delay_ms=300, duration_ms=300)
        self._anim_refs.append(title_anim)
        # 副标题淡入
        sub_anim = _fade_in(self._subtitle, delay_ms=600, duration_ms=300)
        self._anim_refs.append(sub_anim)
        # 开始按钮淡入
        btn_anim = _fade_in(self._start_btn, delay_ms=900, duration_ms=300)
        self._anim_refs.append(btn_anim)
        # 按钮缩放: 通过 geometry 动画 (从 90% → 100%)
        geo = self._start_btn.geometry()
        if geo.width() > 0 and geo.height() > 0:
            cx = geo.center().x()
            cy = geo.center().y()
            start_rect = QRect(
                cx - round(geo.width() * 0.45),
                cy - round(geo.height() * 0.45),
                round(geo.width() * 0.9),
                round(geo.height() * 0.9),
            )
            end_rect = geo
            self._start_btn.setGeometry(start_rect)
            scale_anim = QPropertyAnimation(
                self._start_btn, b"geometry", self._start_btn
            )
            scale_anim.setDuration(300)
            scale_anim.setStartValue(start_rect)
            scale_anim.setEndValue(end_rect)
            scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)
            QTimer.singleShot(900, scale_anim.start)
            self._anim_refs.append(scale_anim)


# ---------------------------------------------------------------------------
# Step 2: 数据源配置页
# ---------------------------------------------------------------------------


class _ProbeThread(QThread):
    """后台检测线程: 同时检测微信安装与 Ollama 运行状态。

    结果通过 ``finished_signal`` 发回主线程 (Qt 自动 marshal)。
    """

    finished_signal = Signal(dict)  # {"wechat": bool, "ollama": bool}

    def run(self) -> None:
        result: dict[str, bool] = {"wechat": False, "ollama": False}
        try:
            from silo.datasources.wechat.discovery import discover

            inst = discover()
            result["wechat"] = bool(inst.found)
        except Exception:
            log.debug("微信检测失败", exc_info=True)
            result["wechat"] = False
        try:
            from silo.ui.dialogs.llm_diagnostics import check_ollama_running

            ok, _ = check_ollama_running()
            result["ollama"] = bool(ok)
        except Exception:
            log.debug("Ollama 检测失败", exc_info=True)
            result["ollama"] = False
        self.finished_signal.emit(result)


class _SourceCard(QFrame):
    """数据源卡片: 图标 + 标题 + 状态指示 + 操作按钮。

    状态: ``pending`` (检测中, spinner) / ``ok`` (✓ 绿) / ``fail`` (✗ 灰)。
    """

    def __init__(
        self,
        *,
        icon_name: str,
        title: str,
        action_text: str,
        palette: Palette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._palette = palette
        self._status: str = "pending"
        self._build_ui(icon_name=icon_name, title=title, action_text=action_text)

    def _build_ui(self, *, icon_name: str, title: str, action_text: str) -> None:
        t = TOKENS
        p = self._palette
        layout = QHBoxLayout(self)
        layout.setContentsMargins(t.sp_4, t.sp_4, t.sp_4, t.sp_4)
        layout.setSpacing(t.sp_3)

        # 图标
        self._icon = IconLabel(icon_name, size=t.icon_lg, palette=p)
        layout.addWidget(self._icon)

        # 中间: 标题 + 状态
        center = QVBoxLayout()
        center.setSpacing(t.sp_1)
        self._title_lbl = QLabel(title)
        self._title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_md}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        center.addWidget(self._title_lbl)
        self._status_lbl = QLabel(tr("检测中…"))
        self._status_lbl.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            f"border: none; background: transparent;"
        )
        center.addWidget(self._status_lbl)
        layout.addLayout(center, 1)

        # 状态指示 (spinner / ✓ / ✗)
        self._spinner = Spinner(size=t.icon_sm, palette=p)
        self._spinner.start()
        self._status_icon = QLabel()
        self._status_icon.setStyleSheet("border: none; background: transparent;")
        self._status_icon.setFixedSize(t.icon_md, t.icon_md)
        self._status_icon.setVisible(False)
        ind_layout = QHBoxLayout()
        ind_layout.setSpacing(0)
        ind_layout.addWidget(self._spinner)
        ind_layout.addWidget(self._status_icon)
        layout.addLayout(ind_layout)

        # 操作按钮
        self._action_btn = QPushButton(action_text)
        self._action_btn.setObjectName("ghost")
        self._action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self._action_btn)

    def set_status(self, status: str, message: str = "") -> None:
        """更新状态。

        Args:
            status: ``pending`` / ``ok`` / ``fail``
            message: 状态说明文案
        """
        p = self._palette
        t = TOKENS
        self._status = status
        if status == "pending":
            self._spinner.start()
            self._spinner.setVisible(True)
            self._status_icon.setVisible(False)
            self._status_lbl.setText(message or tr("检测中…"))
            self._status_lbl.setStyleSheet(
                f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
                f"border: none; background: transparent;"
            )
        else:
            self._spinner.stop()
            self._spinner.setVisible(False)
            self._status_icon.setVisible(True)
            if status == "ok":
                self._status_icon.setText("✓")
                self._status_icon.setStyleSheet(
                    f"color: {p.green}; font-size: {t.fs_lg}px; "
                    f"font-weight: {t.fw_bold}; border: none; background: transparent;"
                )
                self._status_lbl.setText(message or tr("已配置"))
                self._status_lbl.setStyleSheet(
                    f"color: {p.green}; font-size: {t.fs_sm}px; "
                    f"border: none; background: transparent;"
                )
            else:  # fail
                self._status_icon.setText("✗")
                self._status_icon.setStyleSheet(
                    f"color: {p.text_faint}; font-size: {t.fs_lg}px; "
                    f"font-weight: {t.fw_bold}; border: none; background: transparent;"
                )
                self._status_lbl.setText(message or tr("未配置"))
                self._status_lbl.setStyleSheet(
                    f"color: {p.text_faint}; font-size: {t.fs_sm}px; "
                    f"border: none; background: transparent;"
                )

    @property
    def status(self) -> str:
        return self._status

    @property
    def action_button(self) -> QPushButton:
        return self._action_btn


class _DataSourcePage(QWidget):
    """数据源配置页: 微信卡片 + Ollama 卡片 + 后台检测。"""

    def __init__(self, *, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._probe: _ProbeThread | None = None
        self._wechat_configured = False
        self._ollama_running = False
        self._build_ui()

    def _build_ui(self) -> None:
        t = TOKENS
        p = self._palette
        layout = QVBoxLayout(self)
        layout.setContentsMargins(t.sp_8, t.sp_6, t.sp_8, t.sp_6)
        layout.setSpacing(t.sp_4)

        # 标题
        title = QLabel(tr("配置数据源"))
        title.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_xl}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        layout.addWidget(title)

        subtitle = QLabel(tr("Silo 从微信读取消息, 用 Ollama 提取待办。可稍后配置。"))
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            f"border: none; background: transparent;"
        )
        layout.addWidget(subtitle)

        layout.addSpacing(t.sp_3)

        # 微信卡片
        self._wechat_card = _SourceCard(
            icon_name="messages-square",
            title=tr("微信"),
            action_text=tr("自动配置"),
            palette=p,
        )
        self._wechat_card.action_button.clicked.connect(self._on_wechat_auto)
        layout.addWidget(self._wechat_card)

        # Ollama 卡片
        self._ollama_card = _SourceCard(
            icon_name="brain",
            title=tr("Ollama (本地 LLM)"),
            action_text=tr("安装指南"),
            palette=p,
        )
        self._ollama_card.action_button.clicked.connect(self._on_ollama_install)
        layout.addWidget(self._ollama_card)

        layout.addStretch(1)

    def start_probe(self) -> None:
        """启动后台检测 (页面显示时调用)。"""
        if self._probe is not None and self._probe.isRunning():
            return
        self._wechat_card.set_status("pending", tr("检测中…"))
        self._ollama_card.set_status("pending", tr("检测中…"))
        self._probe = _ProbeThread(self)
        self._probe.finished_signal.connect(self._on_probe_finished)
        self._probe.start()

    def _on_probe_finished(self, result: dict[str, bool]) -> None:
        """检测完成回调 (主线程)。"""
        wechat = bool(result.get("wechat", False))
        ollama = bool(result.get("ollama", False))
        self._wechat_configured = wechat
        self._ollama_running = ollama
        if wechat:
            self._wechat_card.set_status("ok", tr("已发现微信安装"))
        else:
            self._wechat_card.set_status("fail", tr("未发现微信, 可稍后配置"))
        if ollama:
            self._ollama_card.set_status("ok", tr("Ollama 正在运行"))
        else:
            self._ollama_card.set_status("fail", tr("Ollama 未运行, 可稍后安装"))

    def _on_wechat_auto(self) -> None:
        """点击 "自动配置": 重新发现微信 (简化版, 不提取密钥)。"""
        self._wechat_card.set_status("pending", tr("正在扫描…"))
        try:
            from silo.datasources.wechat.discovery import discover

            inst = discover()
            if inst.found:
                self._wechat_configured = True
                self._wechat_card.set_status(
                    "ok", tr("发现微信安装, 首次刷新时自动配置")
                )
            else:
                self._wechat_configured = False
                self._wechat_card.set_status(
                    "fail", tr("未发现微信, 请确认已安装并登录")
                )
        except Exception as e:
            self._wechat_card.set_status(
                "fail", tr("检测失败: {error}").format(error=e)
            )

    def _on_ollama_install(self) -> None:
        """点击 "安装指南": 打开 Ollama 下载页。"""
        url = "https://ollama.com/download"
        try:
            import webbrowser

            webbrowser.open(url)
        except Exception:
            log.debug("打开浏览器失败", exc_info=True)

    def cleanup_thread(self) -> None:
        """清理后台线程 (关闭页面/向导时调用, 避免析构崩溃)。"""
        if self._probe is not None and self._probe.isRunning():
            self._probe.quit()
            self._probe.wait(2000)

    @property
    def wechat_configured(self) -> bool:
        return self._wechat_configured

    @property
    def ollama_running(self) -> bool:
        return self._ollama_running


# ---------------------------------------------------------------------------
# Step 3: 隐私偏好页
# ---------------------------------------------------------------------------


class _PrivacyOption(QFrame):
    """隐私选项卡片: 图标 + 标题 + 描述 + 选中态。

    选中态: accent (或 warning) 色边框 + 勾选标记。
    """

    def __init__(
        self,
        *,
        icon_name: str,
        title: str,
        description: str,
        value: str,
        accent_color: str,
        palette: Palette,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self._value = value
        self._accent_color = accent_color
        self._palette = palette
        self._selected = False
        self._build_ui(icon_name=icon_name, title=title, description=description)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_style()

    def _build_ui(self, *, icon_name: str, title: str, description: str) -> None:
        t = TOKENS
        p = self._palette
        layout = QHBoxLayout(self)
        layout.setContentsMargins(t.sp_4, t.sp_4, t.sp_4, t.sp_4)
        layout.setSpacing(t.sp_3)

        # 图标
        self._icon = IconLabel(icon_name, size=t.icon_lg, palette=p)
        layout.addWidget(self._icon)

        # 中间: 标题 + 描述
        center = QVBoxLayout()
        center.setSpacing(t.sp_1)
        self._title_lbl = QLabel(title)
        self._title_lbl.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_md}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        center.addWidget(self._title_lbl)
        self._desc_lbl = QLabel(description)
        self._desc_lbl.setWordWrap(True)
        self._desc_lbl.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            f"border: none; background: transparent;"
        )
        center.addWidget(self._desc_lbl)
        layout.addLayout(center, 1)

        # 勾选标记 (选中时显示)
        self._check_lbl = QLabel("✓")
        self._check_lbl.setFixedSize(t.icon_md, t.icon_md)
        self._check_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._check_lbl.setStyleSheet(
            f"color: {self._accent_color}; font-size: {t.fs_lg}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        self._check_lbl.setVisible(False)
        layout.addWidget(self._check_lbl)

    def _refresh_style(self) -> None:
        t = TOKENS
        p = self._palette
        if self._selected:
            self.setStyleSheet(
                f"QFrame#card {{ background-color: {p.bg_card}; "
                f"border: 2px solid {self._accent_color}; "
                f"border-radius: {t.r_md}px; }}"
            )
            self._check_lbl.setVisible(True)
        else:
            self.setStyleSheet(
                f"QFrame#card {{ background-color: {p.bg_card}; "
                f"border: 1px solid {p.border}; "
                f"border-radius: {t.r_md}px; }}"
                f"QFrame#card:hover {{ border-color: {p.border_strong}; }}"
            )
            self._check_lbl.setVisible(False)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self._refresh_style()

    @property
    def value(self) -> str:
        return self._value

    @property
    def selected(self) -> bool:
        return self._selected


class _PrivacyPage(QWidget):
    """隐私偏好页: 本地优先 / 云端增强。"""

    def __init__(self, *, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self._selection: str = "local"  # 默认本地优先
        self._build_ui()

    def _build_ui(self) -> None:
        t = TOKENS
        p = self._palette
        layout = QVBoxLayout(self)
        layout.setContentsMargins(t.sp_8, t.sp_6, t.sp_8, t.sp_6)
        layout.setSpacing(t.sp_4)

        # 标题
        title = QLabel(tr("隐私偏好"))
        title.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_xl}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        layout.addWidget(title)

        subtitle = QLabel(tr("选择数据如何被处理。本地优先是推荐选项。"))
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            f"border: none; background: transparent;"
        )
        layout.addWidget(subtitle)

        layout.addSpacing(t.sp_3)

        # 本地优先 (推荐)
        self._local_opt = _PrivacyOption(
            icon_name="shield",
            title=tr("本地优先 (推荐)"),
            description=tr("数据全程本机, 绝不出本机"),
            value="local",
            accent_color=p.accent,
            palette=p,
        )
        self._local_opt.set_selected(True)
        layout.addWidget(self._local_opt)

        # 云端增强 (可选)
        self._cloud_opt = _PrivacyOption(
            icon_name="cloud",
            title=tr("云端增强 (可选)"),
            description=tr("可使用 DeepSeek/Qwen 等云端 LLM, 数据会出本机"),
            value="cloud",
            accent_color=p.yellow,
            palette=p,
        )
        layout.addWidget(self._cloud_opt)

        layout.addStretch(1)

    def select_local(self) -> None:
        self._selection = "local"
        self._local_opt.set_selected(True)
        self._cloud_opt.set_selected(False)

    def select_cloud(self) -> bool:
        """选择云端增强, 弹出强制提示对话框。

        Returns:
            True 表示用户确认, False 表示取消 (回退到本地优先)。
        """
        confirmed = self._show_cloud_warning()
        if confirmed:
            self._selection = "cloud"
            self._local_opt.set_selected(False)
            self._cloud_opt.set_selected(True)
        else:
            self.select_local()
        return confirmed

    def _show_cloud_warning(self) -> bool:
        """弹出强制提示对话框。"""
        p = self._palette
        t = TOKENS
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(tr("启用云端 LLM"))
        msg.setText(tr("启用云端 LLM 后, 你的消息内容将离开本机。确定继续吗?"))
        msg.setInformativeText(
            tr(
                "云端 LLM 效果更好, 但数据会发送到外部服务器。Silo 会自动脱敏手机/邮箱等 PII, 但消息主体仍会上传。"
            )
        )
        msg.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        msg.setDefaultButton(QMessageBox.StandardButton.No)
        # 着色 (QMessageBox 默认用系统色, 这里设 stylesheet 适配主题)
        msg.setStyleSheet(
            f"QMessageBox {{ background-color: {p.bg_elevated}; color: {p.text}; }}"
            f"QLabel {{ color: {p.text}; font-size: {t.fs_sm}px; }}"
            f"QPushButton {{ min-width: 80px; padding: 6px 14px; }}"
        )
        return msg.exec() == QMessageBox.StandardButton.Yes

    @property
    def selection(self) -> str:
        return self._selection


# ---------------------------------------------------------------------------
# 完成对话框 (第 4 步弹窗)
# ---------------------------------------------------------------------------


class _CompleteDialog(QDialog):
    """完成对话框: "✓ 设置完成!" + 下一步引导 + "开始使用"。"""

    def __init__(self, *, palette: Palette, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._palette = palette
        self.setWindowTitle(tr("设置完成"))
        self.setMinimumSize(440, 360)
        self._build_ui()

    def _build_ui(self) -> None:
        t = TOKENS
        p = self._palette
        layout = QVBoxLayout(self)
        layout.setContentsMargins(t.sp_8, t.sp_8, t.sp_8, t.sp_8)
        layout.setSpacing(t.sp_4)

        # 标题
        title = QLabel(tr("✓ 设置完成!"))
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(
            f"color: {p.green}; font-size: {round(t.fs_xl * 1.2)}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        layout.addWidget(title)

        layout.addSpacing(t.sp_4)

        # 引导列表
        hints = [
            tr("按 Ctrl+R 刷新数据"),
            tr("按 Ctrl+K 打开命令面板"),
            tr("点击 ⚙️ 调整更多设置"),
        ]
        for hint in hints:
            row = QHBoxLayout()
            row.setSpacing(t.sp_2)
            bullet = QLabel("•")
            bullet.setStyleSheet(
                f"color: {p.accent}; font-size: {t.fs_md}px; "
                f"border: none; background: transparent;"
            )
            lbl = QLabel(hint)
            lbl.setStyleSheet(
                f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
                f"border: none; background: transparent;"
            )
            row.addWidget(bullet)
            row.addWidget(lbl, 1)
            row.addStretch()
            layout.addLayout(row)

        layout.addStretch(1)

        # 开始使用按钮
        start_btn = QPushButton(tr("开始使用"))
        start_btn.setObjectName("primary")
        start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        start_btn.setFixedHeight(t.h_lg)
        start_btn.clicked.connect(self.accept)
        layout.addWidget(start_btn, alignment=Qt.AlignmentFlag.AlignCenter)


# ---------------------------------------------------------------------------
# QStackedWidget 带淡入过渡
# ---------------------------------------------------------------------------


class _StackedWidgetWithFade(QStackedWidget):
    """``QStackedWidget`` 子类: 切换时带淡入过渡。

    实现: 切换前对目标页应用 ``QGraphicsOpacityEffect`` + ``QPropertyAnimation``
    从 0 → 1 淡入 (200ms, OutCubic)。
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._anim_refs: list[QObject] = []

    def fade_switch_to(self, index: int) -> None:
        """切换到 ``index`` 页 (带淡入)。"""
        if index == self.currentIndex():
            return
        self.setCurrentIndex(index)
        widget = self.widget(index)
        if widget is None:
            return
        eff = QGraphicsOpacityEffect(widget)
        eff.setOpacity(0.0)
        widget.setGraphicsEffect(eff)
        anim = QPropertyAnimation(eff, b"opacity", widget)
        anim.setDuration(200)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.start()
        self._anim_refs.append(anim)


# ---------------------------------------------------------------------------
# 主向导
# ---------------------------------------------------------------------------


class OnboardingWizard(QDialog):
    """首次运行初始化向导 (v4: 3 步渐进式)。

    用法 (与 v3 兼容)::

        wizard = OnboardingWizard(parent=window)
        if wizard.exec() == QDialog.DialogCode.Accepted:
            settings = wizard.build_settings(default_settings)
            save_settings(settings)
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("思路 Silo 初始化向导"))
        self.setMinimumSize(640, 520)
        # 主题: 优先继承父窗口, 否则用 midnight
        self._palette = get_palette("midnight")
        try:
            from silo.core.config import load_settings

            self._palette = get_palette(load_settings().ui.theme)
        except Exception:  # noqa: S110 - 主题解析失败用 midnight 兜底
            pass
        if parent is not None:
            import contextlib
            from typing import Any

            with contextlib.suppress(Exception):
                win = parent.window()
                # 父窗口可能是 MainWindow, 其 ``palette`` 属性被覆盖为 :class:`Palette`。
                # 用 ``getattr`` + ``isinstance`` 检测 (mypy 不知道 MainWindow 的覆盖)。
                pal: Any = getattr(win, "palette", None)
                if isinstance(pal, Palette):
                    self._palette = pal

        self._current_step: int = 0
        self._skipped_steps: set[int] = set()
        self._build_ui()

    def _build_ui(self) -> None:
        t = TOKENS
        p = self._palette
        # 整体样式
        self.setStyleSheet(f"QDialog {{ background-color: {p.bg}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 顶部进度指示器
        prog_frame = QFrame()
        prog_frame.setStyleSheet(
            f"QFrame {{ background-color: {p.bg}; border: none; }}"
        )
        prog_layout = QVBoxLayout(prog_frame)
        prog_layout.setContentsMargins(t.sp_8, t.sp_4, t.sp_8, t.sp_2)
        prog_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._progress = _ProgressIndicator(
            total_steps=3, current_step=0, palette=p
        )
        prog_layout.addWidget(
            self._progress, alignment=Qt.AlignmentFlag.AlignCenter
        )
        root.addWidget(prog_frame)

        # 分隔线
        sep = QFrame()
        sep.setObjectName("separator")
        sep.setStyleSheet(
            f"QFrame#separator {{ background-color: {p.border_subtle}; }}"
        )
        root.addWidget(sep)

        # 内容区 (QStackedWidget)
        self._stack = _StackedWidgetWithFade()
        self._stack.setStyleSheet(
            f"QStackedWidget {{ background-color: {p.bg}; }}"
        )
        self._welcome_page = _WelcomePage(palette=p)
        self._datasource_page = _DataSourcePage(palette=p)
        self._privacy_page = _PrivacyPage(palette=p)
        self._stack.addWidget(self._welcome_page)  # index 0
        self._stack.addWidget(self._datasource_page)  # index 1
        self._stack.addWidget(self._privacy_page)  # index 2
        root.addWidget(self._stack, 1)

        # 底部按钮栏
        sep2 = QFrame()
        sep2.setObjectName("separator")
        sep2.setStyleSheet(
            f"QFrame#separator {{ background-color: {p.border_subtle}; }}"
        )
        btn_frame = QFrame()
        btn_frame.setStyleSheet(
            f"QFrame {{ background-color: {p.bg_elevated}; border: none; }}"
        )
        btn_layout = QHBoxLayout(btn_frame)
        btn_layout.setContentsMargins(t.sp_6, t.sp_3, t.sp_6, t.sp_3)
        btn_layout.setSpacing(t.sp_2)

        # 上一步
        self._back_btn = QPushButton(tr("上一步"))
        self._back_btn.setObjectName("ghost")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self._go_back)
        self._back_btn.setVisible(False)
        btn_layout.addWidget(self._back_btn)

        btn_layout.addStretch(1)

        # 跳过
        self._skip_btn = QPushButton(tr("跳过"))
        self._skip_btn.setObjectName("ghost")
        self._skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_btn.clicked.connect(self._skip_current)
        btn_layout.addWidget(self._skip_btn)

        # 下一步 / 完成
        self._next_btn = QPushButton(tr("下一步"))
        self._next_btn.setObjectName("primary")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self._go_next)
        btn_layout.addWidget(self._next_btn)

        root.addWidget(sep2)
        root.addWidget(btn_frame)

        # 信号连接
        self._welcome_page.start_requested.connect(self._go_next)

        # 初始状态
        self._update_button_visibility()

    # ------------------------------------------------------------------
    # 导航
    # ------------------------------------------------------------------

    def _update_button_visibility(self) -> None:
        """根据当前步更新按钮可见性与文案。"""
        step = self._current_step
        # 上一步: 第 0 步隐藏
        self._back_btn.setVisible(step > 0)
        # 跳过: 第 0 步隐藏 (欢迎页只有 "开始")
        self._skip_btn.setVisible(step > 0 and step < 3)
        # 下一步 / 完成
        if step == 0:
            self._next_btn.setText(tr("开始"))
            self._next_btn.setVisible(False)  # 欢迎页用页面内的 "开始" 按钮
        elif step == 1:
            self._next_btn.setText(tr("下一步"))
            self._next_btn.setVisible(True)
        elif step == 2:
            self._next_btn.setText(tr("完成"))
            self._next_btn.setVisible(True)

    def _set_step(self, step: int) -> None:
        """切换到指定步 (带淡入过渡)。"""
        step = max(0, min(step, 2))
        self._current_step = step
        self._progress.set_step(step)
        self._stack.fade_switch_to(step)
        self._update_button_visibility()
        # 步骤特定逻辑
        if step == 0:
            self._welcome_page.play_entrance()
        elif step == 1:
            self._datasource_page.start_probe()

    def _go_next(self) -> None:
        """下一步。"""
        if self._current_step == 2:
            # 隐私页: 完成
            self._finish()
            return
        self._set_step(self._current_step + 1)

    def _go_back(self) -> None:
        """上一步。"""
        if self._current_step > 0:
            self._set_step(self._current_step - 1)

    def _skip_current(self) -> None:
        """跳过当前步。"""
        self._skipped_steps.add(self._current_step)
        self._show_toast(tr("已跳过, 可稍后在设置中配置"))
        if self._current_step == 2:
            # 隐私页跳过 = 用默认 (本地优先)
            self._privacy_page.select_local()
            self._finish()
        else:
            self._set_step(self._current_step + 1)

    def _finish(self) -> None:
        """完成向导: 弹完成对话框 + 接受。"""
        # 清理后台线程
        self._datasource_page.cleanup_thread()
        # 弹完成对话框
        dlg = _CompleteDialog(palette=self._palette, parent=self)
        dlg.exec()
        self.accept()

    # ------------------------------------------------------------------
    # Toast (跳过反馈)
    # ------------------------------------------------------------------

    def _show_toast(self, message: str) -> None:
        """在向导底部显示简短 toast (2 秒后淡出)。"""
        t = TOKENS
        p = self._palette
        toast = QLabel(message)
        toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        toast.setStyleSheet(
            f"QLabel {{ background-color: {p.bg_elevated}; color: {p.text}; "
            f"border: 1px solid {p.border_strong}; border-radius: {t.r_md}px; "
            f"padding: 8px 16px; font-size: {t.fs_sm}px; }}"
        )
        toast.setParent(self)
        toast.adjustSize()
        # 定位到底部居中
        x = (self.width() - toast.width()) // 2
        y = self.height() - toast.height() - 80
        toast.move(max(8, x), max(8, y))
        toast.show()
        toast.raise_()
        # 淡入
        eff = QGraphicsOpacityEffect(toast)
        eff.setOpacity(0.0)
        toast.setGraphicsEffect(eff)
        fade_in_anim = QPropertyAnimation(eff, b"opacity", toast)
        fade_in_anim.setDuration(150)
        fade_in_anim.setStartValue(0.0)
        fade_in_anim.setEndValue(1.0)
        fade_in_anim.start()
        # 2 秒后淡出 + 销毁
        def _fade_out() -> None:
            fade_out = QPropertyAnimation(eff, b"opacity", toast)
            fade_out.setDuration(200)
            fade_out.setStartValue(1.0)
            fade_out.setEndValue(0.0)
            fade_out.finished.connect(toast.deleteLater)
            fade_out.start()

        QTimer.singleShot(2000, _fade_out)

    # ------------------------------------------------------------------
    # 显示事件: 首次显示时播放欢迎页入场动效
    # ------------------------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        # 延迟一点确保布局完成
        QTimer.singleShot(50, self._welcome_page.play_entrance)

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 - Qt override
        super().hideEvent(event)
        self._datasource_page.cleanup_thread()

    # ------------------------------------------------------------------
    # 配置构造 (对外接口, 与 v3 兼容)
    # ------------------------------------------------------------------

    def build_settings(self, base: SiloSettings) -> SiloSettings:
        """根据向导选择构造配置。"""
        from silo.core.config import DataSourceEntry, SiloSettings

        data = base.model_dump()
        data["first_run"] = False

        # 数据源: 仅当未跳过 + 微信已配置时添加
        if 1 not in self._skipped_steps and self._datasource_page.wechat_configured:
            existing = data.get("datasources") or []
            has_wechat = any(ds.get("backend") == "wechat" for ds in existing)
            if not has_wechat:
                existing.append(
                    DataSourceEntry(
                        backend="wechat", enabled=True, display_name=tr("微信")
                    ).model_dump()
                )
            data["datasources"] = existing

        # LLM + 隐私
        selection = self._privacy_page.selection
        if selection == "cloud":
            # 云端增强: 保留 base provider (若已是云端) 或默认 deepseek, 强制 cloud_confirmed
            cur_provider = data.get("llm", {}).get("provider", "none")
            if cur_provider in ("none", "ollama", "lmstudio"):
                cur_provider = "deepseek"
            data["llm"]["provider"] = cur_provider
            data["llm"]["cloud_confirmed"] = True
        else:
            # 本地优先: provider 设为 ollama (若运行) 或 none, 关闭 cloud_confirmed
            if 1 not in self._skipped_steps and self._datasource_page.ollama_running:
                data["llm"]["provider"] = "ollama"
            else:
                data["llm"]["provider"] = "none"
            data["llm"]["cloud_confirmed"] = False

        return SiloSettings(**data)
