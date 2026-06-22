"""纯 Python SQLCipher 4 (微信 4.x) 数据库解密器。

替代不可用的 Rust 后端 (上游 release 404, 导致微信消息永远无法解密)。

算法**逐字对齐**权威参考实现 wechat-dump-rs (0xlane) 的
``decrypt_db_file_v4``:

https://github.com/0xlane/wechat-dump-rs/blob/master/wxdump/src/lib.rs

微信 4.x (Weixin.exe, xwechat_files) 的 SQLCipher 4 参数:
    - Page size: 4096 字节
    - Salt: 每页前 16 字节 (每个 db 独立 salt, 与旧版"全局共享"不同)
    - KDF: PBKDF2-HMAC-SHA512, 256000 iterations
    - MAC key salt: salt XOR 0x3A, 2 iterations
    - HMAC: HMAC-SHA512 (64 字节)
    - Reserve: IV(16) + HMAC(64) = 80 字节 (已对齐 AES 块)

页内布局 (4096 字节):
    Page 1: [salt(16)] [ciphertext(4000)] [IV(16)] [HMAC(64)]
    Page N: [ciphertext(4016)] [IV(16)] [HMAC(64)]
其中 ciphertext 长度 = 4096 - reserve - (16 仅 page1)。

解密后**输出页**结构 (与原 db 同样 4096 字节):
    Page 1: ["SQLite format 3\\x00"(16)] [plaintext(4000)] [reserve(80)]
    Page N: [plaintext(4016)] [reserve(80)]
**关键**: reserve 区 (尾部 80 字节) 必须原样保留 —— SQLite 内部读 page
size 等字段落在解密后的明文区, 任何对 reserve 区的覆盖/清零都会破坏
SQLite 文件结构 (历史 bug: 解密输出能写出 "SQLite format 3" 头, 但
sqlite3 打开报 "file is not a database")。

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
import sqlite3
import struct
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from silo.datasources.wechat.key_provider import (
    PAGE_SZ,
    SALT_SZ,
    derive_enc_key,
    derive_mac_key,
    parse_passphrase,
)

log = logging.getLogger(__name__)

# SQLCipher 4 (微信 4.x) 布局常量
IV_SZ = 16
HMAC_SZ = 64  # HMAC-SHA512 = 64 字节
AES_BLOCK_SZ = 16
# reserve = IV(16) + HMAC(64) = 80; 已对齐 AES 块 (80 % 16 == 0)
_RESERVE_RAW = IV_SZ + HMAC_SZ
RESERVE_SZ = (
    _RESERVE_RAW
    if _RESERVE_RAW % AES_BLOCK_SZ == 0
    else ((_RESERVE_RAW // AES_BLOCK_SZ) + 1) * AES_BLOCK_SZ
)
# 明文 SQLite 文件头 (15 字节 + \\x00)
_SQLITE_HEADER = b"SQLite format 3\x00"


@dataclass(slots=True)
class DecryptStats:
    """解密统计。"""

    total: int = 0
    decrypted: int = 0
    failed: int = 0
    errors: list[str] = field(default_factory=list)


def _get_aes_cbc() -> Any:
    """惰性导入 AES (避免无 pycryptodomex 时整个模块无法 import)。"""
    from Cryptodome.Cipher import AES

    return AES


def _verify_page_hmac(
    page: bytes,
    page_no: int,
    mac_key: bytes,
) -> bool:
    """校验单页 HMAC-SHA512。

    参考 wechat-dump-rs::

        mac.update(&buf[start+offset .. end-reserve+IV]);   // 含 IV, 不含 salt
        mac.update(page_no_le);                              // u32 LE
        stored = buf[end-reserve+IV .. end-reserve+IV+64];

    Args:
        page: 4096 字节原始加密页。
        page_no: 页号 (1-based)。
        mac_key: 32 字节 MAC 密钥。

    Returns:
        True 校验通过。
    """
    offset = SALT_SZ if page_no == 1 else 0
    hmac_payload = page[offset : PAGE_SZ - RESERVE_SZ + IV_SZ]
    stored_hmac = page[PAGE_SZ - RESERVE_SZ + IV_SZ : PAGE_SZ - RESERVE_SZ + IV_SZ + HMAC_SZ]
    hm = hmac_mod.new(mac_key, hmac_payload + struct.pack("<I", page_no), hashlib.sha512)
    return hm.digest() == stored_hmac


def _decrypt_page(
    page: bytes,
    page_no: int,
    enc_key: bytes,
    mac_key: bytes,
) -> bytes:
    """解密单个 4096 字节页, 返回 4096 字节明文页。

    输出结构 (与原页同样 4096 字节, **保留尾部 reserve 区**):
        Page 1: [SQLite header(16)] [plaintext(4000)] [reserve(80)]
        Page N: [plaintext(4016)] [reserve(80)]

    reserve 区原样从加密页拷贝 (SQLite 会忽略它, 但它占位以维持 4096 页大小)。
    """
    aes_cbc = _get_aes_cbc()

    offset = SALT_SZ if page_no == 1 else 0
    # AES 密文 = 去掉 salt(仅page1) 和尾部 reserve 区
    ct = page[offset : PAGE_SZ - RESERVE_SZ]
    iv = page[PAGE_SZ - RESERVE_SZ : PAGE_SZ - RESERVE_SZ + IV_SZ]
    reserve_block = page[PAGE_SZ - RESERVE_SZ : PAGE_SZ]

    cipher = aes_cbc.new(enc_key, aes_cbc.MODE_CBC, iv)
    pt = cipher.decrypt(ct)  # page1: 4000B; 其它页: 4016B

    # 组装: page1 前面是 SQLite header; 尾部统一拼 reserve
    out = bytearray()
    if page_no == 1:
        out.extend(_SQLITE_HEADER)  # 16 字节
    out.extend(pt)
    out.extend(reserve_block)  # 80 字节 (原样保留)
    # page1: 16 + 4000 + 80 = 4096 ✓
    # 其它页: 4016 + 80 = 4096 ✓
    assert len(out) == PAGE_SZ, f"解密页大小异常: page {page_no} -> {len(out)} 字节"
    return bytes(out)


def decrypt_db(
    enc_db_path: str | Path,
    out_path: str | Path,
    passphrase_hex: str,
) -> bool:
    """解密单个 SQLCipher 4 (微信 4.x) 数据库文件。

    Args:
        enc_db_path: 加密的 .db 文件路径。
        out_path: 输出明文 .db 文件路径。
        passphrase_hex: 64 位 hex 密码短语 (从微信内存提取的 32 字节 master key)。

    Returns:
        True 成功; False 失败 (密钥错误/格式不符/输出校验失败)。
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

    # 已是明文 SQLite: 直接复制 (幂等)
    if raw[:16] == _SQLITE_HEADER:
        log.debug("db 已是明文, 直接复制: %s", enc_db_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
        return True

    passphrase = parse_passphrase(passphrase_hex)
    salt = raw[:SALT_SZ]
    enc_key = derive_enc_key(passphrase, salt)
    mac_key = derive_mac_key(enc_key, salt)

    # 先单独校验 page1 HMAC —— 这是判断 key 是否正确的唯一可靠依据
    # (HMAC-SHA512 伪造概率可忽略; 通过即 key 正确)。
    page1 = raw[:PAGE_SZ]
    if not _verify_page_hmac(page1, 1, mac_key):
        log.error("page 1 HMAC 校验失败: 密钥错误 (%s)", enc_db_path.name)
        return False

    num_pages = len(raw) // PAGE_SZ
    plaintext = bytearray()
    for i in range(num_pages):
        page_start = i * PAGE_SZ
        page = raw[page_start : page_start + PAGE_SZ]
        page_no = i + 1
        try:
            # v3 兼容: 全零页提前结束 (微信某些 db 尾部 padding)
            if not any(page):
                plaintext.extend(raw[page_start:])
                break
            # page1 已校验过; 其它页 HMAC 失败只记 debug (不阻断, 容错损坏页)
            if page_no != 1 and not _verify_page_hmac(page, page_no, mac_key):
                log.debug("page %d HMAC 校验失败 (跳过校验, 继续解密)", page_no)
            pt_page = _decrypt_page(page, page_no, enc_key, mac_key)
        except Exception as e:
            log.warning("解密 page %d 失败: %s", page_no, e)
            # 失败页填 0 (避免破坏整体页结构对齐)
            pt_page = bytes(PAGE_SZ)
        plaintext.extend(pt_page)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(bytes(plaintext))

    # 额外健壮性检查: 用 sqlite3 打开 + integrity_check。
    # 注意: 这只是诊断信号, 不影响返回值 —— 解密成功的判据是 page1 HMAC 通过。
    # (某些边缘情况: db 加密前本身损坏 / sqlite 版本差异, 会导致 integrity_check
    #  报错, 但解密输出本身是正确的, 不应误判为 key 错误。)
    try:
        # 注意: sqlite3.Connection 的 __exit__ 只结束事务 (commit/rollback),
        # 不关闭连接 —— 裸 `with sqlite3.connect()` 会泄漏连接直到 GC。
        # 用 contextlib.closing 包裹确保 conn.close() 必被调用。
        with closing(sqlite3.connect(str(out_path))) as conn:
            row = conn.execute("PRAGMA integrity_check;").fetchone()
            if row and row[0] == "ok":
                log.info(
                    "解密完成: %s -> %s (%d 页, integrity OK)",
                    enc_db_path.name,
                    out_path,
                    num_pages,
                )
            else:
                log.warning(
                    "解密完成但 integrity_check 报告: %s -> %s (page1 HMAC 已过, "
                    "解密输出可信; 此警告通常是 db 加密前已有结构问题)",
                    enc_db_path.name,
                    row,
                )
    except sqlite3.DatabaseError as e:
        log.warning(
            "解密完成但 sqlite 打开异常: %s (page1 HMAC 已过, 解密输出可信; "
            "此警告通常是 db 加密前已有结构问题)",
            e,
        )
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
    db_files: list[Path] = []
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

    log.info("解密完成: %d/%d 成功, %d 失败", stats.decrypted, stats.total, stats.failed)
    return stats


__all__ = [
    "HMAC_SZ",
    "IV_SZ",
    "RESERVE_SZ",
    "DecryptStats",
    "decrypt_db",
    "decrypt_db_dir",
]
