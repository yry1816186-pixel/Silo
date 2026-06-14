"""SQLCipher 4 密钥派生算法 (复用自原项目 ``key_import.py``, 算法逐字保留)。

法律策略: 本模块**只包含纯算法** (PBKDF2/HMAC, 标准密码学原语),
不含任何内存扫描/进程注入代码。密钥来源由用户提供:

- 用户手动用上游工具 (如 wx_key) 提取 64hex passphrase
- 或从已运行的微信进程内存提取 (由上游 Rust 二进制完成)
- 本模块接收 passphrase, 派生 per-DB enc_key, HMAC 校验

SQLCipher 4 wire format:
    - Page size: 4096 bytes
    - Salt: 前 16 字节 (page 1)
    - Reserve: 80 bytes (IV 16 + HMAC 64)
    - Key derivation: PBKDF2-HMAC-SHA512, 256000 iterations
    - MAC key salt: salt XOR 0x3A, 2 PBKDF2 iterations
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
import logging
import struct
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# SQLCipher 4 wire format 常量
PAGE_SZ = 4096
KEY_SZ = 32
SALT_SZ = 16
RESERVE_SZ = 80
IV_SZ = 16
HMAC_SZ = 64
PBKDF2_ITERS = 256000  # SQLCipher 4 标准迭代次数


# ---------------------------------------------------------------------------
# 核心算法 (逐字保留自原项目, 经验证正确)
# ---------------------------------------------------------------------------


def derive_mac_key(enc_key: bytes, salt: bytes) -> bytes:
    """从 enc_key 派生 mac_key (用于 HMAC 校验)。

    算法: mac_salt = salt XOR 0x3A, PBKDF2-HMAC-SHA512(enc_key, mac_salt, 2 iterations)。
    """
    mac_salt = bytes(b ^ 0x3A for b in salt)
    return hashlib.pbkdf2_hmac("sha512", enc_key, mac_salt, 2, dklen=KEY_SZ)


def derive_enc_key(passphrase: bytes, salt: bytes) -> bytes:
    """从 passphrase 用 PBKDF2(256000) 派生 enc_key。

    Args:
        passphrase: 32 字节密码短语 (wx_key 返回的 64hex 解码后)。
        salt: 16 字节 salt (db 文件前 16 字节)。

    Returns:
        32 字节 enc_key。
    """
    return hashlib.pbkdf2_hmac("sha512", passphrase, salt, PBKDF2_ITERS, dklen=KEY_SZ)


def verify_passphrase(passphrase: bytes, db_page1: bytes) -> tuple[bool, bytes]:
    """用 passphrase 派生 enc_key 后做 HMAC 校验。

    Args:
        passphrase: 32 字节密码短语。
        db_page1: db 文件第一页 (至少 4096 字节)。

    Returns:
        ``(是否验证通过, 派生后的 enc_key)``
    """
    if len(db_page1) < PAGE_SZ:
        return False, b""
    salt = db_page1[:SALT_SZ]
    enc_key = derive_enc_key(passphrase, salt)
    mac_key = derive_mac_key(enc_key, salt)
    hmac_data = db_page1[SALT_SZ : PAGE_SZ - RESERVE_SZ + IV_SZ]
    stored_hmac = db_page1[PAGE_SZ - HMAC_SZ : PAGE_SZ]
    hm = hmac_mod.new(mac_key, hmac_data, hashlib.sha512)
    hm.update(struct.pack("<I", 1))  # page number = 1
    return hm.digest() == stored_hmac, enc_key


# ---------------------------------------------------------------------------
# Salt 收集
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DBSaltInfo:
    """单个 db 文件的 salt 信息。"""

    rel_path: str  # 相对 db_dir 的路径
    abs_path: str  # 绝对路径
    salt_hex: str  # 16 字节 salt 的 hex
    page1: bytes  # 第一页原始字节 (4096)


def collect_db_salts(
    db_dir: str | Path, *, filter_name: str | None = None
) -> list[DBSaltInfo]:
    """遍历 db_dir 收集所有 .db 文件的 salt。

    跳过 -wal/-shm/-journal 副本和小于一页的文件。

    Args:
        db_dir: db 目录 (兼容传入单个 db 文件: 自动取其父目录)。
        filter_name: 仅收集该文件名的 salt (用于单文件 key 验证场景)。

    Returns:
        :class:`DBSaltInfo` 列表。
    """
    db_dir = Path(db_dir)
    # 兼容: 传入单个 db 文件时, 自动定位到其父目录
    if db_dir.is_file():
        if filter_name is None:
            filter_name = db_dir.name
        db_dir = db_dir.parent
    out: list[DBSaltInfo] = []
    for path in _filter_iter(db_dir, filter_name):
        try:
            if path.stat().st_size < PAGE_SZ:
                continue
            page1 = path.read_bytes()[:PAGE_SZ]
        except OSError:
            continue
        if len(page1) < PAGE_SZ:
            continue
        out.append(
            DBSaltInfo(
                rel_path=str(path.relative_to(db_dir)),
                abs_path=str(path),
                salt_hex=page1[:SALT_SZ].hex(),
                page1=page1,
            )
        )
    return out


def _iter_db_files(root: Path) -> Iterator[Path]:
    """枚举 db 目录下的 .db 文件 (跳过 wal/shm)。"""
    for path in root.rglob("*.db"):
        name = path.name
        if name.endswith("-wal") or name.endswith("-shm") or name.endswith("-journal"):
            continue
        yield path


def _filter_iter(root: Path, filter_name: str | None) -> Iterator[Path]:
    """带可选文件名过滤的 db 枚举。"""
    if filter_name is None:
        yield from _iter_db_files(root)
        return
    for path in _iter_db_files(root):
        if path.name == filter_name:
            yield path


# ---------------------------------------------------------------------------
# Passphrase 解析
# ---------------------------------------------------------------------------


def parse_passphrase(raw: str) -> bytes:
    """把用户输入的 passphrase 解析为 32 字节。

    接受格式:
    - 64 位 hex 字符串 (wx_key 输出格式)
    - 带或不带 0x 前缀
    - 大小写不敏感

    Args:
        raw: 原始输入字符串。

    Returns:
        32 字节 passphrase。

    Raises:
        ValueError: 格式无效。
    """
    s = raw.strip().lower()
    if s.startswith("0x"):
        s = s[2:]
    if s.startswith("x'") and s.endswith("'"):
        s = s[2:-1]
    # 去除可能的空白/换行
    s = "".join(s.split())
    if len(s) != 64:
        msg = f"passphrase 应为 64 位 hex (32 字节), 得到 {len(s)} 字符"
        raise ValueError(msg)
    try:
        return bytes.fromhex(s)
    except ValueError as e:
        msg = f"passphrase 含非 hex 字符: {e}"
        raise ValueError(msg) from e


# ---------------------------------------------------------------------------
# 批量验证
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class VerificationResult:
    """passphrase 批量验证结果。"""

    verified: int
    total: int
    failed: list[str]  # 验证失败的 rel_path


def verify_passphrase_against_dbs(
    passphrase: bytes, db_dir: str | Path
) -> tuple[VerificationResult, dict[str, bytes]]:
    """用 passphrase 验证 db_dir 下所有 .db 文件。

    Args:
        passphrase: 32 字节密码短语。
        db_dir: db_storage 目录。

    Returns:
        ``(VerificationResult, {rel_path: enc_key})``
        仅返回验证成功的 enc_key。
    """
    salts = collect_db_salts(db_dir)
    keys: dict[str, bytes] = {}
    failed: list[str] = []
    for info in salts:
        ok, enc_key = verify_passphrase(passphrase, info.page1)
        if ok:
            keys[info.rel_path] = enc_key
        else:
            failed.append(info.rel_path)
    result = VerificationResult(verified=len(keys), total=len(salts), failed=failed)
    log.info(
        "passphrase 验证: %d/%d 成功, %d 失败",
        result.verified,
        result.total,
        len(failed),
    )
    return result, keys


__all__ = [
    "HMAC_SZ",
    "IV_SZ",
    "KEY_SZ",
    "PAGE_SZ",
    "PBKDF2_ITERS",
    "RESERVE_SZ",
    "SALT_SZ",
    "DBSaltInfo",
    "VerificationResult",
    "collect_db_salts",
    "derive_enc_key",
    "derive_mac_key",
    "parse_passphrase",
    "verify_passphrase",
    "verify_passphrase_against_dbs",
]
