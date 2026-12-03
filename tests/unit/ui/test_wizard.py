"""``silo.ui.dialogs.wizard`` 测试 (v4: 3 步渐进式)。

覆盖:
- ``OnboardingWizard`` 实例化 (3 步结构 + 进度指示器)
- 3 步导航 (下一步 / 上一步 / 跳过)
- 进度指示器状态 (当前步 / 已完成 / 未完成)
- 隐私偏好选择 (本地优先默认 / 云端增强强制提示)
- ``build_settings`` 配置构造 (本地优先 / 云端 / 全跳过默认)
- 后台检测线程 (mock discover + check_ollama_running)
- 欢迎页入场动效 (不崩 + 持有动画引用)
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QWidget

# 确保 Qt offscreen
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytestmark = pytest.mark.ui


# ---------------------------------------------------------------------------
# 实例化 + 基本结构
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_instantiation(qtbot) -> None:  # type: ignore[no-untyped-def]
    """OnboardingWizard 可实例化, 不崩, 含 3 步页面。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    # 应有 3 个页面
    assert hasattr(wiz, "_welcome_page")
    assert hasattr(wiz, "_datasource_page")
    assert hasattr(wiz, "_privacy_page")
    # 应有进度指示器
    assert hasattr(wiz, "_progress")
    # 应有底部按钮
    assert hasattr(wiz, "_back_btn")
    assert hasattr(wiz, "_skip_btn")
    assert hasattr(wiz, "_next_btn")
    # 标题正确
    assert "Silo" in wiz.windowTitle()
    # 初始步 = 0
    assert wiz._current_step == 0
    # 清理
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_has_three_steps_in_stack(qtbot) -> None:  # type: ignore[no-untyped-def]
    """QStackedWidget 应含 3 个页面 (welcome / datasource / privacy)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    assert wiz._stack.count() == 3
    assert wiz._stack.widget(0) is wiz._welcome_page
    assert wiz._stack.widget(1) is wiz._datasource_page
    assert wiz._stack.widget(2) is wiz._privacy_page
    wiz._datasource_page.cleanup_thread()
    wiz.close()


# ---------------------------------------------------------------------------
# 进度指示器
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_progress_indicator_initial_state(qtbot) -> None:  # type: ignore[no-untyped-def]
    """进度指示器初始: step=0, completed=空集。"""
    from silo.ui.dialogs.wizard import _ProgressIndicator
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    prog = _ProgressIndicator(total_steps=3, current_step=0, palette=pal)
    qtbot.addWidget(prog)
    assert prog.step() == 0
    assert prog._completed == set()


@pytest.mark.unit
def test_progress_indicator_set_step_forward(qtbot) -> None:  # type: ignore[no-untyped-def]
    """前进: set_step(2) → step=2, completed={0,1}。"""
    from silo.ui.dialogs.wizard import _ProgressIndicator
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    prog = _ProgressIndicator(total_steps=3, current_step=0, palette=pal)
    qtbot.addWidget(prog)
    prog.set_step(2)
    assert prog.step() == 2
    assert prog._completed == {0, 1}


@pytest.mark.unit
def test_progress_indicator_set_step_backward(qtbot) -> None:  # type: ignore[no-untyped-def]
    """后退: 从 step=2 回到 step=0 → completed=空集。"""
    from silo.ui.dialogs.wizard import _ProgressIndicator
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    prog = _ProgressIndicator(total_steps=3, current_step=0, palette=pal)
    qtbot.addWidget(prog)
    prog.set_step(2)
    prog.set_step(0)
    assert prog.step() == 0
    assert prog._completed == set()


@pytest.mark.unit
def test_progress_indicator_clamps_step(qtbot) -> None:  # type: ignore[no-untyped-def]
    """set_step 越界自动钳制到 [0, total-1]。"""
    from silo.ui.dialogs.wizard import _ProgressIndicator
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    prog = _ProgressIndicator(total_steps=3, current_step=0, palette=pal)
    qtbot.addWidget(prog)
    prog.set_step(99)
    assert prog.step() == 2
    prog.set_step(-5)
    assert prog.step() == 0


# ---------------------------------------------------------------------------
# 导航: 下一步 / 上一步 / 跳过
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wizard_next_from_welcome(qtbot) -> None:  # type: ignore[no-untyped-def]
    """从欢迎页 (step 0) 下一步 → step 1 (数据源页)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    # mock 数据源页 start_probe 避免后台线程
    wiz._datasource_page.start_probe = MagicMock()  # type: ignore[method-assign]
    wiz._go_next()
    assert wiz._current_step == 1
    # 进度指示器同步
    assert wiz._progress.step() == 1
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_next_then_back(qtbot) -> None:  # type: ignore[no-untyped-def]
    """下一步到 step 1, 上一步回到 step 0。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page.start_probe = MagicMock()  # type: ignore[method-assign]
    wiz._go_next()
    assert wiz._current_step == 1
    wiz._go_back()
    assert wiz._current_step == 0
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_back_at_step0_noop(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 0 时按上一步 → 不动 (仍 step 0)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._go_back()
    assert wiz._current_step == 0
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_skip_from_datasource(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 1 跳过 → step 2, skipped_steps 含 1。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page.start_probe = MagicMock()  # type: ignore[method-assign]
    wiz._set_step(1)
    wiz._skip_current()
    assert wiz._current_step == 2
    assert 1 in wiz._skipped_steps
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_skip_privacy_finishes(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 2 跳过 → 调用 _finish (mock accept 避免真弹完成对话框)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    # mock _finish 避免弹完成对话框
    called = {"finish": 0}

    def _mock_finish() -> None:
        called["finish"] += 1

    wiz._finish = _mock_finish  # type: ignore[method-assign]
    wiz._set_step(2)
    wiz._skip_current()
    assert called["finish"] == 1
    # 跳过隐私页 → 强制 select_local
    assert wiz._privacy_page.selection == "local"
    assert 2 in wiz._skipped_steps
    wiz._datasource_page.cleanup_thread()
    wiz.close()


def _is_visible_to_parent(widget: QWidget) -> bool:  # type: ignore[no-untyped-def]
    """检查控件是否对其父级可见 (不被显式隐藏)。

    ``isVisible()`` 在父窗口未 show 时恒返回 False, 不适合单元测试。
    ``isVisibleTo(parent)`` 仅检查显式 ``setVisible(False)`` 状态。
    """
    parent = widget.parent()
    if parent is None:
        return widget.isVisible()
    return widget.isVisibleTo(parent)


@pytest.mark.unit
def test_wizard_button_visibility_step0(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 0: 上一步隐藏, 跳过隐藏, 底部下一步隐藏 (用页面内开始按钮)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._update_button_visibility()
    assert not _is_visible_to_parent(wiz._back_btn)
    assert not _is_visible_to_parent(wiz._skip_btn)
    assert not _is_visible_to_parent(wiz._next_btn)
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_button_visibility_step1(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 1: 上一步可见, 跳过可见, 下一步可见 (文案"下一步")。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page.start_probe = MagicMock()  # type: ignore[method-assign]
    wiz._set_step(1)
    assert _is_visible_to_parent(wiz._back_btn)
    assert _is_visible_to_parent(wiz._skip_btn)
    assert _is_visible_to_parent(wiz._next_btn)
    assert "下一步" in wiz._next_btn.text()
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_wizard_button_visibility_step2(qtbot) -> None:  # type: ignore[no-untyped-def]
    """step 2: 上一步可见, 跳过可见, 完成按钮可见 (文案"完成")。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page.start_probe = MagicMock()  # type: ignore[method-assign]
    wiz._set_step(2)
    assert _is_visible_to_parent(wiz._back_btn)
    assert _is_visible_to_parent(wiz._skip_btn)
    assert _is_visible_to_parent(wiz._next_btn)
    assert "完成" in wiz._next_btn.text()
    wiz._datasource_page.cleanup_thread()
    wiz.close()


# ---------------------------------------------------------------------------
# 隐私偏好选择
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_privacy_page_default_local(qtbot) -> None:  # type: ignore[no-untyped-def]
    """隐私页初始: 默认选中本地优先。"""
    from silo.ui.dialogs.wizard import _PrivacyPage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _PrivacyPage(palette=pal)
    qtbot.addWidget(page)
    assert page.selection == "local"
    assert page._local_opt.selected is True
    assert page._cloud_opt.selected is False
    page.deleteLater()


@pytest.mark.unit
def test_privacy_page_select_local(qtbot) -> None:  # type: ignore[no-untyped-def]
    """select_local() → 本地优先选中, 云端取消。"""
    from silo.ui.dialogs.wizard import _PrivacyPage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _PrivacyPage(palette=pal)
    qtbot.addWidget(page)
    page.select_local()
    assert page.selection == "local"
    assert page._local_opt.selected is True
    assert page._cloud_opt.selected is False
    page.deleteLater()


@pytest.mark.unit
def test_privacy_page_select_cloud_confirmed(qtbot) -> None:  # type: ignore[no-untyped-def]
    """select_cloud() 用户确认 → selection=cloud。"""
    from silo.ui.dialogs.wizard import _PrivacyPage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _PrivacyPage(palette=pal)
    qtbot.addWidget(page)
    # mock _show_cloud_warning 返回 True (用户确认)
    page._show_cloud_warning = MagicMock(return_value=True)  # type: ignore[method-assign]
    result = page.select_cloud()
    assert result is True
    assert page.selection == "cloud"
    assert page._cloud_opt.selected is True
    assert page._local_opt.selected is False
    page.deleteLater()


@pytest.mark.unit
def test_privacy_page_select_cloud_cancelled(qtbot) -> None:  # type: ignore[no-untyped-def]
    """select_cloud() 用户取消 → 回退到本地优先。"""
    from silo.ui.dialogs.wizard import _PrivacyPage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _PrivacyPage(palette=pal)
    qtbot.addWidget(page)
    page._show_cloud_warning = MagicMock(return_value=False)  # type: ignore[method-assign]
    result = page.select_cloud()
    assert result is False
    assert page.selection == "local"
    assert page._local_opt.selected is True
    assert page._cloud_opt.selected is False
    page.deleteLater()


# ---------------------------------------------------------------------------
# build_settings
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_settings_local_default(qtbot) -> None:  # type: ignore[no-untyped-def]
    """默认 (本地优先 + 无数据源 + 无 Ollama) → provider=none, 无 datasources。"""
    from silo.core.config import SiloSettings
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    # 全部跳过
    wiz._skipped_steps = {0, 1, 2}
    wiz._privacy_page.select_local()
    base = SiloSettings()
    new = wiz.build_settings(base)
    assert new.first_run is False
    assert str(new.llm.provider) == "none"
    assert new.llm.cloud_confirmed is False
    assert len(new.datasources) == 0
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_build_settings_with_wechat(qtbot) -> None:  # type: ignore[no-untyped-def]
    """微信已配置 + 未跳过 → datasources 含 wechat。"""
    from silo.core.config import SiloSettings
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    # 模拟微信已配置
    wiz._datasource_page._wechat_configured = True
    wiz._datasource_page._ollama_running = False
    wiz._skipped_steps = set()  # 未跳过
    wiz._privacy_page.select_local()
    base = SiloSettings()
    new = wiz.build_settings(base)
    assert any(ds.backend == "wechat" for ds in new.datasources)
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_build_settings_with_ollama(qtbot) -> None:  # type: ignore[no-untyped-def]
    """Ollama 运行中 + 本地优先 → provider=ollama。"""
    from silo.core.config import SiloSettings
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page._wechat_configured = False
    wiz._datasource_page._ollama_running = True
    wiz._skipped_steps = set()
    wiz._privacy_page.select_local()
    base = SiloSettings()
    new = wiz.build_settings(base)
    assert str(new.llm.provider) == "ollama"
    assert new.llm.cloud_confirmed is False
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_build_settings_cloud_confirmed(qtbot) -> None:  # type: ignore[no-untyped-def]
    """选择云端增强 → provider=deepseek, cloud_confirmed=True。"""
    from silo.core.config import SiloSettings
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page._wechat_configured = False
    wiz._datasource_page._ollama_running = False
    wiz._skipped_steps = set()
    # 直接设置 selection=cloud (绕过弹窗)
    wiz._privacy_page._selection = "cloud"
    base = SiloSettings()
    new = wiz.build_settings(base)
    assert str(new.llm.provider) == "deepseek"
    assert new.llm.cloud_confirmed is True
    wiz._datasource_page.cleanup_thread()
    wiz.close()


@pytest.mark.unit
def test_build_settings_skipped_datasource(qtbot) -> None:  # type: ignore[no-untyped-def]
    """数据源页跳过 (1 in skipped) → 即使 wechat_configured=True 也不加。"""
    from silo.core.config import SiloSettings
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz._datasource_page._wechat_configured = True
    wiz._datasource_page._ollama_running = False
    wiz._skipped_steps = {1}  # 跳过数据源
    wiz._privacy_page.select_local()
    base = SiloSettings()
    new = wiz.build_settings(base)
    assert len(new.datasources) == 0
    wiz._datasource_page.cleanup_thread()
    wiz.close()


# ---------------------------------------------------------------------------
# 后台检测线程
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_probe_thread_runs(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_ProbeThread 可启动并发出 finished_signal (mock 检测函数)。"""
    from silo.ui.dialogs.wizard import _ProbeThread

    thread = _ProbeThread()
    # mock discover + check_ollama_running
    mock_inst = MagicMock()
    mock_inst.found = True
    with (
        patch(
            "silo.datasources.wechat.discovery.discover", return_value=mock_inst
        ),
        patch(
            "silo.ui.dialogs.llm_diagnostics.check_ollama_running",
            return_value=(True, "running"),
        ),
    ):
        with qtbot.waitSignal(thread.finished_signal, timeout=3000) as blocker:
            thread.start()
    result = blocker.args[0]
    assert result["wechat"] is True
    assert result["ollama"] is True
    thread.wait(2000)


@pytest.mark.unit
def test_probe_thread_failure_safe(qtbot) -> None:  # type: ignore[no-untyped-def]
    """检测函数抛异常 → finished_signal 仍发出 (wechat/ollama=False)。"""
    from silo.ui.dialogs.wizard import _ProbeThread

    thread = _ProbeThread()
    with (
        patch(
            "silo.datasources.wechat.discovery.discover",
            side_effect=RuntimeError("boom"),
        ),
        patch(
            "silo.ui.dialogs.llm_diagnostics.check_ollama_running",
            side_effect=RuntimeError("boom"),
        ),
    ):
        with qtbot.waitSignal(thread.finished_signal, timeout=3000) as blocker:
            thread.start()
    result = blocker.args[0]
    assert result["wechat"] is False
    assert result["ollama"] is False
    thread.wait(2000)


@pytest.mark.unit
def test_datasource_page_probe_updates_status(qtbot) -> None:  # type: ignore[no-untyped-def]
    """数据源页 start_probe → 检测完成 → 卡片状态更新。"""
    from silo.ui.dialogs.wizard import _DataSourcePage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _DataSourcePage(palette=pal)
    qtbot.addWidget(page)
    # mock _ProbeThread: 立即 emit 结果
    mock_thread = MagicMock()
    mock_thread.isRunning.return_value = False

    def _fake_start() -> None:
        # 模拟线程完成后发出信号
        page._on_probe_finished({"wechat": True, "ollama": False})

    mock_thread.start.side_effect = _fake_start
    with patch("silo.ui.dialogs.wizard._ProbeThread", return_value=mock_thread):
        page.start_probe()
    # 验证状态更新
    assert page.wechat_configured is True
    assert page.ollama_running is False
    assert page._wechat_card.status == "ok"
    assert page._ollama_card.status == "fail"
    page.cleanup_thread()
    page.deleteLater()


# ---------------------------------------------------------------------------
# 欢迎页入场动效
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_welcome_page_play_entrance(qtbot) -> None:  # type: ignore[no-untyped-def]
    """play_entrance 不崩, 持有动画引用。"""
    from silo.ui.dialogs.wizard import _WelcomePage
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    page = _WelcomePage(palette=pal)
    qtbot.addWidget(page)
    page.show()
    qtbot.wait(50)
    page.play_entrance()
    # 应持有动画引用 (避免 GC)
    assert len(page._anim_refs) >= 4
    # 等动画启动
    qtbot.wait(100)
    page.deleteLater()


@pytest.mark.unit
def test_wizard_show_plays_entrance(qtbot) -> None:  # type: ignore[no-untyped-def]
    """向导显示后 50ms 触发 play_entrance (不崩)。"""
    from silo.ui.dialogs.wizard import OnboardingWizard

    wiz = OnboardingWizard(parent=None)
    qtbot.addWidget(wiz)
    wiz.show()
    qtbot.wait(150)  # 等 50ms 定时器 + 动画启动
    # 欢迎页应持有动画引用
    assert len(wiz._welcome_page._anim_refs) >= 4
    wiz._datasource_page.cleanup_thread()
    wiz.close()


# ---------------------------------------------------------------------------
# 品牌图标
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_brand_icon_renders(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_BrandIcon 可渲染 brand.svg (pixmap 非空)。"""
    from silo.ui.dialogs.wizard import _BrandIcon
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    icon = _BrandIcon(size=64, palette=pal)
    qtbot.addWidget(icon)
    pix = icon.pixmap()
    assert pix is not None
    assert not pix.isNull()
    icon.deleteLater()


# ---------------------------------------------------------------------------
# 完成对话框
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_complete_dialog_instantiation(qtbot) -> None:  # type: ignore[no-untyped-def]
    """_CompleteDialog 可实例化, 含"开始使用"按钮。"""
    from silo.ui.dialogs.wizard import _CompleteDialog
    from silo.ui.themes.manager import get_palette

    pal = get_palette("midnight")
    dlg = _CompleteDialog(palette=pal)
    qtbot.addWidget(dlg)
    assert "完成" in dlg.windowTitle()
    dlg.deleteLater()
