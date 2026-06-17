# 数据源

Silo 通过可插拔的 `DataSource` 接口支持多种数据来源。

## 内置数据源

| 数据源 | 说明 | 风险 |
|--------|------|------|
| [聊天客户端](wechat.md) | 自动读取本地 IM 客户端的加密数据库 | 需解密 |
| [手动导入](manual.md) | 从 JSON/CSV 文件导入 | 无风险 |

## 开发自己的数据源

实现 `AbstractDataSource` 接口:

```python
from silo.datasources.base import (
    AbstractDataSource, ChatWindow, RawMessage,
    DataSourceMeta, HealthReport, HealthStatus,
)

class MyDataSource(AbstractDataSource):
    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(
            id="my_source",
            name="我的数据源",
            description="...",
        )

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(self, cursor, lookback_seconds):
        # 读取新消息, 返回 (List[ChatWindow], new_cursor)
        ...

# 注册
from silo.datasources.registry import registry
registry.register("my_source", MyDataSource)
```

详见 [架构设计](../architecture.md#pluggable-datasources)。
