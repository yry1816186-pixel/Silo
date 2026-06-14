"""可插拔数据源后端。

每个数据源实现 :class:`silo.datasources.base.DataSource` 抽象接口。
内置实现:

- :mod:`silo.datasources.wechat` — 聊天客户端后端 (复用 SQLCipher 算法)
- :mod:`silo.datasources.manual` — 手动物理文件导入 (JSON/CSV)
"""

from __future__ import annotations

__all__: list[str] = []
