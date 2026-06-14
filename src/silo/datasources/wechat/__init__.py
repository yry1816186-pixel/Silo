"""聊天客户端数据源后端。

法律边界 (v2 透明披露)
----------------------

本仓库**包含** SQLCipher 标准密码学**验证原语** (在 :mod:`key_provider`),
用于校验用户从外部工具 (如 ``wx_key``) 自备的 master key 是否正确。
具体包含:

- PBKDF2-HMAC-SHA512 密钥派生 (256000 轮, SQLCipher 4 默认参数)
- HMAC-SHA512 页 1 完整性比对 (用于确认密钥正确)

本仓库**不含**:

- 进程注入 / 内存扫描代码 (获取 master key 的部分)
- 任何针对微信客户端本身的逆向或 hook

也就是说: silo 能 *验证* 一把密钥对不对, 但**不能自己获取**密钥。
用户必须自行运行开源的 ``wx_key`` 等工具从自己机器上的微信进程拿到密钥,
粘贴给 silo。silo 用 :mod:`key_provider` 校验后, 把密钥交给上游 Rust 二进制
完成解密。

请确保你仅分析**你自己**的聊天数据, 并遵守所在地法律法规。
"""

from __future__ import annotations

__all__: list[str] = []
