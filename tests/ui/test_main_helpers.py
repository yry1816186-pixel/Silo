"""``_main_helpers`` 拆出后的组件测试。

这些类原本混在 main_window.py 里、无独立测试。拆出后补回归覆盖。
"""

from __future__ import annotations

import pytest

from silo.ui._main_helpers import (
    DataUpdateRelay,
    OfflineProbe,
    ProgressRelay,
    QuickAddDialog,
    SignalRelay,
    StatusRelay,
)

# ---------------------------------------------------------------------------
# 中转类: forward -> signal emit
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_signal_relay_forwards_payload(qtbot) -> None:
    relay = SignalRelay()
    captured: list[object] = []
    relay.relayed.connect(captured.append)
    with qtbot.waitSignal(relay.relayed):
        relay.forward(object())
    assert len(captured) == 1


@pytest.mark.unit
def test_progress_relay_forwards_done_total(qtbot) -> None:
    relay = ProgressRelay()
    captured: list[tuple[int, int]] = []
    relay.progressed.connect(lambda d, t: captured.append((d, t)))
    with qtbot.waitSignal(relay.progressed):
        relay.forward(3, 9)
    assert captured == [(3, 9)]


@pytest.mark.unit
def test_data_update_relay_emits(qtbot) -> None:
    relay = DataUpdateRelay()
    fired = {"n": 0}
    relay.updated.connect(lambda: fired.__setitem__("n", fired["n"] + 1))
    with qtbot.waitSignal(relay.updated):
        relay.forward(whatever="ignored")
    with qtbot.waitSignal(relay.updated):
        relay.forward()
    assert fired["n"] == 2


@pytest.mark.unit
def test_status_relay_two_signals(qtbot) -> None:
    relay = StatusRelay()
    msgs: list[str] = []
    launches = {"n": 0}
    relay.changed.connect(msgs.append)
    relay.wechat_launch_finished.connect(lambda: launches.__setitem__("n", launches["n"] + 1))
    with qtbot.waitSignal(relay.changed):
        relay.forward("启动中")
    with qtbot.waitSignal(relay.wechat_launch_finished):
        relay.forward_wechat_launch_finished()
    assert msgs == ["启动中"]
    assert launches["n"] == 1


# ---------------------------------------------------------------------------
# QuickAddDialog: values() 返回四元组
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_quick_add_dialog_values(qtbot) -> None:
    dlg = QuickAddDialog()
    qtbot.addWidget(dlg)
    dlg._title.setText("明天10点交报告")
    dlg._due.setText("明天 10:00")
    dlg._detail.setPlainText("季度报告")
    dlg._priority.setCurrentIndex(1)  # "高"
    title, detail, due, priority = dlg.values()
    assert title == "明天10点交报告"
    assert detail == "季度报告"
    assert due == "明天 10:00"
    assert priority == "high"


@pytest.mark.unit
def test_quick_add_dialog_defaults_empty(qtbot) -> None:
    dlg = QuickAddDialog()
    qtbot.addWidget(dlg)
    title, detail, due, priority = dlg.values()
    assert (title, detail, due, priority) == ("", "", "", "")


# ---------------------------------------------------------------------------
# OfflineProbe: 探测线程不崩 (异常吞掉 -> emit False)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_offline_probe_emits_bool(qtbot) -> None:
    """OfflineProbe.run 发射布尔结果, 不抛异常 (探测失败也 emit False)。"""
    probe = OfflineProbe()
    captured: list[bool] = []
    probe.finished_signal.connect(captured.append)
    probe.run()  # 同步跑 run() 而非 start(), 避免 QThread 事件循环复杂度
    assert len(captured) == 1
    assert isinstance(captured[0], bool)
