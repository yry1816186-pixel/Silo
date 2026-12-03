"""内部事件总线 (解耦 UI 与后端)。

设计目标:
- Core / scheduler / datasources 层**不直接 import UI**, 而是发事件
- UI 层订阅感兴趣的事件类型, 在主线程处理 (Qt 信号槽桥接)
- 轻量同步实现 (单进程内), 不引入消息队列依赖

事件类型用 :class:`StrEnum` 定义, 避免魔术字符串。
订阅返回一个 unsubscribe callable, 便于生命周期管理。

线程安全: 内部用 RLock 保护订阅者列表。
事件分发在**调用方线程** (同步), UI 层需自行 marshal 到主线程。
"""

from __future__ import annotations

import logging
import threading
import weakref
from collections import defaultdict
from collections.abc import Callable
from enum import StrEnum
from typing import Any

log = logging.getLogger(__name__)

# 事件回调签名: 接受任意关键字参数
EventHandler = Callable[..., Any]


class EventType(StrEnum):
    """内置事件类型。

    扩展新事件时在此添加 (避免拼写错误)。
    """

    # ---- 数据源 ----
    DATASOURCE_HEALTH_CHANGED = "datasource.health_changed"  # 数据源健康状态变化
    DATASOURCE_FETCH_STARTED = "datasource.fetch_started"
    DATASOURCE_FETCH_FINISHED = "datasource.fetch_finished"

    # ---- 调度器 ----
    SCHEDULER_REFRESH_STARTED = "scheduler.refresh_started"
    SCHEDULER_REFRESH_FINISHED = "scheduler.refresh_finished"
    SCHEDULER_REFRESH_FAILED = "scheduler.refresh_failed"
    SCHEDULER_STATE_CHANGED = "scheduler.state_changed"

    # ---- 数据变化 ----
    TODOS_ADDED = "todos.added"  # 新增待办 (批量)
    TODOS_UPDATED = "todos.updated"  # 待办状态变更
    FILES_ADDED = "files.added"
    FILES_UPDATED = "files.updated"
    SESSIONS_ADDED = "sessions.added"

    # ---- 反馈 ----
    FEEDBACK_RECORDED = "feedback.recorded"
    CHAT_WEIGHT_CHANGED = "feedback.chat_weight_changed"

    # ---- LLM ----
    LLM_PROVIDER_CHANGED = "llm.provider_changed"
    LLM_CALL_STARTED = "llm.call_started"
    LLM_CALL_FINISHED = "llm.call_finished"
    LLM_ANALYSIS_PROGRESS = "llm.analysis_progress"  # 批量分析进度 (done, total)

    # ---- 应用生命周期 ----
    APP_STARTED = "app.started"
    APP_QUIT = "app.quit"
    CONFIG_CHANGED = "config.changed"
    CONFIG_RECOVERED = "config.recovered"  # 配置文件损坏后自愈重建


class EventBus:
    """同步事件总线 (单进程, 线程安全)。

    用法::

        bus = EventBus()
        unsub = bus.subscribe(EventType.TODOS_ADDED, lambda count, **kw: print(count))
        bus.publish(EventType.TODOS_ADDED, count=5)
        unsub()  # 取消订阅

    或用 weakref 自动管理生命周期 (持有 handler 的对象被 GC 时自动取消)::

        bus.subscribe_weak(EventType.TODOS_ADDED, some_qt_signal.emit, owner=some_object)
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # event_type -> list of handler callables
        self._handlers: dict[EventType, list[EventHandler]] = defaultdict(list)
        # 弱引用订阅: (handler, owner_ref) 对
        self._weak_handlers: dict[EventType, list[tuple[EventHandler, weakref.ref[Any]]]] = (
            defaultdict(list)
        )

    def subscribe(self, event_type: EventType | str, handler: EventHandler) -> Callable[[], None]:
        """订阅事件。返回取消订阅的 callable。

        Args:
            event_type: 事件类型 (枚举或字符串)。
            handler: 事件回调, 接受 publish 时的关键字参数。

        Returns:
            调用即可取消订阅的零参函数。
        """
        et = EventType(event_type)
        with self._lock:
            self._handlers[et].append(handler)

        def _unsubscribe() -> None:
            with self._lock:
                handlers = self._handlers.get(et, [])
                if handler in handlers:
                    handlers.remove(handler)

        return _unsubscribe

    def subscribe_weak(
        self,
        event_type: EventType | str,
        handler: EventHandler,
        owner: Any,
    ) -> Callable[[], None]:
        """弱引用订阅: ``owner`` 被 GC 时自动取消订阅。

        用于 Qt 信号桥接等场景, 避免 UI 对象销毁后仍被事件回调引用。
        """
        et = EventType(event_type)
        owner_ref = weakref.ref(owner, lambda _ref: self._cleanup_weak(et))
        with self._lock:
            self._weak_handlers[et].append((handler, owner_ref))

        def _unsubscribe() -> None:
            with self._lock:
                pairs = self._weak_handlers.get(et, [])
                self._weak_handlers[et] = [(h, r) for (h, r) in pairs if h is not handler]

        return _unsubscribe

    def publish(self, event_type: EventType | str, **payload: Any) -> None:
        """发布事件 (同步, 在当前线程调用所有 handler)。

        Args:
            event_type: 事件类型。
            **payload: 事件数据 (作为关键字参数传给 handler)。

        Note:
            handler 抛异常会被捕获并记日志, 不影响其他 handler 与发布方。
        """
        et = EventType(event_type)
        # 快照 (避免回调中修改列表)
        with self._lock:
            strong = list(self._handlers.get(et, []))
            weak_pairs = [(h, r) for (h, r) in self._weak_handlers.get(et, []) if r() is not None]

        for handler in strong:
            try:
                handler(**payload)
            except Exception:
                log.exception("事件 %s 的 handler %r 抛异常", et, handler)

        for handler, owner_ref in weak_pairs:
            if owner_ref() is None:
                continue
            try:
                handler(**payload)
            except Exception:
                log.exception("事件 %s 的弱引用 handler 抛异常", et)

    def _cleanup_weak(self, et: EventType) -> None:
        """owner 被 GC 后清理失效的弱引用订阅。"""
        with self._lock:
            self._weak_handlers[et] = [
                (h, r) for (h, r) in self._weak_handlers.get(et, []) if r() is not None
            ]

    def subscriber_count(self, event_type: EventType | str) -> int:
        """返回某事件的订阅者数 (测试/诊断用)。"""
        et = EventType(event_type)
        with self._lock:
            return len(self._handlers.get(et, [])) + len(self._weak_handlers.get(et, []))

    def clear(self) -> None:
        """清空所有订阅 (测试用)。"""
        with self._lock:
            self._handlers.clear()
            self._weak_handlers.clear()


# ---------------------------------------------------------------------------
# 全局单例 (整个应用共享一个事件总线)
# ---------------------------------------------------------------------------

_bus: EventBus | None = None
_bus_lock = threading.Lock()


def get_event_bus() -> EventBus:
    """获取全局事件总线单例。"""
    global _bus
    if _bus is None:
        with _bus_lock:
            if _bus is None:
                _bus = EventBus()
    return _bus


def reset_event_bus() -> EventBus:
    """重置全局事件总线 (**仅测试用**)。返回新实例。"""
    global _bus
    with _bus_lock:
        _bus = EventBus()
    return _bus


__all__ = [
    "EventBus",
    "EventHandler",
    "EventType",
    "get_event_bus",
    "reset_event_bus",
]
