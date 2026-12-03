"""数据源注册表 (R3 重做)。

v1 的注册表有两处虚假承诺:
1. 文档说"第三方数据源可通过 entry point ``silo.datasources`` 注册",
   但全仓库**没有** ``importlib.metadata.entry_points`` 发现代码,
   ``pyproject.toml`` 也没有对应 entry_points 表 → 插件机制是空头支票。
2. 单例 ``_backends`` 字典无锁, 若设置 UI 在 worker 线程注册/注销,
   主线程并发读会 ``RuntimeError: dictionary changed size during iteration``。

v2 修复:
1. :func:`load_builtin_backends` 之后自动扫描 entry points
   (第三方 pip 包声明 ``[project.entry-points."silo.datasources"]`` 即被发现)。
2. 所有读写加 RLock, ``metas()`` 单后端异常隔离 (一个坏的插件不拖垮枚举)。
3. :func:`register` 区分 builtin / plugin, 允许覆盖 builtin 时告警。

第三方插件示例 (在另一个 pip 包的 pyproject.toml)::

    [project.entry-points."silo.datasources"]
    telegram = "silo_telegram:TelegramDataSource"
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from silo.datasources.base import AbstractDataSource, DataSourceMeta

log = logging.getLogger(__name__)

#: 第三方插件声明的 entry point 组名
ENTRY_POINT_GROUP = "silo.datasources"


class DataSourceRegistry:
    """数据源注册表 (线程安全单例)。"""

    def __init__(self) -> None:
        self._backends: dict[str, type[AbstractDataSource]] = {}
        self._sources: dict[str, str] = {}  # source_id -> "builtin" | "plugin:<dist>"
        self._lock = threading.RLock()

    def register(
        self,
        source_id: str,
        backend_cls: type[AbstractDataSource],
        *,
        source: str = "builtin",
        overwrite: bool = False,
    ) -> None:
        """注册一个数据源后端。

        Args:
            source_id: 唯一标识 (如 ``"manual"``)。
            backend_cls: 实现了 :class:`AbstractDataSource` 的类。
            source: 注册来源 (``"builtin"`` / ``"plugin:<dist>"`` / 用户自定义)。
            overwrite: 是否覆盖已存在的同名后端 (默认 False, 重复抛错)。

        Raises:
            ValueError: source_id 已存在且 ``overwrite=False``。
        """
        with self._lock:
            if source_id in self._backends and not overwrite:
                msg = f"数据源 {source_id!r} 已注册 (来源: {self._sources.get(source_id)})"
                raise ValueError(msg)
            if source_id in self._backends:
                log.info(
                    "覆盖数据源 %s (旧: %s, 新: %s)",
                    source_id,
                    self._sources.get(source_id),
                    source,
                )
            self._backends[source_id] = backend_cls
            self._sources[source_id] = source
            log.debug("注册数据源: %s -> %s (来源: %s)", source_id, backend_cls.__name__, source)

    def unregister(self, source_id: str) -> None:
        """注销数据源。"""
        with self._lock:
            self._backends.pop(source_id, None)
            self._sources.pop(source_id, None)

    def get(self, source_id: str) -> type[AbstractDataSource] | None:
        """获取数据源类。不存在返回 None。"""
        with self._lock:
            return self._backends.get(source_id)

    def all(self) -> dict[str, type[AbstractDataSource]]:
        """返回所有已注册后端的字典副本 (浅拷贝, 类对象共享)。"""
        with self._lock:
            return dict(self._backends)

    def metas(self) -> list[DataSourceMeta]:
        """返回所有后端的元信息 (单后端异常隔离)。"""
        with self._lock:
            items = list(self._backends.items())
        metas: list[DataSourceMeta] = []
        for source_id, cls in items:
            try:
                metas.append(cls.meta())
            except Exception:
                log.exception("数据源 %s 的 meta() 调用失败, 跳过", source_id)
        return metas

    def sources(self) -> dict[str, str]:
        """返回 source_id → 来源映射副本 (调试用)。"""
        with self._lock:
            return dict(self._sources)

    def __iter__(self) -> Iterator[tuple[str, type[AbstractDataSource]]]:
        with self._lock:
            # 返回副本的迭代器, 避免迭代中被修改
            return iter(list(self._backends.items()))

    def __len__(self) -> int:
        with self._lock:
            return len(self._backends)

    def __contains__(self, source_id: object) -> bool:
        with self._lock:
            return source_id in self._backends


# 全局单例
registry = DataSourceRegistry()


def load_builtin_backends() -> None:
    """加载内置数据源后端 (wechat + manual)。"""
    from silo.datasources.manual.backend import ManualDataSource
    from silo.datasources.wechat.backend import WeChatDataSource

    builtins = (
        ("wechat", cast("type[AbstractDataSource]", WeChatDataSource)),
        ("manual", cast("type[AbstractDataSource]", ManualDataSource)),
    )
    for source_id, cls in builtins:
        if source_id not in registry:
            with contextlib.suppress(ValueError):
                registry.register(
                    source_id, cls, source="builtin"
                )  # 已注册 (load_builtin_backends 可能被多次调用)


def discover_plugin_backends() -> dict[str, str]:
    """扫描 entry points 发现第三方插件数据源 (R3 新增)。

    第三方包在 pyproject.toml 声明::

        [project.entry-points."silo.datasources"]
        telegram = "silo_telegram:TelegramDataSource"

    本函数会 import 对应的类并注册到 registry。

    Returns:
        ``{source_id: "plugin:<dist>"}`` 成功加载的插件映射。
        失败的插件只记日志, 不抛 (避免一个坏插件拖垮启动)。
    """
    loaded: dict[str, str] = {}
    try:
        from importlib.metadata import entry_points
    except ImportError:
        log.warning("importlib.metadata 不可用, 跳过插件发现")
        return loaded

    try:
        eps = entry_points(group=ENTRY_POINT_GROUP)
    except TypeError:
        # Python 3.8/3.9 的 entry_points 签名不同
        try:
            all_eps = cast(Any, entry_points())
            eps = (
                all_eps.select(group=ENTRY_POINT_GROUP)
                if hasattr(all_eps, "select")
                else all_eps.get(ENTRY_POINT_GROUP, ())
            )
        except Exception:
            log.debug("entry_points() 调用失败", exc_info=True)
            return loaded
    except Exception:
        log.debug("entry_points 发现失败", exc_info=True)
        return loaded

    for ep in eps:
        try:
            cls = cast("type[AbstractDataSource]", ep.load())
            source_tag = f"plugin:{ep.value.split(':')[0] if ':' in ep.value else ep.name}"
            registry.register(ep.name, cls, source=source_tag, overwrite=True)
            loaded[ep.name] = source_tag
            log.info("加载插件数据源: %s (from %s)", ep.name, source_tag)
        except Exception:
            log.exception("插件数据源 %s 加载失败", ep.name)
    return loaded


def load_all_backends() -> dict[str, str]:
    """加载内置 + 插件后端 (启动时调用一次)。

    Returns:
        成功加载的插件映射 (供 doctor/CLI 展示)。
    """
    load_builtin_backends()
    return discover_plugin_backends()


__all__ = [
    "ENTRY_POINT_GROUP",
    "DataSourceRegistry",
    "discover_plugin_backends",
    "load_all_backends",
    "load_builtin_backends",
    "registry",
]
