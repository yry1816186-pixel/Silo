"""``silo.datasources.registry`` 单元测试 (R3 扩展)。"""

from __future__ import annotations

import threading

import pytest

from silo.datasources.base import AbstractDataSource, DataSourceMeta, HealthReport, HealthStatus
from silo.datasources.registry import (
    DataSourceRegistry,
    discover_plugin_backends,
)


class _DummySource(AbstractDataSource):
    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(id="dummy", name="Dummy", description="测试")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(self, cursor, lookback_seconds):
        return [], 0


class _BrokenBackend(AbstractDataSource):
    """meta() 会抛异常的坏后端 (测试 metas() 隔离)。"""

    @classmethod
    def meta(cls) -> DataSourceMeta:
        raise RuntimeError("boom")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(self, cursor, lookback_seconds):
        return [], 0


@pytest.fixture()
def fresh_registry() -> DataSourceRegistry:
    """每个测试一个干净的 registry。"""
    return DataSourceRegistry()


@pytest.mark.unit
def test_register_and_get(fresh_registry: DataSourceRegistry) -> None:
    """注册后能 get 到。"""
    fresh_registry.register("dummy", _DummySource)
    assert fresh_registry.get("dummy") is _DummySource
    assert "dummy" in fresh_registry
    assert len(fresh_registry) == 1


@pytest.mark.unit
def test_register_duplicate_raises(fresh_registry: DataSourceRegistry) -> None:
    """重复注册抛 ValueError。"""
    fresh_registry.register("dummy", _DummySource)
    with pytest.raises(ValueError, match="已注册"):
        fresh_registry.register("dummy", _DummySource)


@pytest.mark.unit
def test_unregister(fresh_registry: DataSourceRegistry) -> None:
    """注销后不再存在。"""
    fresh_registry.register("dummy", _DummySource)
    fresh_registry.unregister("dummy")
    assert "dummy" not in fresh_registry
    assert fresh_registry.get("dummy") is None


@pytest.mark.unit
def test_metas_returns_all(fresh_registry: DataSourceRegistry) -> None:
    """metas 返回所有已注册的元信息。"""
    fresh_registry.register("d1", _DummySource)
    fresh_registry.register("d2", _DummySource)
    metas = fresh_registry.metas()
    assert len(metas) == 2


@pytest.mark.unit
def test_iter(fresh_registry: DataSourceRegistry) -> None:
    """注册表支持迭代。"""
    fresh_registry.register("d1", _DummySource)
    items = list(fresh_registry)
    assert len(items) == 1
    assert items[0][0] == "d1"
    assert items[0][1] is _DummySource


@pytest.mark.unit
def test_all_returns_copy(fresh_registry: DataSourceRegistry) -> None:
    """all() 返回副本, 修改不影响原表。"""
    fresh_registry.register("d1", _DummySource)
    snapshot = fresh_registry.all()
    snapshot.clear()
    assert len(fresh_registry) == 1  # 原表未受影响


# ===========================================================================
# R3 新增
# ===========================================================================


@pytest.mark.unit
def test_register_overwrite(fresh_registry: DataSourceRegistry) -> None:
    """overwrite=True 允许覆盖。"""

    class _Other(_DummySource):
        pass

    fresh_registry.register("a", _DummySource)
    fresh_registry.register("a", _Other, overwrite=True)
    assert fresh_registry.get("a") is _Other


@pytest.mark.unit
def test_metas_isolates_broken_backend(fresh_registry: DataSourceRegistry) -> None:
    """R3 修复: metas() 单后端异常隔离 (一个坏插件不拖垮枚举)。"""
    fresh_registry.register("good", _DummySource)
    fresh_registry.register("broken", _BrokenBackend)
    metas = fresh_registry.metas()
    # broken 被跳过, 只剩 good
    assert len(metas) == 1
    assert metas[0].id == "dummy"


@pytest.mark.unit
def test_thread_safe_concurrent_access(fresh_registry: DataSourceRegistry) -> None:
    """R3 修复: 并发读写不崩 (RLock 保护)。

    v1 的字典无锁, worker 线程注册 + 主线程读会 RuntimeError。
    """
    errors: list[Exception] = []

    def writer() -> None:
        try:
            for i in range(50):
                fresh_registry.register(f"src_{i}", _DummySource, overwrite=True)
        except Exception as e:
            errors.append(e)

    def reader() -> None:
        try:
            for _ in range(50):
                _ = fresh_registry.all()
                _ = fresh_registry.metas()
        except Exception as e:
            errors.append(e)

    t1 = threading.Thread(target=writer)
    t2 = threading.Thread(target=reader)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert errors == []
    assert len(fresh_registry) == 50


@pytest.mark.unit
def test_sources_tracking(fresh_registry: DataSourceRegistry) -> None:
    """R3: sources() 返回注册来源映射。"""
    fresh_registry.register("a", _DummySource, source="builtin")
    fresh_registry.register("b", _DummySource, source="plugin:my_pkg")
    sources = fresh_registry.sources()
    assert sources["a"] == "builtin"
    assert sources["b"] == "plugin:my_pkg"


@pytest.mark.unit
def test_discover_plugin_backends_returns_dict() -> None:
    """R3: discover_plugin_backends 不抛异常, 返回 dict (即便无插件)。"""
    result = discover_plugin_backends()
    assert isinstance(result, dict)
