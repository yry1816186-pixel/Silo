"""聊天客户端数据源后端。

本仓库**不含**解密/内存扫描代码, 仅含:
- :mod:`key_provider` — SQLCipher 密钥派生 (PBKDF2/HMAC, 纯算法, 复用自原项目)
- :mod:`message_parser` — 解密后 SQLite 的消息解析 (复用自原项目 delta_fetch)
- :mod:`rust_bridge` — 调用上游 Rust 解密二进制的桥接
- :mod:`binary_manager` — 下载/校验/版本管理 Rust 二进制
- :mod:`backend` — :class:`DataSource` 实现

法律策略: 解密二进制由用户从上游官方 release 下载 (带 Ed25519 签名校验),
本仓库只提供桥接逻辑与密钥派生算法。
"""

from __future__ import annotations

__all__: list[str] = []
