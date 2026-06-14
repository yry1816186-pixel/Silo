"""``silo.platform.notifications`` 单元测试 (R4 新增)。

注意: 真正的 native 通知需要 GUI 环境, 这里只测逻辑层 (降级/单例/数据类)。
真实 Qt 通知测试在 tests/ui/ 里用 qtbot 跑。
"""

from __future__ import annotations

import pytest

from silo.platform.notifications import (
    Notification,
    Notifier,
    get_notifier,
    notify,
    reset_notifier,
)


@pytest.mark.unit
def test_notification_dataclass() -> None:
    """Notification 数据类字段。"""
    n = Notification(title="测试", body="内容")
    assert n.title == "测试"
    assert n.body == "内容"
    assert n.level == "info"
    assert n.on_click is None


@pytest.mark.unit
def test_notification_levels() -> None:
    """通知级别支持 info/warning/error。"""
    for level in ("info", "warning", "error"):
        n = Notification(title="x", level=level)
        assert n.level == level


@pytest.mark.unit
def test_notifier_without_tray() -> None:
    """无 tray 时 Notifier 退回到 log (不抛)。"""
    n = Notifier(tray=None)
    assert n.available is True  # 至少有 log 兜底
    # notify 不抛 (降级到 log)
    result = n.notify(Notification(title="test", body="hello"))
    # 在无 GUI 测试环境, 应该返回 False (无法真正发通知) 或 True (log 成功)
    assert isinstance(result, bool)


@pytest.mark.unit
def test_get_notifier_singleton() -> None:
    """get_notifier 返回全局单例。"""
    reset_notifier()
    n1 = get_notifier()
    n2 = get_notifier()
    assert n1 is n2


@pytest.mark.unit
def test_reset_notifier() -> None:
    """reset_notifier 后单例被重建。"""
    reset_notifier()
    n1 = get_notifier()
    reset_notifier()
    n2 = get_notifier()
    assert n1 is not n2


@pytest.mark.unit
def test_notify_helper() -> None:
    """notify() 便捷封装不抛。"""
    reset_notifier()
    result = notify("title", "body", level="warning")
    assert isinstance(result, bool)


@pytest.mark.unit
def test_notifier_method_property() -> None:
    """method 属性返回当前使用的方法名。"""
    n = Notifier(tray=None)
    assert isinstance(n.method, str)
    assert n.method in {"windows_toast", "macos_nc", "linux_libnotify", "qt_tray", "log"}
