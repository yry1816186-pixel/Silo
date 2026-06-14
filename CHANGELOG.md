# Changelog

All notable changes to **思路 Silo** are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] — 2026-06-15

### 🎯 v3 彻底可用化升级

v2.0.0 名义上"完成",但核心用户链路多处断裂 (一键配置命令挂死、微信密钥提取
导入断链、供应链 SHA 全空导致 fail-closed、更新器签名校验形同虚设、设置 UI
的 PII/预算控件是装饰、通知声称线程安全实则不然)。v3 把这些全部修好, 并补齐
用户最需要的"微信 ↔ Silo 联动启动"与"免打扰时段"。

### 🐛 关键缺陷修复 (v2 的空头承诺全部兑现)

- **`silo setup` 命令挂死** (CLI 头号 bug): v2 在 argparse 注册了 `setup` 子命令
  但 `dispatch()` 无对应分支 → 落到 `cmd_run` → 启动完整 GUI 永久挂起。
  v3 新增 `cmd_setup`, 真正调用 `auto_setup_wechat` 端到端跑通 (实测: 自动发现
  微信目录、自动启动微信、从内存提取 master key、写入 config)
- **微信密钥提取导入断链**: `auto_setup.py` 的 `from scripts.extract_wechat_key
  import ...` 在打包/安装时无法解析 (scripts 不在包内)。新增包内模块
  `datasources/wechat/key_extractor.py`, scripts 版本退化为 shim
- **`collect_db_salts` 类型 bug**: 函数期望目录, 但调用方传入单个 db 文件时
  `rglob` 不匹配 → 返回空 → 密钥验证永远失败。改为兼容文件入参 + `filter_name`
- **`LLMError(msg, provider=...)` TypeError**: `LLMError` 不接受 kwarg, 响应解析
  失败路径会抛 TypeError 而非预期错误
- **通知线程安全**: v2 docstring 声称"任意线程可调用, 内部 marshal", 实际把
  marshal 责任甩给调用方。v3 引入 `_NotifyRelay` (QObject + Signal), `notify()`
  自动检测线程并 marshal (后台线程不再崩 Qt)
- **更新器签名校验恒 True**: `_verify_signature` 在公钥缺失时返回 True,
  README 的 Ed25519 承诺形同虚设。改为严格: 公钥缺失即失败 (除非显式
  `SILO_UPDATE_ALLOW_UNSIGNED=1`); `check_for_updates` 始终尝试验签
- **设置 UI PII/预算控件是装饰**: `_pii_check` 强制 disabled、预算 spinbox 从不
  读取。改为可配置并持久化 (新增 `LLMConfig.pii_redaction` /
  `daily_token_limit` / `daily_cost_limit_yuan`, `create_gateway` 从中派生)
- **健康检查状态降级**: 无 db_dir 但发现目录时返回 WARNING (与测试/语义不符),
  改为 ERROR + 建议 details

### ✨ 新功能

- **微信 ↔ Silo 联动启动** (`platform/companion.py`) — 用户核心需求:
  - 启动 Silo 时自动拉起微信 (`launch_wechat_with_silo`, 默认开)
  - 微信启动时自动拉起 Silo (`launch_silo_with_wechat`, Run 键自启)
  - 微信退出时可选同步退出 Silo (`quit_silo_when_wechat_exits`)
  - 后台线程监控微信进程, 非阻塞, 失败不致命
  - CLI `silo companion {status|install|uninstall|on|off}`
  - 设置对话框新增"微信联动"分页
- **免打扰时段** (`ReminderConfig.quiet_hours`): "HH:MM-HH:MM" (可跨午夜),
  时段内即将到期静音、已过期可选紧急穿透
- **设置热重载**: 保存配置后发布 `CONFIG_CHANGED` 事件, 主题即时生效, 不再
  强制重启提示
- **`silo companion` CLI**: 查看联动状态 / 安装 / 卸载 / 开关
- **Rust 后端 SHA manifest 动态拉取**: 硬编码 SHA 缺失时从 release 的
  `silo-backend-sha256.json` 拉取, 保留 fail-closed 语义且不依赖手动复制
- **provider `is_available` 真正 ping**: 本地 provider 真正请求一次 host
  (Ollama `/api/tags` / LM Studio `/v1/models`), 不再仅 `import litellm`

### 🔧 重构

- 仓库 URL 全项目统一为 `yry1816186-pixel/Silo` (原 README/pyproject/updater
  用 `silo-assistant/silo`, installer 用 `yry1816186-pixel/Silo`, 不一致)
- `single_instance.py` docstring 修正: pickle → JSON (与 R0 安全修复对齐)
- 向导 "稍后配置" 选项正确落盘 (原代码会清空已有数据源)
- `closeEvent` 最小化到托盘从配置读 (不再依赖外部 monkey-patch)
- 状态消息 "+N 待办 / ✓ 已刷新" 真正停留 2s (原只写注释, 倒计时每秒覆盖)
- `apply_update` 不再丢弃带 `downloaded_path` 的 `UpdateInfo`

### 📊 测试

- 从 388 → 402 个测试 (新增 `tests/unit/test_v3_overhaul.py` 16 个)
- 覆盖: collect_db_salts 文件入参 / key_extractor 导入 / companion 配置与模块 /
  CLI dispatch / LLMConfig pii+预算 / 免打扰时段解析 / 通知 relay / LLMError 修复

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
