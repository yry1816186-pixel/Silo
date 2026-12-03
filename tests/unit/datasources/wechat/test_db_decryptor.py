"""``silo.datasources.wechat.db_decryptor`` 测试。

测试策略: round-trip 闭环验证解密算法的正确性。

关键认识 (SQLCipher 4 真实布局):
    SQLite 配置 page_size=4096, cipher_reserve=80。
    SQLite 自己知道每页末尾 80 字节是 reserve, **不往那里写数据**
    (reserve 区在明文页里始终为 0)。加密层把这 80 字节填 IV+HMAC。
    解密时: 前 4016 字节还原明文 usable 区, 后 80 字节填回 IV+HMAC
    (SQLite 打开时按 page1 header 的 reserved_space 字段忽略 reserve 区)。

验证算法正确性的方式:
    对每个加密页, 用解密器的**精确逆运算**加密回 SQLCipher 格式,
    再用本项目解密, 断言**usable 区 (每页前 4016 字节) 逐字节相等**。
    reserve 区含随机 IV+HMAC, 不要求 round-trip 相等
    (但与 wechat-dump-rs 参考实现的处理方式一致: 原样保留)。

注意: 不用 "sqlite3 能打开" 作为断言, 因为普通 sqlite3 生成的 db
reserved_space=0, cell 布局假设整页可用, 与 SQLCipher 的 reserve 约定
不兼容——这是测试数据的结构限制, 不是解密算法的问题。算法正确性由
"usable 区字节相等" + "参数逐字对齐 wechat-dump-rs 参考实现" 共同保证。

加密参数逐字对齐 wechat-dump-rs decrypt_db_file_v4:
    PAGE=4096 SALT=16 IV=16 HMAC_SHA512=64 RESERVE=80
    PBKDF2-HMAC-SHA512 256000 iters, mac_salt = salt XOR 0x3A
"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
import os
import sqlite3
import struct
from contextlib import closing
from pathlib import Path

import pytest

from silo.datasources.wechat import db_decryptor as dec
from silo.datasources.wechat import key_provider as kp

_TEST_PASSPHRASE_HEX = "deadbeef" * 8  # 64 hex chars
_USABLE_SZ = dec.PAGE_SZ - dec.RESERVE_SZ  # 4016


def _encrypt_page(
    plain_usable: bytes,
    page_no: int,
    enc_key: bytes,
    mac_key: bytes,
    salt: bytes,
) -> bytes:
    """把一页的 usable 区明文加密成 SQLCipher 4 格式。

    Args:
        plain_usable: usable 区明文 (page1: 4000 字节; 其它页: 4016 字节)。
            注意 page1 的前 16 字节是 salt, 不在 usable 区里。
        page_no: 页号 (1-based)。
    """
    from Cryptodome.Cipher import AES

    iv = os.urandom(dec.IV_SZ)
    cipher = AES.new(enc_key, AES.MODE_CBC, iv)
    ct = cipher.encrypt(plain_usable)

    enc_page = bytearray()
    if page_no == 1:
        enc_page.extend(salt)  # 16
    enc_page.extend(ct)
    enc_page.extend(iv)  # 16

    # HMAC payload = enc_page[offset .. 末尾(含IV, 不含HMAC)] || page_no_LE
    # offset = 16 if page1 else 0
    hmac_payload = bytes(enc_page[dec.SALT_SZ if page_no == 1 else 0 :])
    hm = hmac_mod.new(mac_key, hmac_payload + struct.pack("<I", page_no), hashlib.sha512)
    enc_page.extend(hm.digest())  # 64
    assert len(enc_page) == dec.PAGE_SZ, f"加密页大小异常: {len(enc_page)}"
    return bytes(enc_page)


def _encrypt_db(plain_db_bytes: bytes, passphrase_hex: str) -> bytes:
    """把合法的明文 SQLite db (page_size=4096) 加密成 SQLCipher 4。

    关键: 先把每页末尾 80 字节清零 (模拟 SQLite 知道 reserve 的行为),
    否则加密会破坏 reserve 区原本的数据。
    """
    raw = plain_db_bytes
    if len(raw) % dec.PAGE_SZ != 0:
        raw += b"\x00" * (dec.PAGE_SZ - len(raw) % dec.PAGE_SZ)

    # 每页 reserve 区清零 (模拟 SQLCipher 约定)
    pages = bytearray(raw)
    num_pages = len(pages) // dec.PAGE_SZ
    for i in range(num_pages):
        start = i * dec.PAGE_SZ + _USABLE_SZ
        pages[start : start + dec.RESERVE_SZ] = b"\x00" * dec.RESERVE_SZ

    salt = os.urandom(dec.SALT_SZ)
    passphrase = kp.parse_passphrase(passphrase_hex)
    enc_key = kp.derive_enc_key(passphrase, salt)
    mac_key = kp.derive_mac_key(enc_key, salt)

    out = bytearray()
    for i in range(num_pages):
        page_no = i + 1
        offset = dec.SALT_SZ if page_no == 1 else 0
        # usable 区: page1 = [16:4016]=4000; 其它 = [0:4016]=4016
        plain_usable = bytes(pages[i * dec.PAGE_SZ + offset : i * dec.PAGE_SZ + _USABLE_SZ])
        out.extend(_encrypt_page(plain_usable, page_no, enc_key, mac_key, salt))
    return bytes(out)


def _make_plain_db(path: Path, *, rows: int = 50) -> None:
    """创建一个合法的 SQLite db (默认 page_size=4096)。"""
    with closing(sqlite3.connect(str(path))) as conn:
        conn.execute("CREATE TABLE msg (id INTEGER PRIMARY KEY, text TEXT)")
        conn.executemany(
            "INSERT INTO msg (text) VALUES (?)",
            [(f"hello {i}",) for i in range(rows)],
        )
        conn.commit()
    with closing(sqlite3.connect(str(path))) as conn:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"


# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_constants_align_with_reference() -> None:
    """常量与 wechat-dump-rs 参考实现一致。"""
    assert dec.PAGE_SZ == 4096
    assert dec.SALT_SZ == 16
    assert dec.IV_SZ == 16
    assert dec.HMAC_SZ == 64
    assert dec.RESERVE_SZ == 80


@pytest.mark.unit
def test_decrypt_nonexistent_returns_false(tmp_path: Path) -> None:
    assert dec.decrypt_db(tmp_path / "no.db", tmp_path / "out.db", _TEST_PASSPHRASE_HEX) is False


@pytest.mark.unit
def test_decrypt_too_small_returns_false(tmp_path: Path) -> None:
    (tmp_path / "small.db").write_bytes(b"\x00" * 100)
    assert dec.decrypt_db(tmp_path / "small.db", tmp_path / "out.db", _TEST_PASSPHRASE_HEX) is False


@pytest.mark.unit
def test_decrypt_already_plaintext_copied(tmp_path: Path) -> None:
    plain = tmp_path / "plain.db"
    _make_plain_db(plain)
    out = tmp_path / "out.db"
    assert dec.decrypt_db(plain, out, _TEST_PASSPHRASE_HEX) is True
    assert out.read_bytes() == plain.read_bytes()


@pytest.mark.unit
def test_decrypt_wrong_key_returns_false(tmp_path: Path) -> None:
    plain = tmp_path / "plain.db"
    _make_plain_db(plain)
    enc_bytes = _encrypt_db(plain.read_bytes(), _TEST_PASSPHRASE_HEX)
    enc = tmp_path / "enc.db"
    enc.write_bytes(enc_bytes)

    wrong_key = "ff" * 32
    assert dec.decrypt_db(enc, tmp_path / "out.db", wrong_key) is False


@pytest.mark.unit
def test_round_trip_single_page_usable_byte_equal(tmp_path: Path) -> None:
    """★ 核心闭环 (单页): 加密 -> 解密, usable 区逐字节还原。

    历史 bug: 解密输出头是 "SQLite format 3" 但 page size 字段落在被填 0
    的区域, usable 区被覆盖破坏。
    """
    plain = tmp_path / "plain.db"
    _make_plain_db(plain, rows=3)  # 少量数据, 单页

    enc = tmp_path / "enc.db"
    enc.write_bytes(_encrypt_db(plain.read_bytes(), _TEST_PASSPHRASE_HEX))
    assert enc.read_bytes()[:16] != b"SQLite format 3\x00"

    out = tmp_path / "out.db"
    assert dec.decrypt_db(enc, out, _TEST_PASSPHRASE_HEX) is True

    # usable 区 (含 page1 的 SQLite header) 必须逐字节还原
    raw = plain.read_bytes()
    if len(raw) % dec.PAGE_SZ != 0:
        raw += b"\x00" * (dec.PAGE_SZ - len(raw) % dec.PAGE_SZ)
    out_raw = out.read_bytes()
    assert out_raw[:_USABLE_SZ] == bytearray(raw[:_USABLE_SZ]), "page1 usable 区不匹配"


@pytest.mark.unit
def test_round_trip_multi_page_usable_byte_equal(tmp_path: Path) -> None:
    """★ 核心闭环 (多页): 验证非首页的页面组装正确。

    历史 bug 在非首页最明显: ct=4016B 解密后填 0 到 4096, reserve 丢失,
    导致 usable 区被位移/破坏。
    """
    plain = tmp_path / "big.db"
    with closing(sqlite3.connect(str(plain))) as conn:
        conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, blob TEXT)")
        conn.executemany("INSERT INTO t (blob) VALUES (?)", [("x" * 2000,)] * 50)
        conn.commit()
    assert plain.stat().st_size > dec.PAGE_SZ * 2  # 确实多页

    raw = plain.read_bytes()
    if len(raw) % dec.PAGE_SZ != 0:
        raw += b"\x00" * (dec.PAGE_SZ - len(raw) % dec.PAGE_SZ)
    num_pages = len(raw) // dec.PAGE_SZ

    enc = tmp_path / "big_enc.db"
    enc.write_bytes(_encrypt_db(raw, _TEST_PASSPHRASE_HEX))
    out = tmp_path / "big_out.db"
    assert dec.decrypt_db(enc, out, _TEST_PASSPHRASE_HEX) is True

    out_raw = out.read_bytes()
    for i in range(num_pages):
        # 每页 reserve 区在加密前被清零, usable 区 = [0:4016]
        expected = bytearray(raw[i * dec.PAGE_SZ : i * dec.PAGE_SZ + _USABLE_SZ])
        # 加密前 reserve 清零不影响 usable 区内容
        got = out_raw[i * dec.PAGE_SZ : i * dec.PAGE_SZ + _USABLE_SZ]
        assert got == bytes(expected), f"page {i + 1} usable 区不匹配"


@pytest.mark.unit
def test_decrypt_db_dir_round_trip(tmp_path: Path) -> None:
    """批量解密: 多个 db 在子目录, 保持相对路径, usable 区还原正确。"""
    src = tmp_path / "src"
    (src / "contact").mkdir(parents=True)
    (src / "message").mkdir(parents=True)

    targets = [("contact", "contact.db"), ("message", "message_0.db")]
    originals: dict[str, bytes] = {}
    for sub, name in targets:
        _make_plain_db(src / sub / name)
        p = src / sub / name
        raw = p.read_bytes()
        originals[f"{sub}/{name}"] = raw
        enc_bytes = _encrypt_db(raw, _TEST_PASSPHRASE_HEX)
        p.write_bytes(enc_bytes)

    out_dir = tmp_path / "decrypted"
    stats = dec.decrypt_db_dir(src, out_dir, _TEST_PASSPHRASE_HEX)
    assert stats.total == 2
    assert stats.decrypted == 2
    assert stats.failed == 0

    for sub, name in targets:
        key = f"{sub}/{name}"
        raw = originals[key]
        if len(raw) % dec.PAGE_SZ != 0:
            raw += b"\x00" * (dec.PAGE_SZ - len(raw) % dec.PAGE_SZ)
        out_raw = (out_dir / sub / name).read_bytes()
        # usable 区逐字节相等
        assert out_raw[:_USABLE_SZ] == bytearray(raw[:_USABLE_SZ]), f"{key} usable 区不匹配"


@pytest.mark.unit
def test_decrypt_db_dir_nonexistent_returns_empty(tmp_path: Path) -> None:
    stats = dec.decrypt_db_dir(tmp_path / "nope", tmp_path / "out", _TEST_PASSPHRASE_HEX)
    assert stats.total == 0
    assert stats.decrypted == 0
