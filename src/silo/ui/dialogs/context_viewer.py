"""上下文查看器 (R4 新增) — "查看原文"按钮的实现。

v1 的 ``💬 原文`` 按钮是死的 (``app.py`` 只 log "Phase 5 待实现")。
v2 实现一个对话框, 展示该待办对应消息前后的原始上下文 (同一会话 N 条)。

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
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Todo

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
        self.setWindowTitle(f"原文上下文 — {todo.title[:30]}")
        self.setMinimumSize(480, 560)
        self._build_ui()
        self._load_context()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)

        # 顶部: 待办信息
        info = QLabel(
            f"<b>{self._todo.title}</b><br>"
            f"<span style='color: #888;'>来源: {self._todo.source_chat or self._todo.source_wxid}</span><br>"
            f"<span style='color: #888;'>优先级: {self._todo.priority.label_zh}</span>"
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        # 滚动区: 消息列表
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(8, 8, 8, 8)
        self._content_layout.setSpacing(4)
        self._content_layout.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

    def _load_context(self) -> None:
        """从数据源加载上下文消息。"""
        ts = self._todo.source_msg_ts
        if not ts:
            self._show_placeholder("⚠️ 该待办没有关联原始消息时间戳")
            return

        # 找到对应的数据源
        sources = self._data_sources
        if not sources and self._registry is not None:
            # 从 registry 构造 (需要 config, 这里简化为遍历已注册的)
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
                log.debug("数据源 %s 读取上下文失败", ds.__class__.__name__, exc_info=True)

        self._show_placeholder("（无法加载原文上下文 — 可能数据源未配置或消息已过期）")

    def _render_messages(self) -> None:
        """渲染消息列表 (简单标签风格, 聊天气泡留给 R6 美化)。"""
        # 清空旧的
        while self._content_layout.count() > 1:
            item = self._content_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for msg in self._messages:
            time_str = datetime.fromtimestamp(msg.timestamp).strftime("%H:%M")
            sender = msg.sender_display or "?"
            text = msg.text or f"[{msg.msg_type.value}]"
            # 高亮触发该待办的那条
            is_trigger = (
                self._todo.extracted_from_msg_fp
                and msg.fingerprint == self._todo.extracted_from_msg_fp
            )
            prefix = "👉 " if is_trigger else "   "
            style = (
                "background: #FFE0B2; padding: 4px; border-radius: 4px;"
                if is_trigger
                else "color: #333; padding: 2px;"
            )
            label = QLabel(f"{prefix}<b>[{time_str}] {sender}:</b> {text}")
            label.setWordWrap(True)
            label.setStyleSheet(style)
            self._content_layout.insertWidget(self._content_layout.count() - 1, label)

    def _show_placeholder(self, text: str) -> None:
        """显示占位提示。"""
        label = QLabel(text)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("color: #888; padding: 40px;")
        self._content_layout.insertWidget(self._content_layout.count() - 1, label)


__all__ = ["ContextViewerDialog"]
