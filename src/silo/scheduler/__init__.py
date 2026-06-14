"""调度引擎。

- :mod:`engine` — 状态机式调度器 (复用原项目 scheduler.py)
- :mod:`triggers` — 定时/事件/手动触发器

与 UI 解耦: 通过 Qt 信号槽通知状态变化, 不直接操作 UI。
"""

from __future__ import annotations

__all__: list[str] = []
