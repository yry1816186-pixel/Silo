"""上下文查看器 — "查看原文" 按钮的实现 (v3 重构)。

v1: 按钮是死的。
v2: 实现了对话框, 但用硬编码浅色 ``#FFE0B2/#333``, 在深色主题下完全看不清;
    而且渲染成普通标签列表, 不是聊天气泡。
v3 重构:
    - 真正的聊天气泡风格 (左/右对齐, 触发消息高亮)
    - 严格使用 Palette, 不硬编码颜色, 跨主题正确
    - 顶部信息卡 + 底部操作栏 (复制全部 / 关闭)
    - 加载中显示骨架, 无数据显示 EmptyState
    - 支持鼠标滚轮 + 键盘 PgUp/PgDn 滚动

流程:
    1. 从 :class:`Todo.extracted_from_msg_fp` 找到触发消息指纹
    2. 在对应数据源调用 :meth:`DataSource.fetch_context` 取前后消息
    3. 渲染成聊天气泡风格的只读列表
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Todo
from silo.ui.themes.manager import TOKENS, get_palette
from silo.ui.widgets.common import EmptyState, Skeleton
from silo.ui.widgets.fmt import format_short_time

if TYPE_CHECKING:
    from silo.datasources.base import AbstractDataSource
    from silo.datasources.registry import DataSourceRegistry

log = logging.getLogger(__name__)


class ContextViewerDialog(QDialog):
    """上下文查看对话框。

    用法::

        dlg = ContextViewerDialog(todo=todo, registry=registry, parent=window)
        dlg.exec()
    """

    def __init__(
        self,
        todo: Todo,
        *,
        registry: DataSourceRegistry | None = None,
        data_sources: list[AbstractDataSource] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._todo = todo
        self._registry = registry
        self._data_sources = data_sources or []
        self._messages: list = []
        # v4: 默认用当前配置主题 (原硬编码 "midnight" 在 LIGHT 主题下闪烁错配)
        self._palette = get_palette("light")
        try:
            from silo.core.config import load_settings

            self._palette = get_palette(load_settings().ui.theme)
        except Exception:  # noqa: S110 - 主题解析失败用 light 兜底, 不影响功能
            pass
        # 尝试继承父窗口的主题 (优先级最高)
        if parent is not None:
            import contextlib

            with contextlib.suppress(Exception):
                win = parent.window()
                if hasattr(win, "palette"):
                    self._palette = win.palette  # type: ignore[assignment]

        self.setWindowTitle(f"原文上下文 — {todo.title[:30]}")
        self.setMinimumSize(520, 600)
        self.resize(560, 680)
        self._build_ui()
        self._show_loading()
        # 延迟加载, 让 UI 先渲染
        from PySide6.QtCore import QTimer

        QTimer.singleShot(50, self._load_context)

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        p = self._palette
        t = TOKENS
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- 顶部信息卡 ----
        info = QFrame()
        info.setObjectName("inset")
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(t.sp_4, t.sp_3, t.sp_4, t.sp_3)
        info_layout.setSpacing(t.sp_1)

        title = QLabel(self._todo.title)
        title.setWordWrap(True)
        title.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_md}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        info_layout.addWidget(title)

        meta_parts: list[str] = []
        if self._todo.source_chat:
            meta_parts.append(f"来源: {self._todo.source_chat}")
        meta_parts.append(f"优先级: {self._todo.priority.label_zh}")
        if self._todo.source_msg_ts:
            meta_parts.append(
                datetime.fromtimestamp(self._todo.source_msg_ts).strftime("%m-%d %H:%M")
            )
        meta = QLabel("  ·  ".join(meta_parts))
        meta.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_xs}px; border: none; background: transparent;"
        )
        info_layout.addWidget(meta)
        layout.addWidget(info)

        # ---- 消息滚动区 ----
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(t.sp_4, t.sp_3, t.sp_4, t.sp_4)
        self._content_layout.setSpacing(t.sp_2)
        self._content_layout.addStretch()
        self._scroll.setWidget(self._content)
        layout.addWidget(self._scroll, 1)

        # ---- 底部操作栏 ----
        bottom = QFrame()
        bottom.setObjectName("inset")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(t.sp_4, t.sp_2, t.sp_4, t.sp_2)
        bl.setSpacing(t.sp_2)

        hint = QLabel("↑↓ 滚动查看 · 高亮的是触发该待办的消息")
        hint.setObjectName("faint")
        bl.addWidget(hint)
        bl.addStretch()

        copy_btn = QPushButton("📋 复制全部")
        copy_btn.setObjectName("ghost")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_all)
        bl.addWidget(copy_btn)

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("primary")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bl.addWidget(close_btn)
        layout.addWidget(bottom)

    def _show_loading(self) -> None:
        self._clear_content()
        for _ in range(5):
            self._add_widget(Skeleton(48))

    def _clear_content(self) -> None:
        while self._content_layout.count() > 1:
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_widget(self, w: QWidget) -> None:
        self._content_layout.insertWidget(self._content_layout.count() - 1, w)

    # ------------------------------------------------------------------
    # 数据加载
    # ------------------------------------------------------------------

    def _load_context(self) -> None:
        """从数据源加载上下文消息。"""
        ts = self._todo.source_msg_ts
        if not ts:
            self._show_empty(
                "📭",
                "无关联消息",
                "该待办没有关联原始消息时间戳, 无法查看上下文。",
            )
            return

        sources = self._data_sources
        if not sources and self._registry is not None:
            sources = []

        for ds in sources:
            try:
                msgs = ds.fetch_context(
                    chat_id=self._todo.source_wxid,
                    around_timestamp=ts,
                    count=20,
                )
                if msgs:
                    self._messages = msgs
                    self._render_messages()
                    return
            except Exception:
                log.debug(
                    "数据源 %s 读取上下文失败",
                    ds.__class__.__name__,
                    exc_info=True,
                )

        self._show_empty(
            "🗂️",
            "无法加载原文",
            "可能数据源未配置, 或消息已超过保留期限。",
        )

    # ------------------------------------------------------------------
    # 渲染
    # ------------------------------------------------------------------

    def _render_messages(self) -> None:
        """渲染消息列表 (聊天气泡风格)。"""
        p = self._palette
        t = TOKENS
        self._clear_content()
        trigger_widget: QWidget | None = None

        for msg in self._messages:
            is_trigger = (
                self._todo.extracted_from_msg_fp
                and msg.fingerprint == self._todo.extracted_from_msg_fp
            )
            is_mine = _is_self_message(msg)

            # 单条消息: 头像/名字 + 气泡
            row = QFrame()
            row_layout = QVBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(2)

            # 头部: 时间 + 发送者
            time_str = format_short_time(msg.timestamp)
            sender = (msg.sender_display or "?").strip()
            head_text = f"{sender}  ·  {time_str}"
            head = QLabel(head_text)
            head.setStyleSheet(
                f"color: {p.text_faint}; font-size: {t.fs_xs}px; "
                f"border: none; background: transparent; padding-left: 4px;"
            )
            if is_mine:
                head.setAlignment(Qt.AlignmentFlag.AlignRight)
            row_layout.addWidget(head)

            # 气泡
            text = msg.text or f"[{msg.msg_type.value}]"
            bubble = QLabel(text)
            bubble.setWordWrap(True)
            bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            bubble.setMaximumWidth(420)
            bubble.setMinimumHeight(28)
            # 选中样式
            if is_trigger:
                bubble.setObjectName("msg_highlight")
                bubble.setText("👉 " + text)
            elif is_mine:
                bubble.setObjectName("msg_mine")
            else:
                bubble.setObjectName("msg_other")
            # padding via inline style (QSS 已设背景, 这里补 padding)
            bubble.setStyleSheet(bubble.styleSheet() + " padding: 8px 12px;")

            wrap = QHBoxLayout()
            wrap.setContentsMargins(0, 0, 0, 0)
            if is_mine:
                wrap.addStretch()
                wrap.addWidget(bubble)
            else:
                wrap.addWidget(bubble)
                wrap.addStretch()
            row_layout.addLayout(wrap)

            self._add_widget(row)
            if is_trigger:
                trigger_widget = row

        # 滚到底部附近 (触发消息位置)
        from PySide6.QtCore import QTimer

        def _scroll_to_trigger() -> None:
            bar = self._scroll.verticalScrollBar()
            if trigger_widget is not None:
                y = trigger_widget.mapTo(self._content, trigger_widget.rect().topLeft()).y()
                bar.setValue(max(0, y - self._scroll.viewport().height() // 3))
            else:
                bar.setValue(bar.maximum())

        QTimer.singleShot(80, _scroll_to_trigger)

    def _show_empty(self, icon: str, title: str, subtitle: str) -> None:
        self._clear_content()
        self._add_widget(EmptyState(icon, title, subtitle, palette=self._palette))

    # ------------------------------------------------------------------
    # 操作
    # ------------------------------------------------------------------

    def _copy_all(self) -> None:
        """复制全部消息文本到剪贴板。"""
        lines = []
        for msg in self._messages:
            time_str = format_short_time(msg.timestamp)
            sender = (msg.sender_display or "?").strip()
            text = msg.text or f"[{msg.msg_type.value}]"
            lines.append(f"[{time_str}] {sender}: {text}")
        if lines:
            QGuiApplication.clipboard().setText("\n".join(lines))


def _is_self_message(msg: object) -> bool:
    """判断 RawMessage 是否来自当前用户。"""
    sender_id = str(getattr(msg, "sender_id", "") or "").lower()
    sender_display = str(getattr(msg, "sender_display", "") or "").strip().lower()
    return sender_display in {"me", "我", "自己"} or sender_id in {"me", "self"}


__all__ = ["ContextViewerDialog"]
