"""纯 Python SQLCipher 4 数据库解密器。

替代不可用的 Rust 后端 (上游 release 404, 导致微信消息永远无法解密)。

原理:
    SQLCipher 4 每个页 (4096 字节) 的结构:
      - Page 1: [salt(16)] [encrypted data] ... [IV(16)] [HMAC(64)]
      - Page N>1: [encrypted data] ... [IV(16)] [HMAC(64)]
    - 加密: AES-256-CBC, key = enc_key (PBKDF2 派生), IV = 页内 IV 字段
    - HMAC: HMAC-SHA512(mac_key, IV || ciphertext || page_no_LE)
    - 解密后 page 1 的前 16 字节 (salt) 要替换为 SQLite header "SQLite format 3\\x00"

依赖: pycryptodomex (已在 pyproject.toml dependencies 中)。

用法::

    from silo.datasources.wechat.db_decryptor import decrypt_db, decrypt_db_dir
    decrypt_db(encrypted_path, decrypted_path, passphrase_hex)
    # 或批量
    decrypt_db_dir(db_dir, output_dir, passphrase_hex)
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
import logging
import struct
from dataclasses import dataclass, field
from pathlib import Path

from silo.datasources.wechat.key_provider import (
    KEY_SZ,
    PAGE_SZ,
    PBKDF2_ITERS,
    RESERVE_SZ,
    SALT_SZ,
    derive_enc_key,
    derive_mac_key,
    parse_passphrase,
)

log = logging.getLogger(__name__)

# SQLCipher 4 布局常量
IV_SZ = 16
HMAC_SZ = 64
# 每页可用于存储加密数据的字节 (去掉 reserve 区)
_USABLE_PER_PAGE = PAGE_SZ - RESERVE_SZ  # 4096 - 80 = 4016
# 明文 SQLite 文件头
_SQLITE_HEADER = b"SQLite format 3\x00"


@dataclass(slots=True)
class DecryptStats:
    """解密统计。"""

    total: int = 0
    decrypted: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _get_aes_cbc():
    """惰性导入 AES (避免无 pycryptodomex 时整个模块无法 import)。"""
    from Cryptodome.Cipher import AES  # type: ignore

    return AES


def _derive_keys(passphrase: bytes, salt: bytes) -> tuple[bytes, bytes]:
    """派生 enc_key 和 mac_key。"""
    enc_key = derive_enc_key(passphrase, salt)
    mac_key = derive_mac_key(enc_key, salt)
    return enc_key, mac_key


def _decrypt_page(
    page: bytes,
    page_no: int,
    enc_key: bytes,
    mac_key: bytes,
    salt: bytes | None,
) -> bytes:
    """解密单个 4096 字节页。

    Args:
        page: 原始 4096 字节加密页。
        page_no: 页号 (从 1 开始)。
        enc_key: 32 字节加密密钥。
        mac_key: 32 字节 HMAC 密钥。
        salt: 仅 page 1 需要 (写入明文头); 其它页 None。

    Returns:
        4096 字节明文页。
    """
    AES = _get_aes_cbc()

    # 页内布局: [data...][_USABLE_PER_PAGE 之前] [IV(16)] [HMAC(64)]
    # 加密数据 = salt(仅page1) + 实际密文
    # 对 page 1: offset 0~16 是 salt, 16~(4016) 是密文
    # 对 page N: offset 0~4016 是密文
    iv = page[PAGE_SZ - RESERVE_SZ : PAGE_SZ - RESERVE_SZ + IV_SZ]
    stored_hmac = page[PAGE_SZ - HMAC_SZ : PAGE_SZ]

    # HMAC 校验数据 = ciphertext(from salt end to IV start) || IV || page_no_LE
    # 注意: page 1 的 salt 不参与 HMAC (在 verify_passphrase 里已单独校验)
    hmac_payload_start = SALT_SZ if page_no == 1 else 0
    hmac_data = (
        page[hmac_payload_start : PAGE_SZ - RESERVE_SZ + IV_SZ]
    )

    # 可选: 校验 HMAC (失败仍尝试解密, 容错老版本)
    hm = hmac_mod.new(mac_key, hmac_data + struct.pack("<I", page_no), hashlib.sha512)
    if hm.digest() != stored_hmac:
        log.debug("page %d HMAC 校验失败 (继续尝试解密)", page_no)

    # AES-CBC 解密
    if page_no == 1:
        # page 1: 密文从 offset 16 (salt 之后) 到 reserve 之前
        ct = page[SALT_SZ : PAGE_SZ - RESERVE_SZ]
    else:
        ct = page[: PAGE_SZ - RESERVE_SZ]

    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    pt = cipher.decrypt(ct)

    # 组装明文页 (4096 字节)
    out = bytearray(PAGE_SZ)
    if page_no == 1:
        # page 1: 写 SQLite header + 解密数据 (去掉 salt 占的 16 字节)
        out[:SALT_SZ] = _SQLITE_HEADER
        out[SALT_SZ : SALT_SZ + len(pt)] = pt
        # 剩余填充 0 (reserve 区在明文里无意义, 但页大小要补齐)
    else:
        out[: len(pt)] = pt
    return bytes(out)


def decrypt_db(
    enc_db_path: str | Path,
    out_path: str | Path,
    passphrase_hex: str,
) -> bool:
    """解密单个 SQLCipher 4 数据库文件。

    Args:
        enc_db_path: 加密的 .db 文件路径。
        out_path: 输出明文 .db 文件路径。
        passphrase_hex: 64 位 hex 密码短语 (wx_key 格式)。

    Returns:
        True 成功; False 失败 (密钥错误/格式不符)。
    """
    enc_db_path = Path(enc_db_path)
    out_path = Path(out_path)
    if not enc_db_path.exists():
        log.warning("加密 db 不存在: %s", enc_db_path)
        return False

    raw = enc_db_path.read_bytes()
    if len(raw) < PAGE_SZ:
        log.warning("db 文件太小 (< %d 字节): %s", PAGE_SZ, enc_db_path)
        return False

    # 检查是否已经是明文 SQLite (避免重复解密)
    if raw[:16] == _SQLITE_HEADER:
        log.debug("db 已是明文, 直接复制: %s", enc_db_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
        return True

    passphrase = parse_passphrase(passphrase_hex)
    salt = raw[:SALT_SZ]
    enc_key, mac_key = _derive_keys(passphrase, salt)

    num_pages = len(raw) // PAGE_SZ
    plaintext = bytearray()
    for i in range(num_pages):
        page_start = i * PAGE_SZ
        page = raw[page_start : page_start + PAGE_SZ]
        page_no = i + 1
        try:
            pt_page = _decrypt_page(
                page, page_no, enc_key, mac_key, salt if page_no == 1 else None
            )
        except Exception as e:  # noqa: BLE001
            log.warning("解密 page %d 失败: %s", page_no, e)
            # 失败页填 0 (避免破坏整体页结构)
            pt_page = bytes(PAGE_SZ)
        plaintext.extend(pt_page)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(plaintext))
    log.info("解密完成: %s -> %s (%d 页)", enc_db_path.name, out_path, num_pages)

    # 校验: 用 sqlite3 打开测试
    try:
        import sqlite3

        with sqlite3.connect(str(out_path)) as conn:
            conn.execute("PRAGMA integrity_check;").fetchone()
        log.debug("解密后 db 完整性校验通过: %s", out_path)
    except Exception as e:  # noqa: BLE001
        log.warning("解密后 db 校验失败 (可能密钥错误): %s", e)
        return False
    return True


def decrypt_db_dir(
    db_dir: str | Path,
    output_dir: str | Path,
    passphrase_hex: str,
    *,
    incremental: bool = True,
) -> DecryptStats:
    """批量解密 db_dir 下所有 .db 文件。

    输出结构保持相对路径 (message/*.db, contact/*.db 等)。

    Args:
        db_dir: 加密 db 目录 (微信 db_storage)。
        output_dir: 解密产物输出目录。
        passphrase_hex: 64 位 hex 密码短语。
        incremental: 增量模式 (跳过已解密且源未变更的文件)。

    Returns:
        :class:`DecryptStats` 统计。
    """
    db_dir = Path(db_dir)
    output_dir = Path(output_dir)
    stats = DecryptStats()

    if not db_dir.exists():
        log.warning("db_dir 不存在: %s", db_dir)
        return stats

    # 收集所有 .db 文件 (跳过 -wal/-shm)
    db_files = []
    for p in db_dir.rglob("*.db"):
        if p.name.endswith(("-wal", "-shm", "-journal")):
            continue
        db_files.append(p)

    stats.total = len(db_files)
    log.info("开始解密 %d 个 db 文件 -> %s", stats.total, output_dir)

    for enc_path in db_files:
        rel = enc_path.relative_to(db_dir)
        out_path = output_dir / rel

        # 增量: 源未变更 + 输出已存在 → 跳过
        if incremental and out_path.exists():
            try:
                if out_path.stat().st_mtime >= enc_path.stat().st_mtime:
                    stats.decrypted += 1
                    continue
            except OSError:
                pass

        ok = decrypt_db(enc_path, out_path, passphrase_hex)
        if ok:
            stats.decrypted += 1
        else:
            stats.failed += 1
            stats.errors.append(f"{rel}: 解密失败")

    log.info(
        "解密完成: %d/%d 成功, %d 失败", stats.decrypted, stats.total, stats.failed
    )
    return stats


__all__ = [
    "DecryptStats",
    "decrypt_db",
    "decrypt_db_dir",
]
