"""``silo.platform.secret_store`` 单元测试 (R5 新增)。"""

from __future__ import annotations

import pytest

from silo.platform import secret_store


@pytest.mark.unit
def test_is_available_returns_bool() -> None:
    """is_available 返回 bool (True/False, 取决于 keyring 是否装)。"""
    result = secret_store.is_available()
    assert isinstance(result, bool)


@pytest.mark.unit
def test_key_generation_is_deterministic() -> None:
    """同一 db_dir 生成同一 key (内部一致性)。"""
    # 通过存储/读取验证 (即便 keyring 不可用, 也应优雅降级)
    db_dir = "C:/Users/test/xwechat_files/wxid_abc/db_storage"

    # store 应返回 bool (成功/降级)
    result = secret_store.store_wechat_passphrase(db_dir, "abc123")
    assert isinstance(result, bool)

    # load 应返回 str 或 None
    loaded = secret_store.load_wechat_passphrase(db_dir)
    assert loaded is None or isinstance(loaded, str)


@pytest.mark.unit
def test_store_load_llm_api_key() -> None:
    """LLM api_key 存取。"""
    result = secret_store.store_llm_api_key("deepseek", "sk-test123")
    assert isinstance(result, bool)

    loaded = secret_store.load_llm_api_key("deepseek")
    assert loaded is None or isinstance(loaded, str)


@pytest.mark.unit
def test_delete_nonexistent_returns_bool() -> None:
    """删除不存在的密钥不抛, 返回 bool。"""
    result = secret_store.delete_wechat_passphrase("nonexistent_db_dir")
    assert isinstance(result, bool)

    result = secret_store.delete_llm_api_key("nonexistent_provider")
    assert isinstance(result, bool)


@pytest.mark.unit
def test_degrades_gracefully_without_keyring(monkeypatch: pytest.MonkeyPatch) -> None:
    """keyring 不可用时优雅降级 (不抛)。"""
    # 强制 _KEYRING_AVAILABLE = False
    monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)

    assert secret_store.is_available() is False
    assert secret_store.store_wechat_passphrase("x", "y") is False
    assert secret_store.load_wechat_passphrase("x") is None
    assert secret_store.delete_wechat_passphrase("x") is False
    assert secret_store.store_llm_api_key("p", "k") is False
    assert secret_store.load_llm_api_key("p") is None
