# 安全策略 / Security Policy

## 🔒 支持的版本

思路 Silo 处于早期开发阶段。安全修复仅应用于最新发布版本。

| 版本 | 安全修复 |
|------|----------|
| 最新 release | ✅ |
| 旧版本 | ❌(请升级) |

## 📨 报告漏洞

**请不要通过公开 issue 报告安全漏洞。**

如果你发现安全漏洞,请通过以下方式**私密**报告:

- 📧 邮件: 发送至 `security@silo.yry1816186-pixel.dev` (或维护者公开的 GitHub 邮箱)
- 🔒 推荐方式: GitHub 私密安全建议 — [新建 Security Advisory](https://github.com/yry1816186-pixel/Silo/security/advisories/new)
- 🔏 如果你有 PGP, 请加密 (公钥随首发版发布)

**请包含:**
- 漏洞描述与影响范围
- 复现步骤
- 你认为的修复方向(可选)
- 你的联系方式(可选,用于致谢)

**响应承诺:**
- 收到报告后 **48 小时内**确认
- 评估与修复进展在 **7 天内**反馈
- 修复发布后,我们会致谢报告者(除非你要求匿名)

## 🛡 数据安全设计

思路 Silo 的安全边界:

### 本地数据(默认)

| 数据 | 存储位置 | 保护 |
|------|----------|------|
| 应用配置 | `%APPDATA%\silo\config.toml` | 当前用户权限 |
| 应用数据库 | `%APPDATA%\silo\silo.db` | SQLite,当前用户权限 |
| 数据源密钥 | `%APPDATA%\silo\secrets\` | **仅当前用户可读**(`icacls` 限制) |
| 解密产物 | `%APPDATA%\silo\cache\` | 当前用户权限;可一键清除 |

### LLM 推理

- **本地模式(默认)**:消息内容通过 `localhost` 传给本地 Ollama,**不离开本机**
- **云端模式(可选)**:消息内容会**发送到你配置的云端 API**。启用时:
  - 应用**强制弹窗**提醒"数据将离开本机"
  - 你必须**显式确认**才会启用
  - 配置文件中会留下 `llm.provider = "<cloud>"` 记录

### 不做的事(安全红线)

- ❌ **绝不**自动发送消息到任何聊天服务(只读分析)
- ❌ **绝不**自动上传数据到我们的服务器(本项目无服务器)
- ❌ **绝不**在未经你确认的情况下启用云端推理
- ❌ **绝不**将密钥/解密产物包含在崩溃报告或日志中

## ⚠️ 你需要知道的风险

### 数据源解密密钥

如果你启用了聊天客户端数据源,应用会派生/存储该数据源的解密密钥。
这个密钥等同你本地数据的**完整访问权**:

- 不要把它提交到 git(`.gitignore` 已排除)
- 不要分享、上传、截屏给他人
- 卸载应用前,用"清除所有数据"功能清除

### 法律合规

本项目用于分析**你自己的**数据。在不同司法管辖区,读取本地应用数据可能受不同法规约束。
**使用者自行承担所有潜在风险。** 详见 [法律说明](docs/legal.md)。

## 🔐 软件供应链

- 所有 release 制品**Ed25519 签名校验**(`*.sig` 文件)
- 第三方二进制(数据源后端)从上游官方 release 下载并**校验 SHA256**
- 依赖锁定在 `requirements.txt`,CI 跑 `pip-audit` 检查已知漏洞

---

## Security Policy (English)

If you discover a security vulnerability, **do not open a public issue**.

Report privately to: `security@silo.yry1816186-pixel.dev` or via [GitHub Private Security Advisory](https://github.com/yry1816186-pixel/Silo/security/advisories/new).

We acknowledge within **48 hours** and provide assessment feedback within
**7 days**. Reporters are credited (anonymously if preferred) after the fix
is released.

### Data safety

- **Local mode (default)**: message content stays on your device
- **Cloud mode (optional)**: requires explicit confirmation; an audit trail is
  written to config
- **Never**: auto-sends messages, uploads data to our servers, or enables cloud
  inference without your explicit consent
