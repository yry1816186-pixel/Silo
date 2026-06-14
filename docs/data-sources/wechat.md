# 聊天客户端数据源

## 概述

此数据源自动读取本地聊天客户端的加密数据库, 增量提取消息。

> ⚠️ 此功能需要解密数据库。请确保你有合法权限访问该数据。

## 工作原理

```
本地 IM 客户端运行中
    │
    ▼ (1) 提取解密密钥 (用户手动用上游工具完成)
    │
    │  (2) 下载 Rust 解密后端 (首次使用)
    ▼
    │
    │  (3) 调用 Rust 后端: 加密 db → 明文 SQLite
    ▼
解密后的 SQLite
    │
    │  (4) Silo 增量读取 (按时间窗口)
    ▼
List[ChatWindow]
```

## 配置

### 必填字段

| 字段 | 说明 |
|------|------|
| `db_dir` | 加密数据库目录 (通常是 `xwechat_files/<wxid>/db_storage`) |
| `passphrase_hex` | 64 位十六进制解密密钥 |

### 可选字段

| 字段 | 默认 | 说明 |
|------|------|------|
| `decrypted_dir` | 缓存目录 | 解密产物存放位置 |
| `include_chats` | `[]` (全部) | 只分析这些会话 |
| `exclude_chats` | `[]` | 排除这些会话 |
| `analyze_groups` | `true` | 是否分析群消息 |

## 设置步骤

### 1. 提取解密密钥

用上游工具(如 `wx_key`)提取 64 位十六进制密钥。

> 本仓库不含密钥提取工具。请从上游项目获取。

### 2. 下载 Rust 解密后端

首次使用时 Silo 会自动提示下载, 或手动:

```powershell
python scripts/download_rust_backend.py
python scripts/verify_rust_backend.py
```

### 3. 配置数据源

通过初始化向导:

```powershell
silo init
```

或手动编辑 `config.toml`。

## 隐私与安全

- 解密过程**完全本地**, 数据不上传
- 密钥存储在 `%APPDATA%/silo/secrets/` (icacls 锁定)
- 解密缓存在 `%APPDATA%/silo/cache/` (可一键清除)
- Silo **绝不**向聊天服务器发送任何请求

## 法律说明

详见 [法律说明](../legal.md)。
