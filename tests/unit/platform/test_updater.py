"""``silo.platform.updater`` 单元测试 (R5 新增)。"""

from __future__ import annotations

import pytest

from silo.platform.updater import (
    UpdateCheckResult,
    UpdateInfo,
    _compare_versions,
    _parse_manifest,
)


@pytest.mark.unit
def test_compare_versions() -> None:
    """semver 比较。"""
    assert _compare_versions("1.0.0", "1.0.0") == 0
    assert _compare_versions("1.1.0", "1.0.0") == 1
    assert _compare_versions("1.0.0", "1.1.0") == -1
    assert _compare_versions("2.0.0", "1.9.9") == 1
    # 带 v 前缀
    assert _compare_versions("v1.2.3", "1.2.2") == 1
    # 预发布 (简化处理, 只比 major.minor.patch)
    assert _compare_versions("1.0.0a0", "1.0.0") == 0


@pytest.mark.unit
def test_parse_manifest() -> None:
    """latest.yml 解析。"""
    yaml_content = """
version: 1.2.3
releaseDate: 2026-06-15T00:00:00Z
path: Silo-Setup-1.2.3.exe
sha256: abc123
size: 12345678
notes: |
  Bug fixes and improvements
"""
    info = _parse_manifest(yaml_content)
    assert info is not None
    assert info.version == "1.2.3"
    assert info.sha256 == "abc123"
    assert info.size == 12345678
    assert "Bug fixes" in info.notes


@pytest.mark.unit
def test_parse_manifest_empty() -> None:
    """空/无 version 的 manifest 返回 None。"""
    assert _parse_manifest("") is None
    assert _parse_manifest("releaseDate: 2026") is None


@pytest.mark.unit
def test_update_check_result_properties() -> None:
    """UpdateCheckResult.available 判断。"""
    # 无 latest
    r = UpdateCheckResult()
    assert r.available is False

    # latest 但不比当前新
    r = UpdateCheckResult(
        latest=UpdateInfo(version="1.0.0", released_at="", download_url="", sha256="", size=0),
        is_newer=False,
    )
    assert r.available is False

    # latest 且比当前新
    r = UpdateCheckResult(
        latest=UpdateInfo(version="2.0.0", released_at="", download_url="", sha256="", size=0),
        is_newer=True,
    )
    assert r.available is True


@pytest.mark.unit
def test_check_for_updates_network_error() -> None:
    """网络不通时不抛, 返回带 error 的结果。"""
    from silo.platform.updater import check_for_updates

    result = check_for_updates(current_version="99.99.99", timeout=1)
    # 应该返回 UpdateCheckResult (不抛), latest 为 None
    assert isinstance(result, UpdateCheckResult)
    assert result.latest is None
    assert result.error  # 有错误信息
