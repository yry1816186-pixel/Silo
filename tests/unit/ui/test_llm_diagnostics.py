"""``silo.ui.dialogs.llm_diagnostics`` 测试。

覆盖:
- ``check_ollama_running`` (mock urllib)
- ``check_ollama_installed`` (mock shutil.which)
- ``check_cloud_provider`` (mock settings + keyring)
- ``LLMDiagnosticsDialog`` 基本功能 (实例化 + 重新检测按钮)
- 主窗口 AI 按钮状态切换 (LLM 可用/不可用 → tooltip/着色变化)
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest

# 确保 Qt offscreen
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytestmark = pytest.mark.ui


# ---------------------------------------------------------------------------
# check_ollama_running (mock urllib)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_check_ollama_running_success() -> None:
    """Ollama 服务运行中 → (True, "Ollama 服务运行中")。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_running

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__ = MagicMock(return_value=mock_resp)
    mock_resp.__exit__ = MagicMock(return_value=False)
    with patch("urllib.request.urlopen", return_value=mock_resp):
        ok, msg = check_ollama_running()
    assert ok is True
    assert "运行中" in msg


@pytest.mark.unit
def test_check_ollama_running_http_error() -> None:
    """Ollama 服务返回非 200 → (False, ...)。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_running

    mock_resp = MagicMock()
    mock_resp.status = 500
    mock_resp.__enter__ = MagicMock(return_value=mock_resp)
    mock_resp.__exit__ = MagicMock(return_value=False)
    with patch("urllib.request.urlopen", return_value=mock_resp):
        ok, msg = check_ollama_running()
    assert ok is False
    assert "500" in msg


@pytest.mark.unit
def test_check_ollama_running_connection_refused() -> None:
    """Ollama 服务未启动 (连接拒绝) → (False, "Ollama 服务未启动")。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_running

    with patch("urllib.request.urlopen", side_effect=ConnectionRefusedError("连接拒绝")):
        ok, msg = check_ollama_running()
    assert ok is False
    assert "未启动" in msg


@pytest.mark.unit
def test_check_ollama_running_timeout() -> None:
    """Ollama 服务超时 → (False, "Ollama 服务未启动")。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_running

    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        ok, msg = check_ollama_running()
    assert ok is False
    assert "未启动" in msg


@pytest.mark.unit
def test_check_ollama_running_custom_host() -> None:
    """自定义 host 参数透传到 urlopen。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_running

    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.__enter__ = MagicMock(return_value=mock_resp)
    mock_resp.__exit__ = MagicMock(return_value=False)
    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_urlopen:
        check_ollama_running("http://192.168.1.100:11434")
    # 验证 URL 包含自定义 host
    call_args = mock_urlopen.call_args
    request_obj = call_args[0][0]
    assert "192.168.1.100:11434" in request_obj.full_url
    assert "/api/tags" in request_obj.full_url


# ---------------------------------------------------------------------------
# check_ollama_installed (mock shutil.which)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_check_ollama_installed_found() -> None:
    """PATH 中找到 ollama → (True, "Ollama 已安装")。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_installed

    with patch("shutil.which", return_value="/usr/local/bin/ollama"):
        ok, msg = check_ollama_installed()
    assert ok is True
    assert "已安装" in msg


@pytest.mark.unit
def test_check_ollama_installed_not_found() -> None:
    """PATH 中未找到 ollama → (False, "Ollama 未安装")。"""
    from silo.ui.dialogs.llm_diagnostics import check_ollama_installed

    with patch("shutil.which", return_value=None):
        ok, msg = check_ollama_installed()
    assert ok is False
    assert "未安装" in msg


# ---------------------------------------------------------------------------
# check_cloud_provider (mock settings + keyring)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_check_cloud_provider_no_settings() -> None:
    """settings=None → (True, "未启用云端 provider")。"""
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    ok, msg = check_cloud_provider(None)
    assert ok is True
    assert "未启用" in msg


@pytest.mark.unit
def test_check_cloud_provider_local_ollama() -> None:
    """本地 Ollama provider → (True, "未启用云端 provider")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(provider=LLMProvider.OLLAMA)
    ok, msg = check_cloud_provider(settings)
    assert ok is True
    assert "未启用" in msg


@pytest.mark.unit
def test_check_cloud_provider_none_provider() -> None:
    """provider=none → (True, "未启用云端 provider")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(provider=LLMProvider.NONE)
    ok, msg = check_cloud_provider(settings)
    assert ok is True
    assert "未启用" in msg


@pytest.mark.unit
def test_check_cloud_provider_cloud_with_api_key() -> None:
    """云端 provider 且有 api_key + 已确认 → (True, "已配置")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(
        provider=LLMProvider.DEEPSEEK,
        api_key="sk-test-key",
        cloud_confirmed=True,
    )
    ok, msg = check_cloud_provider(settings)
    assert ok is True
    assert "已配置" in msg
    assert "deepseek" in msg


@pytest.mark.unit
def test_check_cloud_provider_cloud_missing_api_key() -> None:
    """云端 provider 但无 api_key → (False, "API key 缺失")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="", cloud_confirmed=True)
    # keyring 也没有
    with patch("silo.platform.secret_store.load_llm_api_key", return_value=None):
        ok, msg = check_cloud_provider(settings)
    assert ok is False
    assert "API key" in msg


@pytest.mark.unit
def test_check_cloud_provider_cloud_not_confirmed() -> None:
    """云端 provider 有 api_key 但未确认 → (False, "未确认")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(
        provider=LLMProvider.DEEPSEEK,
        api_key="sk-test-key",
        cloud_confirmed=False,
    )
    ok, msg = check_cloud_provider(settings)
    assert ok is False
    assert "未确认" in msg


@pytest.mark.unit
def test_check_cloud_provider_cloud_keyring_fallback() -> None:
    """云端 provider, config 无 api_key 但 keyring 有 → (True, "已配置")。"""
    from silo.core.config import LLMConfig, LLMProvider
    from silo.ui.dialogs.llm_diagnostics import check_cloud_provider

    settings = MagicMock()
    settings.llm = LLMConfig(
        provider=LLMProvider.DEEPSEEK,
        api_key="",  # config 里没有
        cloud_confirmed=True,
    )
    with patch("silo.platform.secret_store.load_llm_api_key", return_value="sk-from-keyring"):
        ok, msg = check_cloud_provider(settings)
    assert ok is True
    assert "已配置" in msg


# ---------------------------------------------------------------------------
# LLMDiagnosticsDialog 基本功能
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_diagnostics_dialog_instantiation(qtbot) -> None:  # type: ignore[no-untyped-def]
    """LLMDiagnosticsDialog 可实例化, 不崩。"""
    from silo.ui.dialogs.llm_diagnostics import LLMDiagnosticsDialog

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    # 应有按钮
    assert hasattr(dlg, "_fix_btn")
    assert hasattr(dlg, "_retry_btn")
    # 标题正确
    assert "LLM 诊断" in dlg.windowTitle()
    # 清理后台线程 (避免 QThread 析构崩溃)
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_retry_button(qtbot) -> None:  # type: ignore[no-untyped-def]
    """点击"重新检测"按钮触发新一轮诊断 (不崩)。"""
    from silo.ui.dialogs.llm_diagnostics import LLMDiagnosticsDialog

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    # 等待初始诊断完成 (后台线程)
    qtbot.wait(200)
    # 点击重新检测
    dlg._retry_btn.click()
    qtbot.wait(200)
    # 不崩即通过 (后台线程会再次跑诊断)
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_can_fix_ollama_not_running(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Ollama 已安装但未运行 → _can_fix 返回 True。"""
    from silo.ui.dialogs.llm_diagnostics import (
        DiagnosticItem,
        DiagnosticReport,
        LLMDiagnosticsDialog,
    )

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    report = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=True, message="Ollama 已安装"),
            DiagnosticItem(name="Ollama 服务", ok=False, message="Ollama 服务未启动"),
            DiagnosticItem(name="云端 LLM", ok=True, message="未启用云端 provider"),
        ]
    )
    assert dlg._can_fix(report) is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_can_fix_api_key_missing(qtbot) -> None:  # type: ignore[no-untyped-def]
    """云端 API key 缺失 → _can_fix 返回 True。"""
    from silo.ui.dialogs.llm_diagnostics import (
        DiagnosticItem,
        DiagnosticReport,
        LLMDiagnosticsDialog,
    )

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    report = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=False, message="Ollama 未安装"),
            DiagnosticItem(name="Ollama 服务", ok=False, message="Ollama 服务未启动"),
            DiagnosticItem(name="云端 LLM", ok=False, message="云端 deepseek 未配置 API key"),
        ]
    )
    assert dlg._can_fix(report) is True
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_can_fix_all_ok(qtbot) -> None:  # type: ignore[no-untyped-def]
    """所有项都通过 → _can_fix 返回 False (无需修复)。"""
    from silo.ui.dialogs.llm_diagnostics import (
        DiagnosticItem,
        DiagnosticReport,
        LLMDiagnosticsDialog,
    )

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    report = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=True, message="Ollama 已安装"),
            DiagnosticItem(name="Ollama 服务", ok=True, message="Ollama 服务运行中"),
            DiagnosticItem(name="云端 LLM", ok=True, message="未启用云端 provider"),
        ]
    )
    assert dlg._can_fix(report) is False
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_report_llm_available(qtbot) -> None:  # type: ignore[no-untyped-def]
    """DiagnosticReport.llm_available: Ollama 运行中 → True。"""
    from silo.ui.dialogs.llm_diagnostics import DiagnosticItem, DiagnosticReport

    report = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=True, message="Ollama 已安装"),
            DiagnosticItem(name="Ollama 服务", ok=True, message="Ollama 服务运行中"),
        ]
    )
    assert report.llm_available is True

    report2 = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=True, message="Ollama 已安装"),
            DiagnosticItem(name="Ollama 服务", ok=False, message="Ollama 服务未启动"),
        ]
    )
    assert report2.llm_available is False


@pytest.mark.unit
def test_diagnostics_dialog_report_llm_available_cloud(qtbot) -> None:  # type: ignore[no-untyped-def]
    """DiagnosticReport.llm_available: 云端已配置 → True。"""
    from silo.ui.dialogs.llm_diagnostics import DiagnosticItem, DiagnosticReport

    report = DiagnosticReport(
        items=[
            DiagnosticItem(name="Ollama 安装", ok=False, message="Ollama 未安装"),
            DiagnosticItem(name="Ollama 服务", ok=False, message="Ollama 服务未启动"),
            DiagnosticItem(name="云端 LLM", ok=True, message="云端 deepseek 已配置"),
        ]
    )
    assert report.llm_available is True


@pytest.mark.unit
def test_diagnostics_dialog_try_start_ollama_not_installed(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Ollama 未安装时 _try_start_ollama 返回 False + 提示。"""
    from silo.ui.dialogs.llm_diagnostics import LLMDiagnosticsDialog

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    with patch("subprocess.Popen", side_effect=FileNotFoundError("not found")):
        result = dlg._try_start_ollama()
    assert result is False
    dlg._cleanup_thread()
    dlg.close()


@pytest.mark.unit
def test_diagnostics_dialog_try_start_ollama_success(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Ollama 已安装时 _try_start_ollama 启动子进程, 返回 True。"""
    from silo.ui.dialogs.llm_diagnostics import LLMDiagnosticsDialog

    dlg = LLMDiagnosticsDialog(settings=None, parent=None)
    qtbot.addWidget(dlg)
    mock_proc = MagicMock()
    with patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
        result = dlg._try_start_ollama()
    assert result is True
    mock_popen.assert_called_once()
    # 验证调用参数包含 "ollama" "serve"
    call_args = mock_popen.call_args[0][0]
    assert "ollama" in call_args
    assert "serve" in call_args
    dlg._cleanup_thread()
    dlg.close()


# ---------------------------------------------------------------------------
# 主窗口 AI 按钮状态切换
# ---------------------------------------------------------------------------


@pytest.fixture()
def main_window(qtbot):  # type: ignore[no-untyped-def]
    """构造一个 MainWindow 实例 (mock repo / scheduler)。"""
    from silo.core.config import ThemeName
    from silo.ui.main_window import MainWindow

    repo = MagicMock()
    repo.count_todos.return_value = 0
    repo.count_overdue_todos.return_value = 0
    repo.count_upcoming_due_todos.return_value = 0
    repo.count_pending_files.return_value = 0

    scheduler = MagicMock()
    scheduler.format_countdown.return_value = "5m"

    win = MainWindow(
        repo=repo,
        scheduler=scheduler,
        initial_theme=ThemeName.MIDNIGHT,
    )
    qtbot.addWidget(win)
    yield win
    # 清理: 停止所有定时器 + 等待 LLM probe 线程完成
    try:
        win._ui_timer.stop()
        win._offline_timer.stop()
        win._cd_timer.stop()
        win._llm_timer.stop()
    except Exception:  # noqa: S110 - 清理失败不影响测试结果
        pass
    # 等待 LLM probe 线程完成 (避免析构崩溃)
    try:
        if win._llm_probe is not None and win._llm_probe.isRunning():
            win._llm_probe.quit()
            win._llm_probe.wait(2000)
    except Exception:  # noqa: S110
        pass
    win.close()


@pytest.mark.unit
def test_main_window_ai_button_initial_state(main_window) -> None:  # type: ignore[no-untyped-def]
    """主窗口初始化后, AI 按钮存在且 _llm_available 字段已初始化。"""
    assert hasattr(main_window, "_ai_btn")
    assert hasattr(main_window, "_llm_available")
    # _llm_available 初始为 None (未检测) 或 bool (已检测)
    assert main_window._llm_available is None or isinstance(main_window._llm_available, bool)


@pytest.mark.unit
def test_main_window_set_llm_available_true(main_window) -> None:  # type: ignore[no-untyped-def]
    """_set_llm_available(True) → tooltip="AI 助手"。"""
    main_window._set_llm_available(True)
    assert main_window._llm_available is True
    assert main_window._ai_btn.toolTip() == "AI 助手"


@pytest.mark.unit
def test_main_window_set_llm_available_false(main_window) -> None:  # type: ignore[no-untyped-def]
    """_set_llm_available(False) → tooltip="AI 助手不可用 — 点击诊断"。"""
    main_window._set_llm_available(False)
    assert main_window._llm_available is False
    assert main_window._ai_btn.toolTip() == "AI 助手不可用 — 点击诊断"


@pytest.mark.unit
def test_main_window_ai_btn_clicked_when_unavailable(main_window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """LLM 不可用时点击 AI 按钮 → 弹诊断对话框 (而非 AI 助手)。"""
    main_window._set_llm_available(False)
    # mock _open_llm_diagnostics 避免真的弹对话框
    called = {"diagnostics": 0, "assistant": 0}

    def _mock_diagnostics() -> None:
        called["diagnostics"] += 1

    def _mock_assistant() -> None:
        called["assistant"] += 1

    main_window._open_llm_diagnostics = _mock_diagnostics  # type: ignore[assignment]
    main_window._open_ai_assistant = _mock_assistant  # type: ignore[assignment]
    main_window._on_ai_btn_clicked()
    assert called["diagnostics"] == 1
    assert called["assistant"] == 0


@pytest.mark.unit
def test_main_window_ai_btn_clicked_when_available(main_window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """LLM 可用时点击 AI 按钮 → 打开 AI 助手 (不弹诊断)。"""
    main_window._set_llm_available(True)
    called = {"diagnostics": 0, "assistant": 0}

    def _mock_diagnostics() -> None:
        called["diagnostics"] += 1

    def _mock_assistant() -> None:
        called["assistant"] += 1

    main_window._open_llm_diagnostics = _mock_diagnostics  # type: ignore[assignment]
    main_window._open_ai_assistant = _mock_assistant  # type: ignore[assignment]
    main_window._on_ai_btn_clicked()
    assert called["diagnostics"] == 0
    assert called["assistant"] == 1


@pytest.mark.unit
def test_main_window_ai_btn_clicked_when_unknown(main_window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """LLM 状态未知 (None) 时点击 AI 按钮 → 打开 AI 助手 (默认走正常路径)。"""
    main_window._llm_available = None
    called = {"assistant": 0}

    def _mock_assistant() -> None:
        called["assistant"] += 1

    main_window._open_ai_assistant = _mock_assistant  # type: ignore[assignment]
    main_window._on_ai_btn_clicked()
    assert called["assistant"] == 1


@pytest.mark.unit
def test_main_window_llm_probe_signal(main_window, qtbot) -> None:  # type: ignore[no-untyped-def]
    """_on_llm_probe_result 接收 True/False → 更新 _llm_available。"""
    main_window._on_llm_probe_result(True)
    assert main_window._llm_available is True
    main_window._on_llm_probe_result(False)
    assert main_window._llm_available is False


@pytest.mark.unit
def test_main_window_llm_timer_exists(main_window) -> None:  # type: ignore[no-untyped-def]
    """主窗口应有 LLM 定时检测定时器 (60 秒间隔)。"""
    assert hasattr(main_window, "_llm_timer")
    # 定时器应存在 (可能正在运行)
    assert main_window._llm_timer is not None
