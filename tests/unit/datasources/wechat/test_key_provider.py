"""``silo.datasources.wechat.key_provider`` 测试。"""

from __future__ import annotations

import hashlib
import hmac as hmac_mod
import struct
from pathlib import Path

import pytest

from silo.datasources.wechat import key_provider as kp


@pytest.mark.unit
def test_constants_correct() -> None:
    """SQLCipher 4 常量值正确。"""
    assert kp.PAGE_SZ == 4096
    assert kp.KEY_SZ == 32
    assert kp.SALT_SZ == 16
    assert kp.RESERVE_SZ == 80
    assert kp.PBKDF2_ITERS == 256000


@pytest.mark.unit
def test_parse_passphrase_64hex() -> None:
    """64hex passphrase 正确解析为 32 字节。"""
    hex_str = "a" * 64
    result = kp.parse_passphrase(hex_str)
    assert len(result) == 32
    assert result == bytes.fromhex(hex_str)


@pytest.mark.unit
def test_parse_passphrase_with_0x_prefix() -> None:
    """0x 前缀被正确处理。"""
    hex_str = "0x" + "b" * 64
    result = kp.parse_passphrase(hex_str)
    assert len(result) == 32


@pytest.mark.unit
def test_parse_passphrase_with_x_quotes() -> None:
    """x'...' 格式被正确处理。"""
    hex_str = "x'" + "c" * 64 + "'"
    result = kp.parse_passphrase(hex_str)
    assert len(result) == 32


@pytest.mark.unit
def test_parse_passphrase_invalid_length() -> None:
    """长度不对抛 ValueError。"""
    with pytest.raises(ValueError, match="64 位 hex"):
        kp.parse_passphrase("a" * 32)


@pytest.mark.unit
def test_parse_passphrase_invalid_chars() -> None:
    """非 hex 字符抛 ValueError。"""
    with pytest.raises(ValueError, match="非 hex"):
        kp.parse_passphrase("z" * 64)


@pytest.mark.unit
def test_derive_enc_key_deterministic() -> None:
    """相同输入派生相同 enc_key。"""
    passphrase = bytes(32)
    salt = bytes(16)
    k1 = kp.derive_enc_key(passphrase, salt)
    k2 = kp.derive_enc_key(passphrase, salt)
    assert k1 == k2
    assert len(k1) == 32


@pytest.mark.unit
def test_derive_mac_key_correctness() -> None:
    """mac_key 派生: salt XOR 0x3A, 2 iterations。"""
    enc_key = bytes(32)
    salt = bytes(range(16))
    mac_key = kp.derive_mac_key(enc_key, salt)
    expected_salt = bytes(b ^ 0x3A for b in salt)
    expected = hashlib.pbkdf2_hmac("sha512", enc_key, expected_salt, 2, dklen=32)
    assert mac_key == expected


@pytest.mark.unit
def test_verify_passphrase_correct(tmp_path: Path) -> None:
    """正确 passphrase 能通过 HMAC 校验。"""
    passphrase = bytes(range(32))
    salt = bytes(range(16))

    # 构造一个有效的 page1
    enc_key = kp.derive_enc_key(passphrase, salt)
    mac_key = kp.derive_mac_key(enc_key, salt)

    page1 = bytearray(kp.PAGE_SZ)
    page1[: kp.SALT_SZ] = salt
    # 填充一些数据
    for i in range(kp.SALT_SZ, kp.PAGE_SZ - kp.RESERVE_SZ + kp.IV_SZ):
        page1[i] = i % 256
    # 计算 HMAC
    hmac_data = bytes(page1[kp.SALT_SZ : kp.PAGE_SZ - kp.RESERVE_SZ + kp.IV_SZ])
    hm = hmac_mod.new(mac_key, hmac_data, hashlib.sha512)
    hm.update(struct.pack("<I", 1))
    page1[kp.PAGE_SZ - kp.HMAC_SZ : kp.PAGE_SZ] = hm.digest()

    ok, derived_key = kp.verify_passphrase(passphrase, bytes(page1))
    assert ok is True
    assert derived_key == enc_key


@pytest.mark.unit
def test_verify_passphrase_wrong() -> None:
    """错误 passphrase 校验失败。"""
    # 构造一个随机 page1 (HMAC 大概率不匹配)
    page1 = bytearray(range(256)) * 16  # 4096 bytes
    ok, _ = kp.verify_passphrase(bytes(32), bytes(page1))
    assert ok is False


@pytest.mark.unit
def test_verify_passphrase_short_page() -> None:
    """page1 不足一页时校验失败。"""
    ok, key = kp.verify_passphrase(bytes(32), b"short")
    assert ok is False
    assert key == b""


@pytest.mark.unit
def test_collect_db_salts(tmp_path: Path) -> None:
    """salt 收集跳过 wal/shm 和小文件。"""
    # 正常 db
    (tmp_path / "message_0.db").write_bytes(b"\x00" * kp.PAGE_SZ)
    (tmp_path / "contact.db").write_bytes(b"\x01" * kp.PAGE_SZ)
    # 副本 (跳过)
    (tmp_path / "message_0.db-wal").write_bytes(b"\x02" * kp.PAGE_SZ)
    (tmp_path / "message_0.db-shm").write_bytes(b"\x03" * kp.PAGE_SZ)
    # 小文件 (跳过)
    (tmp_path / "tiny.db").write_bytes(b"\x04" * 100)

    salts = kp.collect_db_salts(tmp_path)
    assert len(salts) == 2  # message_0.db + contact.db
    for info in salts:
        assert len(info.salt_hex) == 32  # 16 bytes hex
        assert len(info.page1) == kp.PAGE_SZ
