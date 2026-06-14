"""数据源注册表。

注册和发现数据源后端。第三方数据源可通过 entry point ``silo.datasources``
注册, 自动出现在设置 UI 的"添加数据源"列表里。

用法::

    from silo.datasources.registry import registry
    from silo.datasources.manual import ManualDataSource

    registry.register("manual", ManualDataSource)
    ds_cls = registry.get("manual")
    meta = ds_cls.meta()

在 Phase 2 实现完整版, Phase 0 只提供骨架。
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from silo.datasources.base import AbstractDataSource, DataSourceMeta

log = logging.getLogger(__name__)


class DataSourceRegistry:
    """数据源注册表 (单例)。"""

    def __init__(self) -> None:
        self._backends: dict[str, type[AbstractDataSource]] = {}

    def register(self, source_id: str, backend_cls: type[AbstractDataSource]) -> None:
        """注册一个数据源后端。

        Args:
            source_id: 唯一标识 (如 ``"manual"``)。
            backend_cls: 实现了 :class:`AbstractDataSource` 的类。

        Raises:
            ValueError: source_id 已存在。
        """
        if source_id in self._backends:
            msg = f"数据源 {source_id!r} 已注册"
            raise ValueError(msg)
        self._backends[source_id] = backend_cls
        log.debug("注册数据源: %s -> %s", source_id, backend_cls.__name__)

    def unregister(self, source_id: str) -> None:
        """注销数据源。"""
        self._backends.pop(source_id, None)

    def get(self, source_id: str) -> type[AbstractDataSource] | None:
        """获取数据源类。不存在返回 None。"""
        return self._backends.get(source_id)

    def all(self) -> dict[str, type[AbstractDataSource]]:
        """返回所有已注册后端的字典副本。"""
        return dict(self._backends)

    def metas(self) -> list[DataSourceMeta]:
        """返回所有后端的元信息。"""
        return [cls.meta() for cls in self._backends.values()]

    def __iter__(self) -> Iterator[tuple[str, type[AbstractDataSource]]]:
        return iter(self._backends.items())

    def __len__(self) -> int:
        return len(self._backends)

    def __contains__(self, source_id: object) -> bool:
        return source_id in self._backends


# 全局单例
registry = DataSourceRegistry()


def load_builtin_backends() -> None:
    """加载内置数据源后端 (wechat + manual)。"""
    from silo.datasources.manual.backend import ManualDataSource
    from silo.datasources.wechat.backend import WeChatDataSource

    if "wechat" not in registry:
        registry.register("wechat", WeChatDataSource)
    if "manual" not in registry:
        registry.register("manual", ManualDataSource)


__all__ = ["DataSourceRegistry", "load_builtin_backends", "registry"]
