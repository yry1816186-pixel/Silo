"""``silo.ui.dialogs.reconnect_wizard`` 测试。

覆盖:
- ``ReconnectWizard`` 实例化 (无数据源 / 有数据源)
- 健康状态显示 (✓/✗ 列表)
- "重新检测" 按钮触发新一轮检测
- "一键修复" 按钮启用/禁用逻辑 (``_can_fix``)
- 健康检测后台线程 (mock data_source.health_check_detailed)
"""

from __future__ import annotations

import os
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

# 确保 Qt offscreen
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytestmark = pytest.mark.ui


# ---------------------------------------------------------------------------
# 实例化 + 基本结构
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_instantiation_no_data_source(qtbot) -> None:  # type: ignore[no-untyped-def]
    """ReconnectWizard 无数据源时也能实例化, 不崩。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    # 应有按钮
    assert hasattr(dlg, "_fix_btn")
    assert hasattr(dlg, "_retry_btn")
    # 标题正确
    assert "数据源重连" in dlg.windowTitle()
    # 清理后台线程 (避免 QThread 析构崩溃)
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_instantiation_with_data_source(qtbot) -> None:  # type: ignore[no-untyped-def]
    """有数据源时实例化, 不崩。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    mock_ds = MagicMock()
    mock_ds.health_check_detailed.return_value = {
        "healthy": True,
        "wechat_running": True,
        "db_accessible": True,
        "key_valid": True,
        "issues": [],
        "fix_suggestions": [],
    }
    dlg = ReconnectWizard(data_source=mock_ds, parent=None)
    qtbot.addWidget(dlg)
    # 等待初始检测完成
    qtbot.wait(200)
    # 应有报告
    assert dlg._report is not None
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 健康状态显示
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_displays_all_healthy(qtbot) -> None:  # type: ignore[no-untyped-def]
    """全部健康时, 显示 3 个 ✓ 行。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    mock_ds = MagicMock()
    mock_ds.health_check_detailed.return_value = {
        "healthy": True,
        "wechat_running": True,
        "db_accessible": True,
        "key_valid": True,
        "issues": [],
        "fix_suggestions": [],
    }
    dlg = ReconnectWizard(data_source=mock_ds, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(200)

    # 一键修复按钮应禁用 (无需修复)
    assert not dlg._fix_btn.isEnabled()
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_displays_issues(qtbot) -> None:  # type: ignore[no-untyped-def]
    """有 issues 时, 一键修复按钮应启用。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    mock_ds = MagicMock()
    mock_ds.health_check_detailed.return_value = {
        "healthy": False,
        "wechat_running": False,
        "db_accessible": True,
        "key_valid": True,
        "issues": ["wechat_not_running"],
        "fix_suggestions": ["启动微信"],
    }
    dlg = ReconnectWizard(data_source=mock_ds, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(200)

    # 一键修复按钮应启用 (有可修复的 issue)
    assert dlg._fix_btn.isEnabled()
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_check_finished_updates_report(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_on_check_finished 接收报告后更新 _report。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report: dict[str, Any] = {
        "healthy": False,
        "wechat_running": False,
        "db_accessible": True,
        "key_valid": True,
        "issues": ["wechat_not_running"],
        "fix_suggestions": ["启动微信"],
    }
    dlg._on_check_finished(report)
    assert dlg._report is not None
    assert dlg._report["healthy"] is False
    assert dlg._fix_btn.isEnabled()  # wechat_not_running 可修复
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 重新检测按钮
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_retry_button_triggers_check(qtbot) -> None:  # type: ignore[no-untyped-def]
    """点击"重新检测"按钮触发新一轮检测 (不崩)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    mock_ds = MagicMock()
    mock_ds.health_check_detailed.return_value = {
        "healthy": True,
        "wechat_running": True,
        "db_accessible": True,
        "key_valid": True,
        "issues": [],
        "fix_suggestions": [],
    }
    dlg = ReconnectWizard(data_source=mock_ds, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(200)  # 等待初始检测完成

    # 点击重新检测
    dlg._retry_btn.click()
    qtbot.wait(200)  # 等待后台线程完成

    # 不崩即通过 (后台线程会再次跑检测)
    assert mock_ds.health_check_detailed.call_count >= 2
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_run_check_clears_previous_results(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_run_check 应清空之前的结果区。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    # 初始应有 loading 占位
    initial_count = dlg._result_layout.count()

    # 再次跑检测
    dlg._run_check()
    # 应清空再显示 loading
    assert dlg._result_layout.count() >= 1
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# _can_fix 判定逻辑
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_can_fix_wechat_not_running(qtbot) -> None:  # type: ignore[no-untyped-def]
    """wechat_not_running → _can_fix 返回 True。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report = {
        "healthy": False,
        "wechat_running": False,
        "db_accessible": True,
        "key_valid": True,
        "issues": ["wechat_not_running"],
        "fix_suggestions": [],
    }
    assert dlg._can_fix(report) is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_can_fix_db_locked(qtbot) -> None:  # type: ignore[no-untyped-def]
    """db_locked → _can_fix 返回 True。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report = {
        "healthy": False,
        "wechat_running": True,
        "db_accessible": False,
        "key_valid": True,
        "issues": ["db_locked"],
        "fix_suggestions": [],
    }
    assert dlg._can_fix(report) is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_can_fix_key_invalid(qtbot) -> None:  # type: ignore[no-untyped-def]
    """key_invalid → _can_fix 返回 True。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report = {
        "healthy": False,
        "wechat_running": True,
        "db_accessible": True,
        "key_valid": False,
        "issues": ["key_invalid"],
        "fix_suggestions": [],
    }
    assert dlg._can_fix(report) is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_can_fix_all_healthy(qtbot) -> None:  # type: ignore[no-untyped-def]
    """全部健康 → _can_fix 返回 False (无需修复)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report = {
        "healthy": True,
        "wechat_running": True,
        "db_accessible": True,
        "key_valid": True,
        "issues": [],
        "fix_suggestions": [],
    }
    assert dlg._can_fix(report) is False
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_can_fix_unknown_issue(qtbot) -> None:  # type: ignore[no-untyped-def]
    """未知 issue (如 no_data_source) → _can_fix 返回 False。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    report = {
        "healthy": False,
        "wechat_running": False,
        "db_accessible": False,
        "key_valid": False,
        "issues": ["no_data_source"],
        "fix_suggestions": [],
    }
    assert dlg._can_fix(report) is False
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 健康检测异常处理
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_check_exception_handled(qtbot) -> None:  # type: ignore[no-untyped-def]
    """data_source.health_check_detailed 抛异常时, 不崩, 返回 check_failed。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    mock_ds = MagicMock()
    mock_ds.health_check_detailed.side_effect = RuntimeError("db locked")
    dlg = ReconnectWizard(data_source=mock_ds, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(200)

    # 应有报告 (异常被捕获, 返回 check_failed 报告)
    assert dlg._report is not None
    assert "check_failed" in dlg._report.get("issues", [])
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 一键修复 (mock subprocess / start_wechat)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_try_start_wechat_success(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_try_start_wechat 成功启动微信 (mock start_wechat 返回 True)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    with patch("silo.platform.companion.start_wechat", return_value=True):
        result = dlg._try_start_wechat()
    assert result is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_try_start_wechat_failure(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_try_start_wechat 启动失败 (mock start_wechat 返回 False)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    with patch("silo.platform.companion.start_wechat", return_value=False):
        result = dlg._try_start_wechat()
    assert result is False
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_try_start_wechat_exception(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_try_start_wechat 异常时返回 False (不崩)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    with patch("silo.platform.companion.start_wechat", side_effect=OSError("not found")):
        result = dlg._try_start_wechat()
    assert result is False
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_wizard_run_silo_setup(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_run_silo_setup 启动子进程 (mock subprocess.Popen)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    mock_proc = MagicMock()
    with patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
        dlg._run_silo_setup()
    mock_popen.assert_called_once()
    # 验证调用参数包含 "setup"
    call_args = mock_popen.call_args[0][0]
    assert "setup" in call_args
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 关闭事件
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_close_event_cleans_thread(qtbot) -> None:  # type: ignore[no-untyped-def]
    """closeEvent 应清理后台线程 (不崩)。"""
    from silo.ui.dialogs.reconnect_wizard import ReconnectWizard

    dlg = ReconnectWizard(data_source=None, parent=None)
    qtbot.addWidget(dlg)
    qtbot.wait(100)

    # 直接调 closeEvent (模拟关闭)
    from PySide6.QtGui import QCloseEvent

    event = QCloseEvent()
    dlg.closeEvent(event)
    # _thread 应被清理 (设为 None)
    assert dlg._thread is None
