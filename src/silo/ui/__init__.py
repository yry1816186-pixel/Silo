"""PySide6 界面层。

- :mod:`main_window` — 主窗口
- :mod:`widgets` — 复用卡片组件 (待办/文件/会话/悬浮条)
- :mod:`dialogs` — 对话框 (设置/向导/原文/LLM 配置)
- :mod:`themes` — QSS 主题系统

线程模型: UI 仅在主线程操作, 后端通过 Qt 信号通知。
"""

from __future__ import annotations

__all__: list[str] = []
