"""i18n 语言热重载测试 (Phase 4)。

覆盖:
- ``MainWindow.retranslate_ui()`` 方法存在且可调用
- 语言切换后窗口标题更新
- LLM prompt 多语言选择 (zh-CN / en-US)
- ``reload_translator`` 切换语言不崩
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.ui


# ---------------------------------------------------------------------------
# 共享 fixture
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def qapp():  # type: ignore[no-untyped-def]
    """提供 QApplication 单例 (offscreen 模式)。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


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
    # 清理: 停止所有定时器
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


# ---------------------------------------------------------------------------
# retranslate_ui 方法测试
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_retranslate_ui_exists(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 方法存在且可调用。"""
    assert hasattr(main_window, "retranslate_ui")
    assert callable(main_window.retranslate_ui)


@pytest.mark.unit
def test_retranslate_ui_updates_window_title(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后窗口标题正确。"""
    main_window.retranslate_ui()
    assert main_window.windowTitle() == "思路 Silo"


@pytest.mark.unit
def test_retranslate_ui_updates_page_title(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后页面标题 (pageTitle) 正确。"""
    main_window.retranslate_ui()
    assert hasattr(main_window, "_page_title")
    assert main_window._page_title.text() == "思路 Silo"


@pytest.mark.unit
def test_retranslate_ui_updates_tab_titles(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后 Tab 标题正确。"""
    main_window.retranslate_ui()
    assert main_window._tabbar.tabText(main_window._TAB_TODO) == "待办"
    assert main_window._tabbar.tabText(main_window._TAB_FILE) == "文件"
    assert main_window._tabbar.tabText(main_window._TAB_SESSION) == "会话"


@pytest.mark.unit
def test_retranslate_ui_preserves_combo_selection(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后筛选/排序下拉框保持当前选中项。"""
    # 设置一个非默认选中项
    main_window._pri_filter.setCurrentIndex(2)  # 中 优先级
    main_window._sort.setCurrentIndex(1)  # 按时间

    pri_data_before = main_window._pri_filter.currentData()
    sort_data_before = main_window._sort.currentData()

    main_window.retranslate_ui()

    # itemData 不变
    assert main_window._pri_filter.currentData() == pri_data_before
    assert main_window._sort.currentData() == sort_data_before


@pytest.mark.unit
def test_retranslate_ui_updates_search_placeholder(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后搜索框 placeholder 正确。"""
    main_window.retranslate_ui()
    assert main_window._search.placeholderText() == "搜索待办标题、内容、来源"


@pytest.mark.unit
def test_retranslate_ui_updates_button_tooltips(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后按钮 tooltip 正确。"""
    main_window.retranslate_ui()
    assert main_window._theme_btn.toolTip() == "切换主题 (Ctrl+T)"
    assert main_window._quick_add_btn.toolTip() == "新增待办"
    assert main_window._refresh_btn.toolTip() == "立即刷新 (Ctrl+R)"
    assert main_window._settings_btn.toolTip() == "设置"


@pytest.mark.unit
def test_retranslate_ui_updates_metric_titles(main_window) -> None:  # type: ignore[no-untyped-def]
    """retranslate_ui 后指标标题正确。"""
    main_window.retranslate_ui()
    assert hasattr(main_window, "_metric_titles")
    # 应该有 5 个指标标题 (待办/逾期/今日/文件/状态)
    assert len(main_window._metric_titles) >= 4
    for key, label in main_window._metric_titles.items():
        # zh-CN 下 tr() 原样返回源文本
        assert label.text() == key


# ---------------------------------------------------------------------------
# 语言切换热重载测试
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_reload_translator_zh_to_en(qapp) -> None:  # type: ignore[no-untyped-def]
    """reload_translator 从 zh-CN 切到 en-US 不崩。"""
    from silo.ui.i18n import current_language, reload_translator

    reload_translator(qapp, "en-US")
    assert current_language() == "en-US"
    # 切回 zh-CN
    reload_translator(qapp, "zh-CN")
    assert current_language() == "zh-CN"


@pytest.mark.unit
def test_on_config_changed_language_switch(main_window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """_on_config_changed 检测到 language 变化时触发热重载。"""
    # 模拟 settings.language 返回新语言
    from silo.core.config import SiloSettings

    mock_settings = SiloSettings()
    mock_settings.language = "en-US"

    def mock_load():  # type: ignore[no-untyped-def]
        return mock_settings

    monkeypatch.setattr("silo.core.config.load_settings", mock_load)

    # 初始语言应该是 zh-CN (或当前语言)
    original_lang = main_window._current_language

    # 触发配置变更事件
    main_window._on_config_changed(source="test")

    # 语言应已更新
    assert main_window._current_language == "en-US"

    # 恢复
    main_window._current_language = original_lang


@pytest.mark.unit
def test_on_config_changed_no_language_change(main_window, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """_on_config_changed 在 language 未变化时不触发热重载。"""
    from silo.core.config import SiloSettings

    mock_settings = SiloSettings()
    mock_settings.language = main_window._current_language

    def mock_load():  # type: ignore[no-untyped-def]
        return mock_settings

    monkeypatch.setattr("silo.core.config.load_settings", mock_load)

    original_lang = main_window._current_language
    main_window._on_config_changed(source="test")
    # 语言应未变化
    assert main_window._current_language == original_lang


# ---------------------------------------------------------------------------
# LLM prompt 多语言测试
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_system_prompt_zh() -> None:
    """中文系统提示词。"""
    from silo.llm.prompts import SYSTEM_PROMPT_ZH, get_system_prompt

    assert get_system_prompt("zh-CN") == SYSTEM_PROMPT_ZH
    assert get_system_prompt("zh") == SYSTEM_PROMPT_ZH
    # 未知语言默认中文
    assert get_system_prompt("fr") == SYSTEM_PROMPT_ZH
    assert get_system_prompt("") == SYSTEM_PROMPT_ZH


@pytest.mark.unit
def test_get_system_prompt_en() -> None:
    """英文系统提示词。"""
    from silo.llm.prompts import SYSTEM_PROMPT_EN, get_system_prompt

    assert get_system_prompt("en") == SYSTEM_PROMPT_EN
    assert get_system_prompt("en-US") == SYSTEM_PROMPT_EN


@pytest.mark.unit
def test_build_user_prompt_zh() -> None:
    """中文用户提示词包含中文标记。"""
    from silo.datasources.base import ChatWindow, MessageType, RawMessage
    from silo.llm.prompts import build_user_prompt

    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=1_700_000_000,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="你好",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    prompt_zh = build_user_prompt(win, language="zh-CN")
    assert "会话" in prompt_zh
    assert "私聊" in prompt_zh


@pytest.mark.unit
def test_build_user_prompt_en() -> None:
    """英文用户提示词包含英文标记。"""
    from silo.datasources.base import ChatWindow, MessageType, RawMessage
    from silo.llm.prompts import build_user_prompt

    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=1_700_000_000,
            chat_id="c1",
            chat_display="John",
            sender_id="s1",
            sender_display="Jane",
            msg_type=MessageType.TEXT,
            text="hello",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="John", is_group=False, messages=msgs)
    prompt_en = build_user_prompt(win, language="en-US")
    assert "Chat" in prompt_en
    assert "private" in prompt_en
    assert "会话" not in prompt_en


@pytest.mark.unit
def test_build_batch_user_prompt_zh() -> None:
    """中文批量用户提示词包含中文标记。"""
    from silo.datasources.base import ChatWindow
    from silo.llm.prompts import build_batch_user_prompt

    wins = [
        ChatWindow(chat_id="c1", chat_display="张三", is_group=False),
        ChatWindow(chat_id="g1", chat_display="工作群", is_group=True),
    ]
    prompt_zh = build_batch_user_prompt(wins, language="zh-CN")
    assert "会话" in prompt_zh
    assert "群聊" in prompt_zh


@pytest.mark.unit
def test_build_batch_user_prompt_en() -> None:
    """英文批量用户提示词包含英文标记。"""
    from silo.datasources.base import ChatWindow
    from silo.llm.prompts import build_batch_user_prompt

    wins = [
        ChatWindow(chat_id="c1", chat_display="John", is_group=False),
        ChatWindow(chat_id="g1", chat_display="Work", is_group=True),
    ]
    prompt_en = build_batch_user_prompt(wins, language="en-US")
    assert "Chat" in prompt_en
    assert "group" in prompt_en
    assert "会话" not in prompt_en


@pytest.mark.unit
def test_agent_system_prompt_multilingual() -> None:
    """Agent 系统提示词支持多语言。"""
    from silo.agent.prompts import (
        AGENT_SYSTEM_PROMPT_EN,
        AGENT_SYSTEM_PROMPT_ZH,
        get_agent_system_prompt,
    )

    assert get_agent_system_prompt("zh-CN") == AGENT_SYSTEM_PROMPT_ZH
    assert get_agent_system_prompt("en-US") == AGENT_SYSTEM_PROMPT_EN
    assert get_agent_system_prompt("en") == AGENT_SYSTEM_PROMPT_EN
    # 未知语言默认中文
    assert get_agent_system_prompt("fr") == AGENT_SYSTEM_PROMPT_ZH
    # 中英文提示词不同
    assert AGENT_SYSTEM_PROMPT_ZH != AGENT_SYSTEM_PROMPT_EN


# ---------------------------------------------------------------------------
# 日期/相对时间本地化测试
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_format_relative_uses_tr(qapp) -> None:  # type: ignore[no-untyped-def]
    """format_relative 用 tr() 包裹文案 (zh-CN 下原样返回)。"""
    from silo.ui.widgets.fmt import format_relative

    now = 1000000.0
    assert format_relative(now - 30, now=now) == "刚刚"
    assert "5 分钟前" in format_relative(now - 300, now=now)
    assert "2 小时前" in format_relative(now - 7200, now=now)


@pytest.mark.unit
def test_format_countdown_uses_tr(qapp) -> None:  # type: ignore[no-untyped-def]
    """format_countdown 用 tr() 包裹文案 (zh-CN 下原样返回)。"""
    from silo.ui.widgets.fmt import format_countdown

    now = 1000000.0
    assert "已逾期 5 分钟" in format_countdown(now - 300, now=now)
    assert "还剩 30 分钟" in format_countdown(now + 1800, now=now)
