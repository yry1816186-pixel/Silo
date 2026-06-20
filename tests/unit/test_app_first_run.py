"""``silo.app`` 首启检测逻辑测试。

覆盖 ``_needs_wechat_init`` (v3.0.4 快速路径):
- 无 wechat 数据源 → True (需要初始化)
- 有 wechat 但无 passphrase → True
- 有 wechat + 无 db_dir → True
- 有 wechat + 配置齐全 + 目录存在 → False (信任配置, 不再做昂贵的逐 db 验证)
- 有 wechat + 配置齐全 + 目录不存在 → True (目录失效, 重新发现)
- disabled wechat → True
- 非 wechat 后端 → True

注: v3.0.4 起不再每次启动对全部 db 跑密钥验证 (原 4.5s 主线程阻塞),
改为信任配置; 真正解密失败由 refresh 时降级处理。故"无效密钥"不再在此处判定。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.app import _needs_wechat_init
from silo.core.config import DataSourceEntry, SiloSettings


@pytest.mark.unit
def test_needs_init_no_datasources() -> None:
    """无任何数据源 → 需要初始化。"""
    settings = SiloSettings()
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_needs_init_wechat_without_passphrase() -> None:
    """有 wechat 数据源但无 passphrase → 需要初始化。"""
    settings = SiloSettings()
    settings.datasources = [DataSourceEntry(backend="wechat", enabled=True, db_dir="/some/path")]
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_needs_init_wechat_without_db_dir() -> None:
    """有 passphrase 但无 db_dir → 需要初始化。"""
    settings = SiloSettings()
    settings.datasources = [
        DataSourceEntry(backend="wechat", enabled=True, passphrase_hex="ab" * 32)
    ]
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_no_init_needed_with_valid_key(tmp_path: Path) -> None:
    """有 wechat + 配置齐全 + 目录存在 → 不需要初始化 (信任配置, 不验证密钥)。"""
    settings = SiloSettings()
    settings.datasources = [
        DataSourceEntry(
            backend="wechat",
            enabled=True,
            db_dir=str(tmp_path),  # 真实存在的临时目录
            passphrase_hex="ab" * 32,
        )
    ]
    # v3.0.4: 不再调用 verify_passphrase_against_dbs (省 4.5s), 直接信任
    assert _needs_wechat_init(settings) is False


@pytest.mark.unit
def test_needs_init_when_db_dir_missing(tmp_path: Path) -> None:
    """配置齐全但 db_dir 目录已不存在 (换机器/重装) → 需要重新发现。"""
    settings = SiloSettings()
    settings.datasources = [
        DataSourceEntry(
            backend="wechat",
            enabled=True,
            db_dir=str(tmp_path / "nonexistent_dir"),
            passphrase_hex="ab" * 32,
        )
    ]
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_needs_init_disabled_wechat_counts_as_missing(tmp_path: Path) -> None:
    """disabled 的 wechat 数据源视为不存在 → 需要初始化。"""
    settings = SiloSettings()
    settings.datasources = [
        DataSourceEntry(
            backend="wechat",
            enabled=False,  # 禁用
            db_dir=str(tmp_path),
            passphrase_hex="ab" * 32,
        )
    ]
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_needs_init_non_wechat_backend_ignored() -> None:
    """非 wechat 后端不影响判断。"""
    settings = SiloSettings()
    settings.datasources = [DataSourceEntry(backend="manual", enabled=True)]
    assert _needs_wechat_init(settings) is True


@pytest.mark.unit
def test_assemble_components_passes_extra_fields_to_datasource(tmp_path: Path) -> None:
    """DataSourceEntry 的 extra 字段 (db_dir/passphrase_hex/wxid) 必须完整传给数据源。

    回归: assemble_components 原用 ``entry.__dict__`` 取字段, 但 pydantic v2 的
    ``extra="allow"`` 字段存在 ``__pydantic_extra__`` 而非 ``__dict__``, 导致
    WeChatDataSource 收到空 passphrase_hex → 刷新跳过解密 → 永远抓不到新消息。
    修复改用 ``entry.model_dump()``。本测试锁定该修复。
    """
    from silo.app import assemble_components
    from silo.datasources.registry import load_builtin_backends, registry

    passphrase = "ab" * 32  # 64 hex chars
    settings = SiloSettings()
    settings.datasources = [
        DataSourceEntry(
            backend="wechat",
            enabled=True,
            display_name="测试",
            db_dir=str(tmp_path),
            passphrase_hex=passphrase,
            wxid="wxid_test_1234",
        )
    ]

    # assemble_components 会建 repo/db, 用 tmp 重定向数据目录
    from silo.platform import paths

    paths.reset_path_cache()
    import os

    os.environ["SILO_DEV"] = "1"
    try:
        load_builtin_backends()
        components = assemble_components(settings)
        ds = components["data_sources"][0]
        assert ds.db_dir == str(tmp_path), f"db_dir 丢失: {ds.db_dir!r}"
        assert ds.passphrase_hex == passphrase, (
            f"passphrase_hex 丢失: len={len(ds.passphrase_hex or '')}"
        )
    finally:
        os.environ.pop("SILO_DEV", None)
        paths.reset_path_cache()
        # 清理 registry 避免污染其他测试
        registry._backends.clear()
