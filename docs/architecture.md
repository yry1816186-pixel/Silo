# 架构设计

## 分层架构

Silo 采用严格的分层设计, 每层只依赖下层:

```
┌─────────────────────────────────────────────────┐
│  UI 层 (silo.ui)                                 │
│  PySide6: 主窗口 / 卡片 / 托盘 / 通知 / 主题      │
├─────────────────────────────────────────────────┤
│  应用层 (silo.app)                               │
│  QApplication 装配 + 事件循环                     │
├─────────────────────────────────────────────────┤
│  调度层 (silo.scheduler)                         │
│  状态机式调度器: 定时/事件/手动触发                │
├──────────────────┬──────────────────────────────┤
│  数据源层         │  LLM 层                       │
│  (silo.datasources)│  (silo.llm)                 │
│  可插拔后端        │  LiteLLM 统一抽象             │
├──────────────────┴──────────────────────────────┤
│  核心层 (silo.core)                              │
│  配置 / 模型 / 持久层 / 重要度 / 反馈 / 事件总线   │
├─────────────────────────────────────────────────┤
│  平台层 (silo.platform)                          │
│  跨平台路径 / 单实例锁 / 自启                     │
└─────────────────────────────────────────────────┘
```

## 关键设计原则

### 1. Core 层零 UI 依赖

`silo.core` 不 import 任何 UI 模块。所有业务逻辑可独立测试,
未来可替换 UI 框架(如换 web 界面)而无需改 core。

### 2. 可插拔数据源 {#pluggable-datasources}

数据源通过 `DataSource` 抽象接口接入。新增数据源只需:

```python
class MyDataSource(AbstractDataSource):
    @classmethod
    def meta(cls) -> DataSourceMeta: ...
    def health_check(self) -> HealthReport: ...
    def _fetch_incremental_impl(self, cursor, lookback) -> tuple[list[ChatWindow], int]: ...
```

然后注册:
```python
from silo.datasources.registry import registry
registry.register("my_source", MyDataSource)
```

### 3. 解密代码与业务分离

**本仓库不含解密/内存扫描代码**:
- 密钥派生算法(PBKDF2/HMAC)在 `key_provider.py`(标准密码学原语)
- 实际解密由上游 Rust 二进制完成(通过 `rust_bridge.py` 调用)
- 这降低了法律风险(参见 2026 年腾讯 DMCA 事件)

### 4. LLM 统一抽象

通过 LiteLLM 统一 140+ provider。切换 provider 零代码改动:

```python
# Ollama (本地)
cfg = LLMConfig(provider=LLMProvider.OLLAMA, model="qwen2.5")

# DeepSeek (云端)
cfg = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="sk-...", cloud_confirmed=True)
```

### 5. EventBus 解耦

后端通过 `EventBus` 发布事件, UI 订阅:

```python
bus = get_event_bus()
bus.subscribe(EventType.TODOS_ADDED, lambda count: refresh_ui())
# 后端某处:
bus.publish(EventType.TODOS_ADDED, count=5)
```

### 6. 双层分析

- **规则层(importance)**: 快速过滤明显噪声(碎片/广告/纯链接)
- **LLM 层**: 语义判断,提取真正需要做的待办

这大幅减少 LLM 调用成本,同时保持准确率。

## 线程模型

- **主线程**: Qt UI + 事件循环
- **调度线程**: `Scheduler._loop` 后台刷新
- **IPC 线程**: `SingleInstance` 命令服务端
- **数据源线程**: 每次刷新的数据抓取

跨线程通信通过:
- Qt 信号槽(UI 线程安全)
- EventBus(同步,调用方线程)
- Repository(内部 RLock 线程安全)

## 数据流

```
数据源 (WeChat/Manual)
    │ fetch_incremental
    ▼
List[ChatWindow]
    │ importance.filter_messages
    ▼
过滤后消息
    │ LLM.analyze
    ▼
List[TodoCandidate] + List[FileCandidate]
    │ persist_analysis_result
    ▼
Repository (SQLite)
    │ EventBus.TODOS_ADDED
    ▼
UI 刷新
```

## 测试策略

- **单元测试**: 每个模块独立测试(占 ~80%)
- **集成测试**: 多模块联动(如 mock DB → 解析 → 分析)
- **UI 测试**: pytest-qt(需要显示环境)
- **LLM 测试**: 默认 skip,需 `--run-llm` 显式启用

所有测试通过 ruff + mypy strict + pytest 三重质量门。
