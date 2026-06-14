"""``silo.core.events`` 测试。"""

from __future__ import annotations

import gc
import threading

import pytest

from silo.core.events import (
    EventBus,
    EventType,
    get_event_bus,
    reset_event_bus,
)


@pytest.mark.unit
def test_subscribe_publish() -> None:
    """订阅后能收到事件。"""
    bus = EventBus()
    received: list[dict] = []

    bus.subscribe(EventType.TODOS_ADDED, lambda **kw: received.append(kw))
    bus.publish(EventType.TODOS_ADDED, count=5, source="wechat")

    assert len(received) == 1
    assert received[0] == {"count": 5, "source": "wechat"}


@pytest.mark.unit
def test_unsubscribe() -> None:
    """取消订阅后不再收到事件。"""
    bus = EventBus()
    received: list[int] = []

    unsub = bus.subscribe(EventType.TODOS_ADDED, lambda count, **kw: received.append(count))
    bus.publish(EventType.TODOS_ADDED, count=1)
    unsub()
    bus.publish(EventType.TODOS_ADDED, count=2)

    assert received == [1]


@pytest.mark.unit
def test_multiple_subscribers() -> None:
    """多个订阅者都收到事件。"""
    bus = EventBus()
    r1: list[int] = []
    r2: list[int] = []
    bus.subscribe(EventType.TODOS_ADDED, lambda count, **kw: r1.append(count))
    bus.subscribe(EventType.TODOS_ADDED, lambda count, **kw: r2.append(count))

    bus.publish(EventType.TODOS_ADDED, count=42)
    assert r1 == [42]
    assert r2 == [42]
    assert bus.subscriber_count(EventType.TODOS_ADDED) == 2


@pytest.mark.unit
def test_handler_exception_doesnt_propagate() -> None:
    """handler 抛异常不影响其他 handler 与发布方。"""
    bus = EventBus()
    ok: list[int] = []

    def boom(**kw: object) -> None:
        msg = "炸了"
        raise RuntimeError(msg)

    bus.subscribe(EventType.TODOS_ADDED, boom)
    bus.subscribe(EventType.TODOS_ADDED, lambda count, **kw: ok.append(count))

    # 不抛
    bus.publish(EventType.TODOS_ADDED, count=1)
    # 第二个 handler 仍执行
    assert ok == [1]


@pytest.mark.unit
def test_string_event_type() -> None:
    """用字符串形式 (枚举的 .value) 也能工作。"""
    bus = EventBus()
    received: list[int] = []
    # 用真实 EventType 的 value 字符串
    evt_str = EventType.TODOS_ADDED.value
    bus.subscribe(evt_str, lambda count, **kw: received.append(count))
    bus.publish(evt_str, count=99)
    assert received == [99]


@pytest.mark.unit
def test_invalid_event_type_raises() -> None:
    """未知事件类型字符串抛 ValueError (EventType 转换)。"""
    with pytest.raises(ValueError):
        EventType("not.a.real.event")


@pytest.mark.unit
def test_weak_subscription_cleanup() -> None:
    """弱引用订阅: owner 被 GC 后自动失效。"""

    class Owner:
        def __init__(self) -> None:
            self.calls: list[int] = []

        def handle(self, count: int, **kw: object) -> None:
            self.calls.append(count)

    bus = EventBus()
    owner = Owner()
    bus.subscribe_weak(EventType.TODOS_ADDED, owner.handle, owner)

    bus.publish(EventType.TODOS_ADDED, count=1)
    assert owner.calls == [1]

    # 删除 owner, GC 后弱引用失效
    del owner
    gc.collect()
    bus.publish(EventType.TODOS_ADDED, count=2)
    # 不报错 (自动清理)


@pytest.mark.unit
def test_thread_safety() -> None:
    """多线程并发 publish 不崩。"""
    bus = EventBus()
    received: list[int] = []
    lock = threading.Lock()

    def handler(count: int, **kw: object) -> None:
        with lock:
            received.append(count)

    bus.subscribe(EventType.TODOS_ADDED, handler)

    def worker() -> None:
        for i in range(100):
            bus.publish(EventType.TODOS_ADDED, count=i)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(received) == 500


@pytest.mark.unit
def test_clear() -> None:
    """clear 清空所有订阅。"""
    bus = EventBus()
    bus.subscribe(EventType.TODOS_ADDED, lambda **kw: None)
    assert bus.subscriber_count(EventType.TODOS_ADDED) == 1
    bus.clear()
    assert bus.subscriber_count(EventType.TODOS_ADDED) == 0


@pytest.mark.unit
def test_global_bus_singleton() -> None:
    """全局事件总线是单例。"""
    bus1 = get_event_bus()
    bus2 = get_event_bus()
    assert bus1 is bus2

    reset_event_bus()
    bus3 = get_event_bus()
    assert bus3 is not bus1


@pytest.mark.unit
def test_event_type_values() -> None:
    """EventType 枚举值符合点分格式。"""
    assert EventType.TODOS_ADDED.value == "todos.added"
    assert EventType.SCHEDULER_REFRESH_STARTED.value == "scheduler.refresh_started"
    # 所有值都是字符串
    for et in EventType:
        assert isinstance(et.value, str)
