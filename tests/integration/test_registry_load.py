"""``silo.datasources.registry`` 集成测试 (load_builtin_backends)。"""

from __future__ import annotations

import pytest

from silo.datasources.registry import load_builtin_backends, registry


@pytest.mark.integration
def test_load_builtin_backends() -> None:
    """加载内置后端后, wechat 和 manual 都已注册。"""
    load_builtin_backends()
    assert "wechat" in registry
    assert "manual" in registry


@pytest.mark.integration
def test_builtin_metas() -> None:
    """内置后端的 meta 信息正确。"""
    load_builtin_backends()
    metas = registry.metas()
    ids = {m.id for m in metas}
    assert "wechat" in ids
    assert "manual" in ids


@pytest.mark.integration
def test_get_wechat_class() -> None:
    """能获取 WeChatDataSource 类。"""
    load_builtin_backends()
    cls = registry.get("wechat")
    assert cls is not None
    meta = cls.meta()
    assert meta.id == "wechat"


@pytest.mark.integration
def test_get_manual_class() -> None:
    """能获取 ManualDataSource 类。"""
    load_builtin_backends()
    cls = registry.get("manual")
    assert cls is not None
    meta = cls.meta()
    assert meta.id == "manual"
