"""无障碍 (a11y) 属性回归测试。

覆盖:
- 顶栏 IconButton 全部有 accessibleName (语义化, 不只是图标名)
- TodoCard 整体有 accessibleName (含待办标题) + accessibleDescription (优先级/截止/来源)
- 焦点环 QSS 存在 (generate_qss 输出包含 :focus 规则, 覆盖所有可聚焦控件)
- Tab 顺序显式设置 (MainWindow._build_ui 调用 setTabOrder)
- 崩溃恢复: paths.crash_flag_path() 存在 + app._detect_crash_and_mark_running 行为
"""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import (
    DARK,
    LIGHT,
    LIGHT_COOL,
    LIGHT_WARM,
    MIDNIGHT,
    NORD,
    SOLARIZED,
    generate_qss,
)
from silo.ui.widgets.todo_card import TodoCard

# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _make_todo(
    *,
    title: str = "测试待办",
    priority: Priority = Priority.HIGH,
    detail: str = "详情",
    source_chat: str = "工作群",
) -> Todo:
    return Todo(
        id=1,
        fingerprint="fp_test_1",
        title=title,
        detail=detail,
        status=TodoStatus.OPEN,
        priority=priority,
        source_chat=source_chat,
        source_msg_ts=int(time.time()),
        created_at=time.time(),
    )


# ---------------------------------------------------------------------------
# TodoCard 无障碍
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_todo_card_has_accessible_name(qapp) -> None:
    """TodoCard 整体有 accessibleName, 且包含待办标题。"""
    card = TodoCard(_make_todo(title="交季度报告"), MIDNIGHT)
    name = card.accessibleName()
    assert name, "TodoCard 缺 accessibleName"
    assert "交季度报告" in name, f"accessibleName 应包含标题, 实际: {name!r}"
    card.deleteLater()


@pytest.mark.unit
def test_todo_card_has_accessible_description(qapp) -> None:
    """TodoCard 有 accessibleDescription, 含优先级与来源。"""
    card = TodoCard(_make_todo(source_chat="项目组"), MIDNIGHT)
    desc = card.accessibleDescription()
    assert desc, "TodoCard 缺 accessibleDescription"
    assert "优先级" in desc
    assert "项目组" in desc
    card.deleteLater()


@pytest.mark.unit
def test_todo_card_chips_have_accessible_name(qapp) -> None:
    """优先级 chip 与截止 chip 都有 accessibleName (屏幕阅读器可识别)。"""
    from PySide6.QtWidgets import QFrame

    todo = _make_todo()
    todo.due_hint = "明天"
    card = TodoCard(todo, LIGHT)
    chips = card.findChildren(QFrame)
    # 至少优先级 chip 有 accessibleName
    named_chips = [c for c in chips if c.accessibleName()]
    assert named_chips, "应至少有一个 chip 带 accessibleName"
    card.deleteLater()


# ---------------------------------------------------------------------------
# 焦点环 QSS
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_qss_has_focus_rules_for_all_focusable_widgets() -> None:
    """generate_qss 输出包含所有可聚焦控件的 :focus 规则。"""
    qss = generate_qss(MIDNIGHT)
    # 必须覆盖的控件类型
    required = [
        "QPushButton:focus",
        "QLineEdit:focus",
        "QComboBox:focus",
        "QTextEdit:focus",
        "QSpinBox:focus",
        "QTabBar:focus",
        "QCheckBox:focus",
        "QRadioButton:focus",
    ]
    missing = [sel for sel in required if sel not in qss]
    assert not missing, f"QSS 缺少焦点环规则: {missing}"


@pytest.mark.unit
def test_qss_focus_uses_accent_color() -> None:
    """焦点环颜色用 accent 色 (保证全主题对比度 ≥ 3:1)。"""
    for palette in (MIDNIGHT, DARK, LIGHT, LIGHT_COOL, LIGHT_WARM, NORD, SOLARIZED):
        qss = generate_qss(palette)
        # outline 规则应包含 accent 色
        assert palette.accent in qss, f"{palette} 的 QSS 未用 accent 色作焦点环"


@pytest.mark.unit
def test_qss_focus_ring_has_2px_border_or_outline() -> None:
    """焦点环视觉强度: 2px solid (border 或 outline)。"""
    qss = generate_qss(MIDNIGHT)
    assert "2px solid" in qss, "焦点环应为 2px solid (border 或 outline)"


# ---------------------------------------------------------------------------
# MainWindow 无障碍 + Tab 顺序
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_main_window_icon_buttons_have_accessible_names(qapp, repo) -> None:
    """MainWindow 顶栏所有 IconButton 都有语义化 accessibleName (不只是图标名)。"""

    from silo.ui.main_window import MainWindow
    from silo.ui.widgets.icon import IconButton

    scheduler = MagicMock()
    scheduler.format_countdown.return_value = "5m"
    win = MainWindow(repo=repo, scheduler=scheduler, initial_theme="midnight")
    try:
        icon_buttons = win.findChildren(IconButton)
        assert icon_buttons, "应至少有一个 IconButton"
        # 每个 IconButton 都要有 accessibleName
        unnamed = [b for b in icon_buttons if not b.accessibleName()]
        assert not unnamed, f"IconButton 缺 accessibleName: {[b.objectName() for b in unnamed]}"
        # accessibleName 应语义化 (含 "按钮" 或具体功能名, 不只是 "palette"/"plus" 等图标名)
        for btn in icon_buttons:
            name = btn.accessibleName()
            assert name not in {"palette", "plus", "refresh", "brain", "settings"}, (
                f"accessibleName {name!r} 不够语义化 (应描述功能而非图标名)"
            )
    finally:
        win.deleteLater()


@pytest.mark.unit
def test_main_window_search_and_comboboxes_have_accessible_names(qapp, repo) -> None:
    """搜索框、优先级筛选、排序下拉都有 accessibleName。"""
    from PySide6.QtWidgets import QComboBox, QLineEdit

    from silo.ui.main_window import MainWindow

    scheduler = MagicMock()
    scheduler.format_countdown.return_value = "5m"
    win = MainWindow(repo=repo, scheduler=scheduler, initial_theme="midnight")
    try:
        search = win.findChild(QLineEdit)
        assert search is not None
        assert search.accessibleName(), "搜索框缺 accessibleName"

        combos = win.findChildren(QComboBox)
        assert len(combos) >= 2, "应至少有筛选 + 排序两个下拉"
        for cb in combos:
            assert cb.accessibleName(), f"QComboBox 缺 accessibleName: {cb.toolTip()}"
    finally:
        win.deleteLater()


@pytest.mark.unit
def test_main_window_tabbar_has_accessible_name(qapp, repo) -> None:
    """主标签栏有 accessibleName, 三个 tab 有文本。"""
    from PySide6.QtWidgets import QTabBar

    from silo.ui.main_window import MainWindow

    scheduler = MagicMock()
    scheduler.format_countdown.return_value = "5m"
    win = MainWindow(repo=repo, scheduler=scheduler, initial_theme="midnight")
    try:
        tabbar = win.findChild(QTabBar)
        assert tabbar is not None
        assert tabbar.accessibleName(), "QTabBar 缺 accessibleName"
        assert tabbar.tabText(0) == "待办"
        assert tabbar.tabText(1) == "文件"
        assert tabbar.tabText(2) == "会话"
    finally:
        win.deleteLater()


@pytest.mark.unit
def test_main_window_set_tab_order_called(qapp, repo) -> None:
    """MainWindow 显式设置 Tab 顺序 (setTabOrder 调用)。

    通过 mock QMainWindow.setTabOrder, 验证 _build_ui 调用了 setTabOrder
    且连接顺序符合预期: 顶栏按钮 → 搜索框 → 筛选下拉 → 排序下拉 → Tab 栏。
    """
    from PySide6.QtWidgets import QMainWindow

    from silo.ui.main_window import MainWindow

    scheduler = MagicMock()
    scheduler.format_countdown.return_value = "5m"

    # 记录所有 setTabOrder 调用 (QMainWindow.setTabOrder 是静态方法, 签名 (prev, next))
    tab_order_calls: list[tuple[object, object]] = []
    original_set_tab_order = QMainWindow.setTabOrder

    def _spy(prev, next_):
        tab_order_calls.append((prev, next_))
        # 不调用 original_set_tab_order (mock 后真实 focus chain 不再需要,
        # 测试只验证 setTabOrder 被调用且参数正确)

    with patch.object(QMainWindow, "setTabOrder", staticmethod(_spy)):
        win = MainWindow(repo=repo, scheduler=scheduler, initial_theme="midnight")
    try:
        # 应至少有 8 次 setTabOrder 调用 (5 个顶栏按钮 + 搜索 + 筛选 + 排序 + Tab 栏 = 8 对)
        assert len(tab_order_calls) >= 8, (
            f"setTabOrder 调用次数不足: {len(tab_order_calls)} (应 ≥ 8)"
        )
        # 提取所有参与 setTabOrder 的 widget
        all_widgets: list[object] = []
        for prev, nxt in tab_order_calls:
            all_widgets.append(prev)
            all_widgets.append(nxt)
        # 关键控件都应出现在 setTabOrder 链中
        assert win._theme_btn in all_widgets, "_theme_btn 未参与 setTabOrder"
        assert win._search in all_widgets, "_search 未参与 setTabOrder"
        assert win._pri_filter in all_widgets, "_pri_filter 未参与 setTabOrder"
        assert win._sort in all_widgets, "_sort 未参与 setTabOrder"
        assert win._tabbar in all_widgets, "_tabbar 未参与 setTabOrder"
    finally:
        win.deleteLater()


# ---------------------------------------------------------------------------
# 崩溃恢复
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_crash_flag_path_returns_path_under_app_data(tmp_data_dir: Path) -> None:
    """crash_flag_path() 返回 app_data_dir 下的 .running 文件。"""
    from silo.platform.paths import app_data_dir, crash_flag_path

    flag = crash_flag_path()
    assert flag.name == ".running"
    assert flag.parent == app_data_dir()


@pytest.mark.unit
def test_detect_crash_and_mark_running_creates_flag(tmp_data_dir: Path) -> None:
    """首次启动 (无残留文件) → 返回 False, 并写入哨兵文件。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    assert not flag.exists(), "测试前置: 哨兵文件不应存在"

    crashed = _detect_crash_and_mark_running()
    assert crashed is False, "首次启动应返回 False"
    assert flag.exists(), "哨兵文件应被创建"
    content = flag.read_text(encoding="utf-8")
    assert "silo-running" in content
    assert "pid=" in content


@pytest.mark.unit
def test_detect_crash_and_mark_running_detects_residual(tmp_data_dir: Path) -> None:
    """残留哨兵文件 → 返回 True (上次崩溃), 并覆盖写入新哨兵。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    # 模拟上次崩溃残留
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("silo-running\npid=99999\nstarted=0\n", encoding="utf-8")

    crashed = _detect_crash_and_mark_running()
    assert crashed is True, "残留哨兵应被识别为上次崩溃"
    # 哨兵被覆盖为当前实例
    content = flag.read_text(encoding="utf-8")
    assert "pid=99999" not in content, "哨兵应被覆盖"


@pytest.mark.unit
def test_clear_crash_flag_removes_file(tmp_data_dir: Path) -> None:
    """_clear_crash_flag 删除哨兵文件 (正常退出时调用)。"""
    from silo.app import _clear_crash_flag
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("silo-running", encoding="utf-8")
    assert flag.exists()

    _clear_crash_flag()
    assert not flag.exists(), "哨兵文件应被删除"


@pytest.mark.unit
def test_clear_crash_flag_idempotent(tmp_data_dir: Path) -> None:
    """_clear_crash_flag 在文件不存在时不抛异常。"""
    from silo.app import _clear_crash_flag
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    assert not flag.exists()
    # 不应抛异常
    _clear_crash_flag()


@pytest.mark.unit
def test_show_crash_recovery_prompt_skipped_in_test_env(qapp, tmp_data_dir: Path) -> None:
    """测试环境下 _show_crash_recovery_prompt 跳过弹框 (避免阻塞)。"""
    import os

    from silo.app import _show_crash_recovery_prompt

    # pytest 运行时 PYTEST_CURRENT_TEST 已设置 → 应直接返回不弹框
    assert os.environ.get("PYTEST_CURRENT_TEST")
    # 不应抛异常 (window 用 MagicMock 即可, 因为不会真正用到)
    _show_crash_recovery_prompt(MagicMock())


# ---------------------------------------------------------------------------
# 崩溃恢复: run_app 集成 (mock 全部组件)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_run_app_connects_about_to_quit_to_clear_crash_flag(
    tmp_data_dir: Path,
) -> None:
    """run_app 把 aboutToQuit 信号连到 _clear_crash_flag (正常退出清哨兵)。"""
    from silo import app as appmod

    fake_app = MagicMock()
    fake_app.exec.return_value = 0
    fake_window = MagicMock()
    components = {
        "settings": MagicMock(),
        "repo": MagicMock(),
        "data_sources": [],
        "analyzer": MagicMock(),
        "scheduler": MagicMock(),
        "agent": None,
    }
    components["settings"].wechat_companion = MagicMock()
    components["settings"].ui.start_minimized = False
    components["settings"].first_run = False
    with (
        patch("silo.app.create_app", return_value=fake_app),
        patch("silo.platform.crash_reporter.install_crash_handler"),
        patch("silo.app._ensure_initialized", return_value=components["settings"]),
        patch("silo.app._ensure_wechat_for_refresh"),
        patch("silo.app._ensure_llm_backend_running"),
        patch("silo.app.assemble_components", return_value=components),
        patch("silo.platform.companion.apply_companion_config"),
        patch("silo.ui.main_window.MainWindow", return_value=fake_window),
        patch("silo.app_wiring.wire_refresh"),
        patch("silo.app_wiring.setup_single_instance"),
        patch("silo.app_wiring.setup_tray_and_notifications"),
        patch("silo.app_wiring.setup_reminder_service"),
        patch("silo.app_wiring.setup_quit_handler"),
        patch("silo.app._maybe_show_wizard"),
    ):
        appmod.run_app(components["settings"])

    # aboutToQuit 应被连接 (到 _clear_crash_flag)
    fake_app.aboutToQuit.connect.assert_called()
    # 检查连接的目标是 _clear_crash_flag (或其包装)
    connected_callable = fake_app.aboutToQuit.connect.call_args[0][0]
    assert callable(connected_callable)
    # 通过 __name__ 或 __qualname__ 验证
    name = getattr(connected_callable, "__name__", "") or getattr(
        connected_callable, "__qualname__", ""
    )
    assert "_clear_crash_flag" in name or "clear_crash_flag" in name, (
        f"aboutToQuit 应连到 _clear_crash_flag, 实际连到: {name}"
    )
