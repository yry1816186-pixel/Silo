<div align="center">

# 思路 Silo

**本地优先的智能事务助手**

把聊天流里真正要你处理的事捞出来——待办、待收的文件、需要回的话。
推理在你自己的机器上完成，消息内容不出本机。

[![CI](https://github.com/yry1816186-pixel/Silo/actions/workflows/ci.yml/badge.svg)](https://github.com/yry1816186-pixel/Silo/actions/workflows/ci.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

</div>

---

## 现状

写清楚，免得读的人误判：

- 个人项目，版本 2.0.0。**没有预编译安装包**，当前只能从源码运行。
- 没有外部用户，没有遥测，没有云端服务。
- 已实现：数据源插件化、LLM 网关（错误分类 / 重试 / token 预算 / PII 脱敏 / prompt 版本化）、桌面端（悬浮窗、托盘、原生通知、设置向导）、本地 SQLite 存储、反馈学习。
- 未实现：邮件与 IM 数据源、macOS/Linux 安装包、移动端。
- CI 在 GitHub Actions 上跑通：ruff（含 format）、mypy strict、多版本 × 多平台的测试矩阵、pip-audit、wheel 打包验证。

## 它解决什么问题

群聊和私聊里散落着「周五前给我」「文件在群里」「这个你回一下」。
它们不会被任何待办工具接住，因为没人愿意手动录一遍。

Silo 的做法是：只读增量、本地推理、桌面提醒。
重要事项浮出来，其余留在原地——它不接管你的聊天工具，也不替你回话。

## 设计取舍

| 选择 | 放弃 | 原因 |
|------|------|------|
| 本地推理优先 | 效果上限 | 消息内容不出机器，是这类工具能被接受的前提 |
| 规则层先粗筛，模型再判断 | 召回率 | 全量送进模型，成本与延迟都不可接受；宁可漏判也不误判 |
| 只读、不发消息 | 自动化闭环 | 代发消息的错误由用户承担，产品没资格替用户决定 |
| 数据源做成插件 | 开箱覆盖面 | 每个平台的消息格式与合规边界都不同，耦合进核心会一起烂 |

## 快速开始

从源码运行（Python 3.11+）：

```powershell
git clone https://github.com/yry1816186-pixel/Silo.git
cd Silo

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -e ".[dev]"

# 首次运行：初始化向导会引导你选数据源、配本地模型
python -m silo init

# 启动
python -m silo
```

没有本地模型也能启动：界面与规则层可用，语义提取会如实提示「未配置模型」而不是假装成功。

详见 [快速开始文档](docs/getting-started.md)。

## 架构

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

关键设计原则：

- **Core 层零 UI 依赖**，业务逻辑可脱离界面测试
- **数据源可插拔**，聊天客户端只是其中一个后端，由 `DataSource` 接口隔离
- **解密层与解密代码分离**，密钥派生算法在本仓库，内存扫描/偏移由上游 Rust 项目提供
- **LLM 走 LiteLLM 统一抽象**，换 provider 不改业务代码

详见 [架构文档](docs/architecture.md)。

## LLM 提供方

| 类型 | 提供方 | 隐私 | 说明 |
|------|--------|------|------|
| 本地（默认） | Ollama | 全程本机 | 自动检测本地服务，引导拉取 `qwen2.5` |
| 本地 | LM Studio | 全程本机 | OpenAI 兼容端点 |
| 云端（可选） | DeepSeek | 数据出本机 | 启用时强制弹窗提示 |
| 云端 | Qwen / 通义千问 | 数据出本机 | 阿里 DashScope |
| 云端 | GLM / 智谱 | 数据出本机 | Z.AI |
| 云端 | Moonshot / Kimi | 数据出本机 | 长上下文 |

启用任何云端 provider 前，应用会强制弹窗说明「消息内容将离开本机」，由你显式确认。

## 数据与隐私边界

- 本项目**只处理你自己的数据**，请遵守所在地法律法规。
- 本仓库包含 SQLCipher 标准密码学**验证原语**（PBKDF2-HMAC-SHA512 密钥派生 + 页 1 HMAC 比对，见 `key_provider.py`），仅用于校验用户自备的 master key 是否正确。
- 本仓库**不含**进程注入、内存扫描，也不含针对聊天客户端本身的逆向代码。master key 必须由用户自行使用开源工具从自己的进程获取后提供。
- 解密由上游开源 Rust 项目的预编译二进制完成，带签名与 SHA256 校验，本仓库只提供桥接。
- 详见 [SECURITY.md](SECURITY.md) 与 [免责声明](docs/legal.md)。

## 文档

- [快速开始](docs/getting-started.md)
- [架构设计](docs/architecture.md)
- [LLM 提供方配置](docs/llm-providers.md)
- [数据源](docs/data-sources/)
- [故障排查](docs/troubleshooting.md)
- [更新日志](CHANGELOG.md)

## 已完成与未完成

已完成：

- 安全硬化：Qt 跨线程与 IPC 提权、master key 泄露路径、供应链 fail-closed
- 领域层重构：评分配置、截止日期解析、反馈学习器
- LLM 层：错误分类 + 重试 + 流式 + token 预算 + PII 脱敏 + prompt 版本化 + golden set 评测
- 数据源插件化：entry_points 发现、应用自动识别与版本检测、密钥向导
- 桌面端：托盘、原生通知、设置对话框、初始化向导、上下文查看器
- 工程：CI、pre-commit、分层单测（core / datasources / llm / platform / scheduler）、打包脚本

未完成：

- 邮件（IMAP）与更多 IM 数据源
- macOS / Linux 原生通知与安装包
- 移动端伴侣
- 提醒规则自定义（阈值、静默时段）

## 贡献

欢迎提 issue 与 PR，请先读 [贡献指南](CONTRIBUTING.md)。

- [报告问题](https://github.com/yry1816186-pixel/Silo/issues/new?template=bug_report.md)
- [提议功能](https://github.com/yry1816186-pixel/Silo/issues/new?template=feature_request.md)

开发前装好 pre-commit：

```powershell
pip install -e ".[dev]"
pre-commit install
```

## License

[GNU Affero General Public License v3.0 or later](LICENSE)
