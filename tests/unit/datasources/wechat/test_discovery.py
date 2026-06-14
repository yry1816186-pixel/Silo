"""``silo.datasources.wechat.discovery`` 单元测试 (R3 新增)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.datasources.wechat.discovery import (
    WeChatInstallation,
    WeChatVersion,
    _scan_accounts,
    discover,
    suggest_db_dir,
)


@pytest.mark.unit
def test_wechat_version_enum() -> None:
    """WeChatVersion 枚举完整。"""
    assert WeChatVersion.V4 == "4.x"
    assert WeChatVersion.V3 == "3.x"
    assert WeChatVersion.UNKNOWN == "unknown"


@pytest.mark.unit
def test_installation_primary_account(tmp_path: Path) -> None:
    """primary_account 返回 last_modified 最大的账号。"""
    inst = WeChatInstallation(found=True, version=WeChatVersion.V4)
    from silo.datasources.wechat.discovery import WeChatAccount

    # 构造两个账号, 一个旧一个新
    old = WeChatAccount(wxid="old", db_storage_dir=tmp_path / "old", last_modified=1000.0)
    new = WeChatAccount(wxid="new", db_storage_dir=tmp_path / "new", last_modified=2000.0)
    inst.accounts = [old, new]
    assert inst.primary_account is new


@pytest.mark.unit
def test_installation_primary_account_empty() -> None:
    """无账号时 primary_account 为 None。"""
    inst = WeChatInstallation()
    assert inst.primary_account is None


@pytest.mark.unit
def test_installation_summary(tmp_path: Path) -> None:
    """summary 人类可读。"""
    inst = WeChatInstallation(found=False)
    assert "未发现" in inst.summary

    inst2 = WeChatInstallation(found=True, version=WeChatVersion.V4, is_running=True)
    inst2.accounts = []
    s = inst2.summary
    assert "4.x" in s
    assert "运行中" in s


@pytest.mark.unit
def test_scan_accounts_finds_wxid_dirs(tmp_path: Path) -> None:
    """_scan_accounts 能发现 db_storage 下的账号。"""
    # 构造 v4 风格目录: xwechat_files/<wxid>/db_storage/*.db
    data_root = tmp_path / "xwechat_files"
    for wxid in ["wxid_abc", "wxid_def"]:
        db_dir = data_root / wxid / "db_storage"
        db_dir.mkdir(parents=True)
        (db_dir / "message_0.db").write_bytes(b"fake")
        (db_dir / "contact.db").write_bytes(b"fake")
    # 非账号目录应被跳过
    (data_root / "All Users").mkdir()

    accounts = _scan_accounts(data_root, WeChatVersion.V4)
    assert len(accounts) == 2
    wxids = {a.wxid for a in accounts}
    assert wxids == {"wxid_abc", "wxid_def"}
    for a in accounts:
        assert a.db_count == 2


@pytest.mark.unit
def test_scan_accounts_empty_dir(tmp_path: Path) -> None:
    """空目录返回空列表。"""
    accounts = _scan_accounts(tmp_path / "nonexistent", WeChatVersion.V4)
    assert accounts == []


@pytest.mark.unit
def test_scan_accounts_skips_non_db_dirs(tmp_path: Path) -> None:
    """没有 db 文件的目录被跳过。"""
    data_root = tmp_path / "xwechat_files"
    (data_root / "wxid_empty" / "db_storage").mkdir(parents=True)  # 无 db
    (data_root / "wxid_real" / "db_storage").mkdir(parents=True)
    (data_root / "wxid_real" / "db_storage" / "message_0.db").write_bytes(b"x")

    accounts = _scan_accounts(data_root, WeChatVersion.V4)
    assert len(accounts) == 1
    assert accounts[0].wxid == "wxid_real"


@pytest.mark.unit
def test_discover_returns_installation() -> None:
    """discover 返回 WeChatInstallation (不抛异常)。"""
    inst = discover()
    assert isinstance(inst, WeChatInstallation)
    # 在测试环境 (CI) 通常 found=False, 但不抛
    assert inst.found in {True, False}


@pytest.mark.unit
def test_suggest_db_dir_returns_none_when_not_found(monkeypatch: pytest.MonkeyPatch) -> None:
    """无微信时 suggest_db_dir 返回 None (不抛)。"""
    # monkeypatch discover 返回空
    from silo.datasources.wechat import discovery

    empty = WeChatInstallation(found=False)
    monkeypatch.setattr(discovery, "discover", lambda: empty)
    assert suggest_db_dir() is None
