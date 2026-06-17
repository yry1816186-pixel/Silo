"""``message_parser`` 的 mtime 缓存 + ``build_hash_to_wxid`` 测试。

覆盖 D1 性能优化:
- ``load_names_from_contact_db`` 第二次调用 (文件未变) 命中缓存
- contact.db 重写 (mtime/size 变) → 缓存失效, 重算
- 调用方 mutate 返回值不污染缓存 (defensive copy)
- ``load_name2id_cached`` 同理
- ``build_hash_to_wxid`` 正确性 + 群聊 ``is_group`` 推导
- ``clear_parser_cache`` 清空
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest

from silo.datasources.wechat import message_parser as mp
from tests.fixtures.mock_wechat_db import build_mock_decrypted_db, md5_hex


@pytest.fixture(autouse=True)
def _isolate_cache() -> None:
    """每个测试前后都清缓存, 避免互相干扰。"""
    mp.clear_parser_cache()
    yield
    mp.clear_parser_cache()


# ---- load_names_from_contact_db 缓存 ----


@pytest.mark.integration
def test_load_names_cache_hit_avoids_sqlite(tmp_path: Path, monkeypatch) -> None:
    """文件未变化时第二次调用走缓存, 不再触碰 SQLite。"""
    build_mock_decrypted_db(tmp_path)

    # 第一次: 实际读 db
    names1 = mp.load_names_from_contact_db(tmp_path)
    assert "wxid_zhangsan" in names1

    # 砍掉 sqlite3.connect —— 若缓存没命中, 第二次调用必抛
    original_connect = sqlite3.connect
    monkeypatch.setattr(
        mp.sqlite3, "connect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cache miss"))
    )

    names2 = mp.load_names_from_contact_db(tmp_path)
    monkeypatch.setattr(mp.sqlite3, "connect", original_connect)

    assert names2 == names1
    assert "wxid_zhangsan" in names2


@pytest.mark.integration
def test_load_names_cache_invalidates_on_mtime_change(tmp_path: Path) -> None:
    """contact.db 被重写 (mtime/size 变) → 缓存失效, 重算新数据。"""
    build_mock_decrypted_db(tmp_path, contacts={"wxid_a": {"nick_name": "A", "remark": ""}})
    first = mp.load_names_from_contact_db(tmp_path)
    assert first.get("wxid_a") == "A"

    # 重写 contact.db (新联系人 + 不同 mtime)
    contact_db = tmp_path / "contact" / "contact.db"
    # 确保跨过文件系统 mtime 精度 (Windows FAT 精度 ~2s, NTFS ~100ns 但保险起见)
    time.sleep(0.05)
    conn = sqlite3.connect(contact_db)
    conn.execute(
        "INSERT INTO contact (username, nick_name, remark, local_type) VALUES (?, ?, ?, 1)",
        (
            "wxid_b",
            "B",
            "",
        ),
    )
    conn.commit()
    conn.close()

    second = mp.load_names_from_contact_db(tmp_path)
    assert "wxid_b" in second
    assert second["wxid_b"] == "B"


@pytest.mark.integration
def test_load_names_returns_defensive_copy(tmp_path: Path) -> None:
    """调用方 mutate 返回值不能污染下一次缓存读。"""
    build_mock_decrypted_db(tmp_path)

    first = mp.load_names_from_contact_db(tmp_path)
    first["__poison__"] = "dirty"  # 假设调用方不小心改了

    second = mp.load_names_from_contact_db(tmp_path)
    assert "__poison__" not in second, "缓存被调用方的 mutation 污染了"


@pytest.mark.unit
def test_load_names_cache_miss_when_file_gone(tmp_path: Path) -> None:
    """contact.db 不存在时返回空 dict (不抛, 不缓存)。"""
    names = mp.load_names_from_contact_db(tmp_path / "nope")
    assert names == {}


# ---- load_name2id_cached ----


@pytest.mark.integration
def test_load_name2id_cached_roundtrip(tmp_path: Path) -> None:
    """load_name2id_cached 与原 load_name2id 结果一致。"""
    build_mock_decrypted_db(tmp_path)
    msg_db = tmp_path / "message" / "message_0.db"

    # 基线: 直接用 connection 读
    conn = sqlite3.connect(msg_db)
    expected = mp.load_name2id(conn)
    conn.close()

    cached = mp.load_name2id_cached(msg_db)
    assert cached == expected
    assert all(isinstance(k, int) for k in cached)  # rowid 是 int
    assert len(cached) >= 1


@pytest.mark.integration
def test_load_name2id_cached_hit_does_not_reopen(tmp_path: Path, monkeypatch) -> None:
    """第二次调用命中缓存, 不再开 connection。"""
    build_mock_decrypted_db(tmp_path)
    msg_db = tmp_path / "message" / "message_0.db"

    mp.load_name2id_cached(msg_db)  # warm up

    # 若缓存没命中, 第二次必抛
    monkeypatch.setattr(
        mp.sqlite3, "connect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cache miss"))
    )
    again = mp.load_name2id_cached(msg_db)
    assert len(again) >= 1  # 来自缓存


# ---- build_hash_to_wxid ----


@pytest.mark.unit
def test_build_hash_to_wxid_correctness() -> None:
    """md5(wxid) -> (wxid, display, is_group) 映射正确。"""
    names = {
        "wxid_zhangsan": "老张",
        "12345@chatroom": "工作群",
    }
    idx = mp.build_hash_to_wxid(names)

    assert idx[md5_hex("wxid_zhangsan")] == ("wxid_zhangsan", "老张", False)
    assert idx[md5_hex("12345@chatroom")] == ("12345@chatroom", "工作群", True)


@pytest.mark.unit
def test_build_hash_to_wxid_empty() -> None:
    """空 names 产出空索引。"""
    assert mp.build_hash_to_wxid({}) == {}


# ---- clear_parser_cache ----


@pytest.mark.unit
def test_clear_parser_cache_empties_both() -> None:
    """clear 后内部缓存字典为空。"""
    # 灌点东西 (用伪造 key)
    with mp._CACHE_LOCK:
        mp._NAMES_CACHE[("fake", 1, 1)] = {"a": "b"}
        mp._NAME2ID_CACHE[("fake", 1, 1)] = {1: "b"}
    assert len(mp._NAMES_CACHE) == 1
    assert len(mp._NAME2ID_CACHE) == 1

    mp.clear_parser_cache()
    assert mp._NAMES_CACHE == {}
    assert mp._NAME2ID_CACHE == {}
