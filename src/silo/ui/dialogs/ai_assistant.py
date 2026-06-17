"""AI 助手对话框 (ChatGPT 式对话界面) — v3 重构。

用户输入自然语言问题, agent 自主搜索微信消息/文件/待办, LLM 总结回答。

v3 改进:
    - 顶部标题栏带「清空对话」按钮
    - 欢迎卡片 + 快捷问题 chips (点击直接问)
    - AI 回答带「📋 复制」按钮
    - 输入框支持 Shift+Enter 换行, Enter 发送 (QTextEdit)
    - 气泡宽度自适应内容, 跨主题正确
    - 错误用 Toast 提示而非塞进气泡

异步模型: 用户发送 → 后台线程跑 AgentEngine.run → Signal 回主线程追加 AI 气泡。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QGuiApplication, QKeyEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from silo.agent.engine import AgentEngine, AgentResponse

log = logging.getLogger(__name__)


# 快捷问题
_QUICK_QUESTIONS = [
    "今天有哪些必须处理的事?",
    "最近谁发了文件?",
    "本周有哪些截止事项?",
    "帮我找保研相关消息",
]


class _AgentRelay(QObject):
    """跨线程信号中转: 后台线程调 forward, Qt 自动 marshal 到主线程。"""

    result_ready = Signal(object)
    error_ready = Signal(str)
    progress_ready = Signal(str)

    def forward_result(self, result: object) -> None:
        self.result_ready.emit(result)

    def forward_error(self, err: str) -> None:
        self.error_ready.emit(err)

    def forward_progress(self, msg: str) -> None:
        self.progress_ready.emit(msg)


class _InputEdit(QTextEdit):
    """输入框: Enter 发送, Shift+Enter 换行。"""

    send_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)  # 换行
            else:
                self.send_requested.emit()
                event.accept()
            return
        super().keyPressEvent(event)


class AIAssistantDialog(QDialog):
    """AI 助手对话对话框 (v3)。"""

    def __init__(
        self,
        agent_engine: AgentEngine,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._engine = agent_engine
        self._history: list[dict] = []
        self._thread: object | None = None
        self._pending_user_msg: str = ""
        self._thinking_label: QLabel | None = None

        self.setWindowTitle("AI 助手")
        self.setMinimumSize(600, 640)
        self.resize(640, 720)

        self._build_ui()

    # ==================================================================
    # UI
    # ==================================================================

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- 顶部标题栏 ----
        header = QFrame()
        header.setObjectName("inset")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(16, 10, 12, 10)
        h_layout.setSpacing(8)

        title = QLabel("AI 助手")
        title.setStyleSheet(
            "font-size: 15px; font-weight: 600; border: none; background: transparent;"
        )
        h_layout.addWidget(title)

        subtitle = QLabel("消息 · 文件 · 待办")
        subtitle.setObjectName("faint")
        h_layout.addWidget(subtitle)
        h_layout.addStretch()

        self._clear_btn = QPushButton("清空")
        self._clear_btn.setObjectName("ghost")
        self._clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_btn.setToolTip("清空当前对话")
        self._clear_btn.clicked.connect(self._clear_chat)
        h_layout.addWidget(self._clear_btn)
        layout.addWidget(header)

        # ---- 对话滚动区 ----
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._chat_container = QWidget()
        self._chat_layout = QVBoxLayout(self._chat_container)
        self._chat_layout.setContentsMargins(16, 16, 16, 16)
        self._chat_layout.setSpacing(12)
        self._chat_layout.addStretch()

        self._scroll.setWidget(self._chat_container)
        layout.addWidget(self._scroll, stretch=1)

        # 欢迎卡片
        self._add_welcome_card()

        # ---- 底部输入区 ----
        input_frame = QFrame()
        input_frame.setObjectName("inset")
        input_layout = QVBoxLayout(input_frame)
        input_layout.setContentsMargins(12, 8, 12, 8)
        input_layout.setSpacing(6)

        self._input = _InputEdit()
        self._input.setPlaceholderText("询问消息、文件或待办")
        self._input.setFixedHeight(64)
        self._input.send_requested.connect(self._on_send)
        input_layout.addWidget(self._input)

        # 发送按钮行
        btn_row = QHBoxLayout()
        btn_row.setContentsMargins(0, 0, 0, 0)
        btn_row.addStretch()
        self._send_btn = QPushButton("发送")
        self._send_btn.setObjectName("primary")
        self._send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._send_btn.setFixedWidth(96)
        self._send_btn.clicked.connect(self._on_send)
        btn_row.addWidget(self._send_btn)
        input_layout.addLayout(btn_row)

        layout.addWidget(input_frame)
        self._input.setFocus()

    def _add_welcome_card(self) -> None:
        """欢迎卡片 + 快捷问题。"""
        bubble = self._make_ai_container("可以直接问:")
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, bubble)

        # 快捷问题 chips
        chips_row = QWidget()
        chips_layout = QHBoxLayout(chips_row)
        chips_layout.setContentsMargins(0, 0, 0, 0)
        chips_layout.setSpacing(6)
        for q in _QUICK_QUESTIONS:
            chip = QPushButton(q)
            chip.setObjectName("ghost")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setStyleSheet(chip.styleSheet() + " padding: 4px 10px; font-size: 12px;")
            chip.clicked.connect(lambda checked, text=q: self._ask(text))
            chips_layout.addWidget(chip)
        chips_layout.addStretch()
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, chips_row)

    # ==================================================================
    # 气泡构造
    # ==================================================================

    def _add_user_bubble(self, text: str) -> None:
        bubble = self._make_bubble(text, align_right=True, role="user")
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, bubble)
        self._scroll_to_bottom()

    def _add_ai_bubble(
        self, text: str, sources: list[dict] | None = None
    ) -> tuple[QWidget, QLabel]:
        """添加 AI 气泡。返回 (容器 widget, 正文 label)。

        返回正文 label, 供"思考中"占位后续更新文案。
        """
        container = self._make_ai_container(text, sources=sources)
        self._chat_layout.insertWidget(self._chat_layout.count() - 1, container)
        self._scroll_to_bottom()
        body_label = getattr(container, "body_label", None)
        return container, body_label  # type: ignore[return-value]

    def _make_ai_container(self, text: str, sources: list[dict] | None = None) -> QWidget:
        """AI 气泡容器 (左对齐, 含复制按钮 + 来源)。"""
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(4)

        wrap = QHBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)
        bubble = QFrame()
        bubble.setObjectName("ai_bubble")
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(4)

        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setStyleSheet("border: none; background: transparent;")
        bl.addWidget(label)
        outer.body_label = label  # type: ignore[attr-defined]

        # 来源
        if sources:
            labels = self._format_sources(sources)
            if labels:
                src_label = QLabel("来源: " + labels)
                src_label.setObjectName("faint")
                src_label.setStyleSheet("border: none; background: transparent; padding-top: 4px;")
                bl.addWidget(src_label)

        # 复制按钮 (右下角小按钮)
        copy_row = QHBoxLayout()
        copy_row.addStretch()
        copy_btn = QPushButton("复制")
        copy_btn.setObjectName("ghost")
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.setStyleSheet(
            "padding: 2px 8px; font-size: 11px; border: none; background: transparent;"
        )
        copy_btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
        copy_row.addWidget(copy_btn)
        bl.addLayout(copy_row)

        bubble.setMaximumWidth(460)
        wrap.addWidget(bubble)
        wrap.addStretch()
        outer_layout.addLayout(wrap)
        return outer

    def _make_bubble(self, text: str, *, align_right: bool, role: str) -> QWidget:
        """用户气泡 (右对齐)。"""
        outer = QWidget()
        outer_layout = QVBoxLayout(outer)
        outer_layout.setContentsMargins(0, 0, 0, 0)

        wrap = QHBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)
        bubble = QFrame()
        bubble.setObjectName("user_bubble")
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(14, 10, 14, 10)

        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setStyleSheet("border: none; background: transparent;")
        bl.addWidget(label)

        bubble.setMaximumWidth(420)
        if align_right:
            wrap.addStretch()
            wrap.addWidget(bubble)
        else:
            wrap.addWidget(bubble)
            wrap.addStretch()
        outer_layout.addLayout(wrap)
        return outer

    @staticmethod
    def _format_sources(sources: list[dict]) -> str:
        def _label_for(s: dict) -> str:
            kind = s.get("kind")
            if kind == "todo":
                return s.get("title") or s.get("source_chat") or "待办"
            if kind == "file":
                return s.get("title") or s.get("name") or s.get("chat") or "文件"
            return s.get("chat") or s.get("sender") or "消息"

        labels: list[str] = []
        seen: set[str] = set()
        for s in sources:
            lab = _label_for(s)
            if lab and lab not in seen:
                seen.add(lab)
                labels.append(lab)
        text = " · ".join(labels[:4])
        if len(labels) > 4:
            text += f" 等 {len(labels)} 项"
        return text

    # ==================================================================
    # 发送 / 异步
    # ==================================================================

    def _ask(self, text: str) -> None:
        """从快捷问题 chips 触发。"""
        self._input.setPlainText(text)
        self._on_send()

    def _on_send(self) -> None:
        """用户点击发送 / 回车。"""
        text = self._input.toPlainText().strip()
        if not text or self._thread is not None:
            return

        self._add_user_bubble(text)
        self._input.clear()
        self._send_btn.setEnabled(False)
        self._send_btn.setText("处理中")

        self._pending_user_msg = text
        _, thinking_label = self._add_ai_bubble("正在查找相关信息")
        self._thinking_label = thinking_label

        self._relay = _AgentRelay()
        self._relay.result_ready.connect(self._on_agent_done)
        self._relay.error_ready.connect(self._on_agent_error)
        self._relay.progress_ready.connect(self._on_agent_progress)

        def _bg_run() -> None:
            try:
                result = self._engine.run(
                    text,
                    list(self._history),
                    progress=self._relay.forward_progress,
                )
                self._relay.forward_result(result)
            except Exception as e:
                log.exception("agent 后台运行异常")
                self._relay.forward_error(str(e))

        import threading as _threading

        self._thread = _threading.Thread(target=_bg_run, name="silo-agent", daemon=True)
        self._thread.start()

    def _on_agent_progress(self, msg: str) -> None:
        label = getattr(self, "_thinking_label", None)
        if label is not None:
            try:
                label.setText(msg)
            except RuntimeError:
                self._thinking_label = None

    def _on_agent_done(self, result: AgentResponse) -> None:
        """agent 完成, 把最后一个 AI 气泡替换成正式回答。"""
        self._remove_last_ai_bubble()
        self._thinking_label = None

        self._add_ai_bubble(result.answer, sources=result.sources)

        user_msg = getattr(self, "_pending_user_msg", "")
        if user_msg:
            self._history.append({"role": "user", "content": user_msg})
        self._history.append({"role": "assistant", "content": result.answer})
        self._history = self._history[-20:]

        self._reset_input()

    def _on_agent_error(self, err: str) -> None:
        self._remove_last_ai_bubble()
        self._thinking_label = None
        self._add_ai_bubble(f"出错了: {err}")
        self._reset_input()

    def _remove_last_ai_bubble(self) -> None:
        """移除最后一个 AI 气泡 (通常是"思考中"占位)。"""
        if self._chat_layout.count() > 2:
            last = self._chat_layout.itemAt(self._chat_layout.count() - 2)
            if last and last.widget():
                last.widget().deleteLater()

    def _reset_input(self) -> None:
        self._send_btn.setEnabled(True)
        self._send_btn.setText("发送")
        self._input.setFocus()
        self._thread = None

    def _clear_chat(self) -> None:
        """清空对话历史。"""
        # 移除所有气泡 (保留底部 stretch)
        while self._chat_layout.count() > 1:
            item = self._chat_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._history.clear()
        self._thinking_label = None
        self._add_welcome_card()

    def _scroll_to_bottom(self) -> None:
        from PySide6.QtCore import QTimer

        def _scroll() -> None:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.maximum())

        QTimer.singleShot(50, _scroll)

    def closeEvent(self, event: object) -> None:  # noqa: N802
        super().closeEvent(event)  # type: ignore[arg-type]


__all__ = ["AIAssistantDialog"]
