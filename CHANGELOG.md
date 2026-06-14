# Changelog

All notable changes to **思路 Silo** are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] — 2026-06-15

### 🎉 v2 彻底升级

v2 是对 v1 (1.0.0a0) 的全面重做, 修复了大量崩溃/安全/可用性缺陷,
补齐了 README 公开承诺但 v1 缺失的核心功能。

### 🔒 安全修复 (P0)

- **IPC pickle RCE**: 单实例 IPC 从 pickle 改为 JSON + 命令白名单 (v1 本机任意进程可 RCE)
- **master key 泄露**: 微信密钥从命令行 argv 改走 stdin; DEBUG 日志不再打印完整命令
- **供应链 fail-closed**: Rust 后端 SHA256 缺失时拒绝安装 (v1 静默跳过校验)
- **Apple Silicon 架构**: 修复 `sys.machine` typo (v1 永远下载 x86_64)
- **数据丢失防护**: `silo data reset` 默认要求确认 + 自动备份 (v1 一键清空不可逆)

### ✨ 新功能

- **系统托盘** (`platform/tray.py`): 常驻托盘 + 未读数 badge + 右键菜单 + 双击显示
- **原生通知** (`platform/notifications.py`): 三层降级 (native API → Qt tray → log)
- **提醒服务** (`core/reminder.py`): 闭环"提取 → 提醒 → 完成"; 定时扫描 due_at, 即将到期/已过期通知
- **设置对话框** (`ui/dialogs/settings.py`): 4 分页 (通用/LLM/数据源/隐私)
- **初始化向导** (`ui/dialogs/wizard.py`): QWizard 3 步引导 (欢迎/数据源自动发现/LLM)
- **上下文查看器** (`ui/dialogs/context_viewer.py`): "查看原文"按钮实现
- **LLMGateway** (`llm/gateway.py`): 错误分类重试 + token 预算 + PII 脱敏 + 健康检查
- **PII 脱敏** (`llm/pii.py`): 手机/邮箱/身份证/银行卡/IP/wxid/URL 7 类 (仅云端)
- **token 预算** (`llm/budget.py`): 日 token + 成本双上限 + 持久化 + 16 个模型单价
- **Golden set 评测** (`llm/eval.py` + `tests/eval/golden/`): 16 个标注样本, CI 跑 Precision/Recall/F1 回归
- **数据源插件化** (`datasources/registry.py`): 真正的 `entry_points` 发现机制
- **WeChat 自动发现** (`datasources/wechat/discovery.py`): 注册表扫描 + 版本检测 + 账号枚举
- **客户端自动更新** (`platform/updater.py`): 消费 `latest.yml` + Ed25519 验签 + SHA256 校验
- **崩溃报告** (`platform/crash_reporter.py`): 全局 excepthook + crash log + GUI 对话框
- **OS 密钥链** (`platform/secret_store.py`): Win Credential Manager / macOS Keychain / Linux Secret Service
- **CLI 增强**: `silo config get/set/list/path`, `silo upgrade`, `silo stop`, `silo data import`
- **`silo doctor` 深化**: DB 完整性 + Ollama 连通性 + IPC 端口 + 磁盘空间检查

### 🐛 缺陷修复

- **Qt 跨线程崩溃**: 调度器后台线程不再直接操作 widget (v1 头号崩溃源), 通过 `_SignalRelay` marshal 到主线程
- **`@me` 子串误判**: 用户名 "Li" 不再误匹配 "@Lily" (精确等值比较)
- **dismiss pattern 子串误杀**: "提交报告" 不再误杀 "请勿提交报告" (token 重叠 + 否定词检测)
- **`LINK_ONLY_RE` TLD 漏匹配**: 补全 .io/.dev/.me/.top/.xyz 等
- **manual 后端全文重解析**: 改为 mtime 缓存 (v1 每 tick 重读 50MB)
- **`cmd_refresh` 死代码**: `serve()` 真正接入 `run_app`, PING 内置命令
- **`record_todo_dismiss_by_id` 静默失败**: 返回 bool, 不再让 UI 误以为成功
- **错误粒度压平**: provider 用 `classify_exception` 区分 429/401/timeout/context overflow
- **事件总线吞 async handler**: conftest 不再误 skip 路径含 "llm" 的纯单元测试

### 🔧 重构

- **Domain 层**: `ScoringConfig` 可配置; `DueDateParser` 解析中文时间; `Todo` 加 `due_at`/`confidence`/`source_sender_id`; `FeedbackLearner` 按发送人维度 + 时间衰减 + undo
- **prompt 版本化**: `PROMPT_VERSION = "2.0.0-zh"`, 配合 golden set 防漂移
- **Repository**: todos 表加列 + 自动迁移; `upcoming_due_todos` / `overdue_todos` (供 ReminderService)

### 📊 测试

- 从 217 个测试增长到 381+ 个 (R0-R6 各阶段配套测试)
- 新增 E2E 集成测试 (完整 refresh 链路)
- 新增 golden set 评测框架

### ⚖️ 法律陈述对齐

README 与 `wechat/__init__.py` 改为诚实披露: 本仓库包含 SQLCipher 标准验证原语 (用于校验用户自备密钥), 不含进程注入/内存扫描代码。

## [1.0.0a0] — Phase 0 工程骨架

- 项目元数据 `pyproject.toml` (PEP 621)
- 双语 README
- AGPL-3.0-or-later 许可证
- Ruff + Mypy + Pytest 配置
- Pre-commit hooks
- GitHub Actions CI workflow
- 源码目录骨架

## 版本约定

- **主版本号**: `1.x` 本地优先助手基本盘; `2.x` 全面重做 (安全/可用性/功能补齐)
- **次版本号**: 新增功能 (向前兼容)
- **修订号**: Bug 修复与微小改进 (向前兼容)
