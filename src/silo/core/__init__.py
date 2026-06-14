"""领域核心层 (纯逻辑, 无 UI / IO 依赖)。

本层是整个应用的"大脑", 不得 import 任何 UI 或重型 IO 模块。

子模块:
- :mod:`config` — pydantic-settings 配置
- :mod:`models` — 领域数据模型 (Todo/File/Session/Contact)
- :mod:`repository` — SQLite 持久层
- :mod:`importance` — 重要度评分 (复用自原项目)
- :mod:`feedback` — 反馈学习
- :mod:`events` — 内部事件总线
"""

from __future__ import annotations

__all__: list[str] = []
