[简体中文](README.md) · [English](README_EN.md)

<div align="center">

# 思路 Silo

**本地优先的智能事务助手**

让本地大模型读懂你的消息流,自动提取待办、文件与会话摘要,桌面常驻提醒。
数据全程不出本机(除非你显式启用云端)。

[![CI](https://img.shields.io/github/actions/workflow/status/yry1816186-pixel/Silo/ci.yml?branch=main&label=CI&logo=github)](docs/actions)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://docs.astral.sh/ruff/)
[![Coverage](https://img.shields.io/badge/coverage-target%20%3E%3D80%25-green.svg)](tests/)

[功能特性](#-功能特性) ·
[快速开始](#-快速开始) ·
[架构](#-架构) ·
[LLM 提供方](#-llm-提供方) ·
[文档](#-文档) ·
[贡献](#-贡献) ·
[路线图](#-路线图)

</div>

---

## 🌟 这是什么?

**思路 Silo** 是一个运行在你电脑上的智能助手。它会:

1. **增量读取**你授权的数据源(默认支持本地聊天客户端的数据,可选手动物理导入)
2. 用**本地大模型**(Ollama)在**你自己的机器上**推理,提取真正需要你去做的待办、待处理的文件、会话摘要
3. 在桌面常驻一个**轻量悬浮窗 + 系统托盘**,重要事项主动提醒
4. 通过**反馈学习** —— 你点"忽略"或"完成",它会调整权重,越用越懂你

**核心理念:隐私优先、本地推理、绝不发消息。**

## ✨ 功能特性

| 特性 | 说明 |
|------|------|
| 🔒 **隐私优先** | 默认全程本地。LLM 推理在你机器上完成,消息内容不发送到任何服务器 |
| 🧠 **本地 LLM** | 基于 Ollama 自动检测,一键引导拉取模型;可选启用云端 API(DeepSeek/Qwen/GLM/Kimi) |
| 🎯 **智能提取** | 规则层粗筛 + LLM 语义判断双层机制,重要度评分过滤噪声,宁可漏判绝不误判 |
| 📋 **待办管理** | 自动去重、老化、优先级标注;支持完成/忽略/查看原文 |
| 📎 **文件提醒** | 自动识别群文件/接收文件,提示你处理 |
| 🪟 **桌面常驻** | PySide6 悬浮窗 + 系统托盘 + 原生通知,深色/浅色/午夜三套主题 |
| 🔄 **反馈学习** | 你忽略/完成的模式会被记住,后续降权,越用越精准 |
| 🧩 **可插拔数据源** | 抽象 `DataSource` 接口,内置聊天客户端 + 手动导入,未来扩展邮件/IM |
| 🤝 **微信联动启动** | 启动 Silo 自动带起微信,或微信启动自动带起 Silo;一键 `silo setup` 自动发现+提取密钥 |
| 🌙 **免打扰时段** | 配置 "23:00-07:00" 时段,提醒静音(紧急可穿透),夜间不被打扰 |
| 📦 **开箱即用** | 提供 Windows 安装包与便携版,自动更新,支持国内镜像加速 |

## 🚀 快速开始

### 方式一:下载安装包(推荐普通用户)

前往 [Releases](https://github.com/yry1816186-pixel/Silo/releases) 下载最新版:

- **`Silo-Setup-vx.y.z.exe`** — 安装版(推荐,带自动更新)
- **`Silo-Portable-x.y.z.zip`** — 便携版(解压即用)

> 🇨🇳 国内访问 GitHub 慢?Releases 页面同时提供阿里云/USTC 镜像下载链接。

### 方式二:从源码运行(开发者)

```powershell
# 1. 克隆
git clone https://github.com/yry1816186-pixel/Silo.git
cd silo

# 2. 创建虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. 安装(含开发依赖)
pip install -e ".[dev]"

# 4. 一键自动配置微信 (需管理员权限 + 微信已登录)
#    自动: 下载 wx_key.dll → 注入微信 Hook 提取密钥 → 检测 Ollama → 首次解密
python -m silo setup

# 5. 启动 (启动时自动带起微信, 见"微信联动启动"功能)
python -m silo
```

> ⚠️ **`silo setup` 需要管理员权限**: wx_key.dll 通过 DLL 注入 Hook 微信进程,
> 需要 `PROCESS_ALL_ACCESS`。请右键 PowerShell → "以管理员身份运行"。
> 首次 setup 会自动下载 [wx_key.dll](https://github.com/ycccccccy/wx_key/releases)
> (约 50MB, 含国内镜像加速)。
>
> 💡 **LLM 自动配置**: 如果本地装了 [Ollama](https://ollama.com), setup 会自动
> 检测并配置为 LLM provider (数据全程本地)。没装也不影响, setup 会提示安装方法。
>
> 💡 **微信联动**: 默认开启"启动 Silo 自动带起微信"。想反向(微信启动带起 Silo)
> 运行 `python -m silo companion install`。查看联动状态用 `python -m silo companion status`。

详见 [快速开始文档](docs/getting-started.md)。

## 🏗 架构

```
┌─────────────────────────────────────────────────────────────┐
│                        PySide6 UI                           │
│  悬浮窗 · 主窗口 · 设置 · 初始化向导 · 托盘 · 通知            │
└────────────────────────┬────────────────────────────────────┘
                         │ Qt 信号/槽 (线程安全)
┌────────────────────────▼────────────────────────────────────┐
│                     Scheduler (调度器)                      │
│  定时刷新 · 事件触发 · 手动触发 · 状态机                     │
└────────────────────────┬────────────────────────────────────┘
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
┌──────────────────┐          ┌─────────────────────┐
│  DataSource × N  │          │      LLM 层         │
│ (可插拔数据源)    │          │  LiteLLM 统一抽象   │
│                  │          │                     │
│ • 聊天客户端      │          │ • 本地 Ollama       │
│ • 手动导入        │          │ • DeepSeek (可选)    │
│ • 邮件(规划中)   │          │ • Qwen / GLM / Kimi │
│ • IM (规划中)    │          │   (可选,需显式启用) │
└────────┬─────────┘          └──────────┬──────────┘
         │                               │
         ▼                               ▼
┌─────────────────────────────────────────────────────────────┐
│                    Core (领域核心,纯逻辑)                    │
│  Models · Repository(SQLite) · Importance · Feedback        │
└─────────────────────────────────────────────────────────────┘
```

**关键设计原则:**
- **Core 层零 UI 依赖**,所有业务逻辑可独立测试
- **数据源可插拔**,聊天客户端只是其中一个后端,通过 `DataSource` 抽象接口隔离
- **解密层与解密代码分离**,密钥派生算法内置,但具体的内存扫描/偏移由上游 Rust 项目提供(本仓库不含解密代码,降低法律风险)
- **LLM 通过 LiteLLM 统一抽象**,切换 provider 零代码改动

详见 [架构文档](docs/architecture.md)。

## 🧠 LLM 提供方

| 类型 | 提供方 | 隐私 | 说明 |
|------|--------|------|------|
| **本地**(默认) | Ollama | ✅ 全程本机 | 自动检测本地服务,一键引导拉取 `qwen2.5` |
| 本地 | LM Studio | ✅ 全程本机 | OpenAI 兼容端点 |
| **云端**(可选) | DeepSeek | ⚠️ 数据出本机 | 性价比最高,启用时强制弹窗提示 |
| 云端 | Qwen / 通义千问 | ⚠️ 数据出本机 | 阿里 DashScope |
| 云端 | GLM / 智谱 | ⚠️ 数据出本机 | Z.AI |
| 云端 | Moonshot / Kimi | ⚠️ 数据出本机 | 长上下文优势 |

> 启用任何云端 provider 前,应用会**强制弹窗**提醒"消息内容将离开本机",由你显式确认。

## 📖 文档

- [快速开始](docs/getting-started.md)
- [架构设计](docs/architecture.md)
- [LLM 提供方配置](docs/llm-providers.md)
- [数据源](docs/data-sources/)
- [故障排查](docs/troubleshooting.md)
- [更新日志](CHANGELOG.md)

## 🤝 贡献

欢迎贡献!请先阅读 [贡献指南](CONTRIBUTING.md)。

- 🐛 [报告 Bug](https://github.com/yry1816186-pixel/Silo/issues/new?template=bug_report.md)
- ✨ [提议功能](https://github.com/yry1816186-pixel/Silo/issues/new?template=feature_request.md)
- 💬 [参与讨论](https://github.com/yry1816186-pixel/Silo/discussions)

开发前请安装 pre-commit hooks:
```powershell
pip install -e ".[dev]"
pre-commit install
```

## 🗺 路线图

- [x] Phase 0 — 工程骨架、CI/CD、质量门禁
- [x] Phase R0 — 抢救修复 (Qt 跨线程/IPC RCE/master key 泄露/供应链 fail-closed)
- [x] Phase R1 — Domain 重构 (ScoringConfig/DueDateParser/FeedbackLearner v2/子串 bug 修复)
- [x] Phase R2 — LLM 层重做 (LLMGateway 错误分类+重试+流式+token 预算/PII 脱敏/prompt 版本化/golden set eval)
- [x] Phase R3 — 数据源插件化 (entry_points 发现/WeChat 自动发现+版本检测+密钥向导/manual mtime 缓存)
- [x] Phase R4 — UI 补齐 (系统托盘/原生通知/设置对话框/初始化向导/上下文查看器/ReminderService)
- [x] Phase R5 — 平台与分发 (客户端自动更新/崩溃报告/keyring 密钥链/CLI 增强)
- [x] Phase R6 — 质量/文档/发布 (E2E 测试/版本号 2.0.0/CHANGELOG)
- [x] **Phase F (v3.0.0) — 彻底可用化升级**:
  修复 `silo setup` 挂死 / 密钥提取导入断链 / collect_db_salts 类型 bug /
  通知线程安全 / 更新器签名恒 True / 设置 PII+预算装饰控件;
  新增 **微信↔Silo 联动启动** / **免打扰时段** / 设置热重载 / Rust SHA manifest 动态拉取
- [x] **Phase G (v3.0.1) — 解密链路修复**:
  重写 `db_decryptor.py` SQLCipher 4 页面组装算法 (逐字对齐 wechat-dump-rs
  参考实现, 保留 reserve 区, 9 个 round-trip 测试验证);
  修复 `backend.py` health_check 三重 bug; 顺手修 settings.py NameError /
  companion.py 可变默认值等真 bug; ruff 全绿 (94 个历史 lint 清零)
- [x] **Phase H (v3.0.2) — 端到端打通 (wx_key.dll 集成)**:
  放弃 wechat-dump-rs (暴力扫描 + DMCA), 改用 [ycccccccy/wx_key]
  (https://github.com/ycccccccy/wx_key) 的 **DLL 注入 Hook** 方案提取密钥
  (微信自己调用 `setCipherKey` 时拦截, 毫秒级 100% 准确);
  首次 `silo setup` 自动下载 wx_key.dll + 检测 Ollama 自动配置 + 触发首次解密;
  真机验证 21/21 db 通过, 解密出 10726 联系人 + 390 消息表
- [x] **Phase I (v3.0.3) — 零命令行体验 (双击即用)**:
  双击桌面图标自动完成全部初始化 (无需 `silo setup`); 启动 silo 带起微信,
  退出 silo 关闭微信 (优雅退出 + 强制兜底); 已有有效 key 自动复用跳过提取

**未来规划:**
- 邮件数据源 (IMAP) / Telegram / 更多 IM 集成
- macOS / Linux 原生通知 + 安装包
- 移动端伴侣
- LLM 流式输出 + 多模型并发
- 提醒规则自定义 (用户配置阈值/静默时段)

## ⚖️ 法律与免责

- 本项目以 **AGPL-3.0** 开源
- 本工具仅用于分析**你自己的**数据。请遵守相关法律法规
- **关于加密数据读取**: 本仓库包含 SQLCipher 4 标准密码学**解密原语**
  (PBKDF2-HMAC-SHA512 密钥派生 + AES-256-CBC + HMAC-SHA512, 在
  `key_provider.py` + `db_decryptor.py`), 用于解密用户自有的微信数据库。
  解密算法**逐字对齐**开源参考实现 [wechat-dump-rs]
  (https://github.com/0xlane/wechat-dump-rs/blob/master/wxdump/src/lib.rs)
- **关于密钥提取**: master key 由 [wx_key](https://github.com/ycccccccy/wx_key)
  (MIT 许可) 的 DLL 注入 Hook 方式获取。本仓库**不分发** wx_key.dll, 首次
  `silo setup` 时从其官方 GitHub release 自动下载。本项目仅提供 ctypes 桥接
  调用 (`wxkey_backend.py`), 不含 DLL 源码
- 详见 [SECURITY.md](SECURITY.md) 与 [免责声明](docs/legal.md)

## 📄 License

[GNU Affero General Public License v3.0 or later](LICENSE)
