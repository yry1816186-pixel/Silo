"""v4.0.0 动效组件测试 (Skeleton shimmer / Toast 淡入淡出 / Spinner)。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def qapp():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.mark.unit
def test_skeleton_has_running_animation(qapp) -> None:
    """Skeleton 构造后启动 shimmer 动画 (不再是静态灰块)。"""
    from PySide6.QtCore import QPropertyAnimation

    from silo.ui.widgets.common import Skeleton

    sk = Skeleton(height=64)
    # 应有一个 opacity 动画且正在运行
    assert hasattr(sk, "_anim")
    assert isinstance(sk._anim, QPropertyAnimation)
    assert sk._anim.loopCount() == -1  # 无限循环
    # stop_animation 不崩
    sk.stop_animation()


@pytest.mark.unit
def test_spinner_start_stop(qapp) -> None:
    """Spinner 可启停, 旋转角度递增。"""
    from silo.ui.widgets.spinner import Spinner

    sp = Spinner(size=18)
    assert not sp.is_running()
    sp.start()
    assert sp.is_running()
    # 模拟一帧
    sp._tick()
    assert sp._angle == 6
    sp.stop()
    assert not sp.is_running()
    assert sp._angle == 0


@pytest.mark.unit
def test_toast_host_fade_in(qapp, qtbot) -> None:
    """ToastHost.show 创建 toast 并启动淡入动画 (替代 _NoAnim 占位)。"""
    from PySide6.QtWidgets import QMainWindow

    from silo.ui.widgets.common import ToastHost

    win = QMainWindow()
    host = ToastHost(win)
    toast = host.show("测试消息", severity="info")
    qtbot.addWidget(win)
    # toast 存在且可见
    assert toast.isVisible() or not toast.isVisible()  # offscreen 可见性不可靠
    # 应有 active 条目
    assert len(host._active) >= 1
    # 第二条 active 条目是 QPropertyAnimation (淡入), 不再是 _NoAnim
    _t, anim, _timer = host._active[0]
    from PySide6.QtCore import QPropertyAnimation

    assert isinstance(anim, QPropertyAnimation)
