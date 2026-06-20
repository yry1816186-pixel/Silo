"""v4.0.0 命令面板 (⌘K) 测试。"""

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
def test_fuzzy_score_exact() -> None:
    """fuzzy_score 精确匹配最高分。"""
    from silo.ui.dialogs.command_palette import fuzzy_score

    assert fuzzy_score("刷新", "刷新") > fuzzy_score("刷新", "立即刷新")
    assert fuzzy_score("刷新", "立即刷新") > 0
    assert fuzzy_score("refresh", "refresh") > fuzzy_score("ref", "refresh")


@pytest.mark.unit
def test_fuzzy_score_no_match() -> None:
    """无公共字符返回 -1。"""
    from silo.ui.dialogs.command_palette import fuzzy_score

    assert fuzzy_score("xyz", "刷新") == -1
    assert fuzzy_score("", "") == 1  # 空查询视为匹配


@pytest.mark.unit
def test_fuzzy_score_subsequence() -> None:
    """子序列匹配 (非连续) 仍得分, 连续得分更高。"""
    from silo.ui.dialogs.command_palette import fuzzy_score

    # "rsh" 是 "refresh" 的子序列
    assert fuzzy_score("rsh", "refresh") >= 0
    # "ref" 连续前缀 > "rsh" 非连续
    assert fuzzy_score("ref", "refresh") > fuzzy_score("rsh", "refresh")


@pytest.mark.unit
def test_command_palette_construction_and_filter(qapp) -> None:
    """命令面板可构造, 搜索过滤生效。"""
    from PySide6.QtWidgets import QWidget

    from silo.ui.dialogs.command_palette import CommandAction, CommandPalette
    from silo.ui.themes.manager import LIGHT_WARM

    fired: list[str] = []

    def _do_refresh() -> None:
        fired.append("refresh")

    def _do_settings() -> None:
        fired.append("settings")

    actions = [
        CommandAction(id="refresh", title="立即刷新", group="操作", run=_do_refresh),
        CommandAction(id="settings", title="打开设置", group="操作", run=_do_settings),
        CommandAction(id="goto-todos", title="待办", group="导航", run=lambda: None),
    ]
    parent = QWidget()
    dlg = CommandPalette(parent, actions, palette=LIGHT_WARM)
    # 初始: 全部 3 条
    assert len(dlg._filtered) == 3

    # 模拟搜索 "刷新" → 只剩 refresh
    dlg._search.setText("刷新")
    assert len(dlg._filtered) == 1
    assert dlg._filtered[0].id == "refresh"

    # 搜索 "设置" → 只剩 settings
    dlg._search.setText("设置")
    assert dlg._filtered[0].id == "settings"


@pytest.mark.unit
def test_command_palette_keyword_search(qapp) -> None:
    """keywords 字段也参与搜索。"""
    from PySide6.QtWidgets import QWidget

    from silo.ui.dialogs.command_palette import CommandAction, CommandPalette
    from silo.ui.themes.manager import LIGHT_WARM

    actions = [
        CommandAction(
            id="refresh",
            title="立即刷新",
            keywords=("refresh", "重新拉取"),
            run=lambda: None,
        ),
    ]
    parent = QWidget()
    dlg = CommandPalette(parent, actions, palette=LIGHT_WARM)
    # 英文关键词也能命中
    dlg._search.setText("refresh")
    assert len(dlg._filtered) == 1


class _StubTabBar:
    def setCurrentIndex(self, _idx: int) -> None:  # noqa: N802  — 对齐 Qt API
        ...


class _StubSearch:
    def setFocus(self) -> None:  # noqa: N802  — 对齐 Qt API
        ...


class _StubWindow:
    """最小 MainWindow 桩: 提供建 actions 所需的可调用属性与 _tabbar/_search。"""

    def __init__(self) -> None:
        self._TAB_TODO = 0
        self._TAB_FILE = 1
        self._TAB_SESSION = 2
        self._tabbar = _StubTabBar()
        self._search = _StubSearch()

    def _open_quick_add(self) -> None:
        ...

    def _on_refresh_clicked(self) -> None:
        ...

    def _cycle_theme(self) -> None:
        ...

    def _open_settings(self) -> None:
        ...

    def _open_ai_assistant(self) -> None:
        ...


@pytest.mark.unit
def test_build_main_window_actions_returns_unique_ids(qapp) -> None:
    """build_main_window_actions 返回 9 条命令, id 唯一, 分组齐全。"""
    from silo.ui.dialogs.command_palette import build_main_window_actions

    actions = build_main_window_actions(_StubWindow())
    ids = [a.id for a in actions]
    assert len(ids) == 9
    assert len(set(ids)) == 9  # 唯一
    groups = {a.group for a in actions}
    assert groups == {"操作", "导航"}


@pytest.mark.unit
def test_build_main_window_actions_run_callbacks_executable(qapp) -> None:
    """每条命令的 run 回调可被调用不抛异常 (接线无断链)。"""
    from silo.ui.dialogs.command_palette import build_main_window_actions

    actions = build_main_window_actions(_StubWindow())
    for a in actions:
        a.run()  # 不抛即通过
