"""``silo.datasources.registry`` 单元测试。"""

from __future__ import annotations

import pytest

from silo.datasources.base import AbstractDataSource, DataSourceMeta, HealthReport, HealthStatus
from silo.datasources.registry import DataSourceRegistry


class _DummySource(AbstractDataSource):
    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(id="dummy", name="Dummy", description="测试")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(self, cursor, lookback_seconds):
        return [], 0


@pytest.mark.unit
def test_register_and_get() -> None:
    """注册后能 get 到。"""
    reg = DataSourceRegistry()
    reg.register("dummy", _DummySource)
    assert reg.get("dummy") is _DummySource
    assert "dummy" in reg
    assert len(reg) == 1


@pytest.mark.unit
def test_register_duplicate_raises() -> None:
    """重复注册抛 ValueError。"""
    reg = DataSourceRegistry()
    reg.register("dummy", _DummySource)
    with pytest.raises(ValueError, match="已注册"):
        reg.register("dummy", _DummySource)


@pytest.mark.unit
def test_unregister() -> None:
    """注销后不再存在。"""
    reg = DataSourceRegistry()
    reg.register("dummy", _DummySource)
    reg.unregister("dummy")
    assert "dummy" not in reg
    assert reg.get("dummy") is None


@pytest.mark.unit
def test_metas_returns_all() -> None:
    """metas 返回所有已注册的元信息。"""
    reg = DataSourceRegistry()
    reg.register("d1", _DummySource)
    reg.register("d2", _DummySource)
    metas = reg.metas()
    assert len(metas) == 2


@pytest.mark.unit
def test_iter() -> None:
    """注册表支持迭代。"""
    reg = DataSourceRegistry()
    reg.register("d1", _DummySource)
    items = list(reg)
    assert len(items) == 1
    assert items[0][0] == "d1"
    assert items[0][1] is _DummySource


@pytest.mark.unit
def test_all_returns_copy() -> None:
    """all() 返回副本, 修改不影响原表。"""
    reg = DataSourceRegistry()
    reg.register("d1", _DummySource)
    snapshot = reg.all()
    snapshot.clear()
    assert len(reg) == 1  # 原表未受影响
