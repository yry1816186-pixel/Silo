"""``silo.datasources.wechat.backend.WeChatDataSource`` 测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.datasources.base import HealthStatus
from silo.datasources.wechat.backend import WeChatDataSource
from tests.fixtures.mock_wechat_db import build_mock_decrypted_db


@pytest.mark.unit
def test_meta() -> None:
    """meta 返回正确信息。"""
    meta = WeChatDataSource.meta()
    assert meta.id == "wechat"
    assert "微信" in meta.name
    assert any(f.name == "db_dir" for f in meta.config_fields)
    assert any(f.name == "passphrase_hex" for f in meta.config_fields)


@pytest.mark.unit
def test_health_check_no_config() -> None:
    """无配置时健康检查 ERROR。"""
    ds = WeChatDataSource({})
    report = ds.health_check()
    assert report.status == HealthStatus.ERROR


@pytest.mark.unit
def test_health_check_db_not_exist() -> None:
    """db_dir 不存在时 ERROR。"""
    ds = WeChatDataSource({"db_dir": "/nonexistent/path"})
    report = ds.health_check()
    assert report.status == HealthStatus.ERROR


@pytest.mark.unit
def test_health_check_db_exists_no_passphrase(tmp_path: Path) -> None:
    """db_dir 存在但无 passphrase 时 WARNING。"""
    ds = WeChatDataSource({"db_dir": str(tmp_path)})
    report = ds.health_check()
    assert report.status == HealthStatus.WARNING


@pytest.mark.unit
def test_health_check_passphrase_no_backend(tmp_path: Path) -> None:
    """有 passphrase 但后端未安装时 WARNING。"""
    ds = WeChatDataSource(
        {
            "db_dir": str(tmp_path),
            "passphrase_hex": "a" * 64,
        }
    )
    report = ds.health_check()
    # 后端未安装 -> WARNING
    assert report.status == HealthStatus.WARNING


@pytest.mark.integration
def test_fetch_incremental_empty_dir(tmp_path: Path) -> None:
    """空解密目录返回空结果。"""
    ds = WeChatDataSource(
        {
            "db_dir": str(tmp_path / "fake_db"),
            "passphrase_hex": "",  # 空跳过解密
            "decrypted_dir": str(tmp_path / "empty"),
        }
    )
    windows, cursor = ds.fetch_incremental(cursor=None, lookback_seconds=3600)
    assert windows == []
    assert cursor > 0


@pytest.mark.integration
def test_list_contacts_from_mock(tmp_path: Path) -> None:
    """从 mock DB 枚举联系人。"""
    build_mock_decrypted_db(tmp_path)
    ds = WeChatDataSource(
        {
            "db_dir": "/fake",
            "passphrase_hex": "",
            "decrypted_dir": str(tmp_path),
        }
    )
    contacts = list(ds.list_contacts())
    wxids = {c.id for c in contacts}
    assert "wxid_zhangsan" in wxids
    assert "12345@chatroom" in wxids
