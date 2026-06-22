"""批量工具栏主题色回归测试。

锁住的行为: 批量操作工具栏用**当前主题色** (非硬编码 midnight),
保证 light/warm/nord 等主题下批量栏颜色不与界面其他部分冲突。

背景: list_renderer._make_batch_bar 原硬编码 get_palette('midnight'),
在 light 主题下批量栏仍是深色 accent, 与浅色界面格格不入。
"""
from __future__ import annotations

import time

import pytest

from silo.core.models import Priority, Todo, TodoStatus
from silo.ui.themes.manager import LIGHT, LIGHT_WARM, MIDNIGHT, NORD, Palette, get_palette
from silo.ui.widgets.todo_card import TodoCard


def _make_todo(**kwargs):
    defaults = dict(
        id=1, fingerprint="fp_test", title="测试待办", status=TodoStatus.OPEN,
        priority=Priority.HIGH, created_at=time.time(),
    )
    defaults.update(kwargs)
    return Todo(**defaults)


@pytest.mark.ui
def test_batch_bar_uses_current_theme_palette(qapp):
    """批量工具栏的颜色应来自当前主题 (render_todos 缓存的 palette),
    而非硬编码 midnight。"""
    from PySide6.QtWidgets import QStackedWidget, QWidget, QVBoxLayout, QScrollArea

    from silo.ui.list_renderer import ListRenderer, RenderCallbacks, RenderContext
    from silo.ui.widgets.common import ToastHost
    from unittest.mock import MagicMock

    # 用 LIGHT 主题 (与 midnight 差异最大, 容易暴露硬编码 bug)
    light_palette = LIGHT

    stack = QStackedWidget()
    # 模拟 main_window._build_list_view 的结构 (含 content_layout 属性)
    for _ in range(3):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        scroll.content_layout = content_layout  # type: ignore[attr-defined]
        stack.addWidget(scroll)
    stack.setCurrentIndex(0)

    renderer = ListRenderer(
        stack=stack, toast_host=MagicMock(spec=ToastHost),
        todo_action=MagicMock(), file_action=MagicMock(),
        batch_action=MagicMock(),
    )

    # 用 LIGHT 主题 render
    repo = MagicMock()
    repo.list_todos.return_value = []
    ctx = RenderContext(
        repo=repo, palette=light_palette, wechat_offline=False,
        search_text="", sort_order="priority", priority_filter="all",
    )
    cb = RenderCallbacks(
        on_clear_filters=lambda: None, on_refresh_clicked=lambda: None,
        on_launch_wechat=lambda: None, on_open_quick_add=lambda: None,
    )
    renderer.render_todos(ctx, cb)

    # 缓存的 palette 应是 LIGHT, 不是 midnight
    assert renderer._last_palette is light_palette, (
        "_last_palette 应缓存 render_todos 传入的 palette"
    )

    # 模拟选中 → 触发 _make_batch_bar
    renderer._selected_ids = {1, 2}
    bar = renderer._make_batch_bar()
    try:
        # bar 的 styleSheet 应包含 LIGHT 主题的 accent 色
        style = bar.styleSheet()
        assert light_palette.accent in style, (
            f"批量栏应用 LIGHT 主题 accent ({light_palette.accent}), "
            f"实际 styleSheet: {style}"
        )
        # 不应包含 midnight 的 accent (除非两主题巧合相同)
        midnight = get_palette("midnight")
        if midnight.accent != light_palette.accent:
            assert midnight.accent not in style, (
                f"批量栏不应硬编码 midnight accent ({midnight.accent})"
            )
    finally:
        bar.deleteLater()


@pytest.mark.ui
def test_batch_bar_palette_changes_with_theme(qapp):
    """切换主题后, 新建的批量栏用新主题色。"""
    from PySide6.QtWidgets import QStackedWidget, QWidget, QVBoxLayout, QScrollArea

    from silo.ui.list_renderer import ListRenderer, RenderCallbacks, RenderContext
    from silo.ui.widgets.common import ToastHost
    from unittest.mock import MagicMock

    stack = QStackedWidget()
    for _ in range(3):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        scroll.content_layout = content_layout  # type: ignore[attr-defined]
        stack.addWidget(scroll)
    stack.setCurrentIndex(0)

    renderer = ListRenderer(
        stack=stack, toast_host=MagicMock(spec=ToastHost),
        todo_action=MagicMock(), file_action=MagicMock(),
        batch_action=MagicMock(),
    )
    repo = MagicMock()
    repo.list_todos.return_value = []
    cb = RenderCallbacks(
        on_clear_filters=lambda: None, on_refresh_clicked=lambda: None,
        on_launch_wechat=lambda: None, on_open_quick_add=lambda: None,
    )

    # 先用 NORD 主题 render
    ctx_nord = RenderContext(
        repo=repo, palette=NORD, wechat_offline=False,
        search_text="", sort_order="priority", priority_filter="all",
    )
    renderer.render_todos(ctx_nord, cb)
    renderer._selected_ids = {1}
    bar_nord = renderer._make_batch_bar()

    # 再用 LIGHT_WARM 主题 render
    ctx_warm = RenderContext(
        repo=repo, palette=LIGHT_WARM, wechat_offline=False,
        search_text="", sort_order="priority", priority_filter="all",
    )
    renderer.render_todos(ctx_warm, cb)
    renderer._selected_ids = {1}
    bar_warm = renderer._make_batch_bar()

    try:
        # 两个 bar 的 accent 色应不同 (NORD vs LIGHT_WARM)
        nord_accent = NORD.accent
        warm_accent = LIGHT_WARM.accent
        if nord_accent != warm_accent:
            assert nord_accent in bar_nord.styleSheet()
            assert warm_accent in bar_warm.styleSheet()
    finally:
        bar_nord.deleteLater()
        bar_warm.deleteLater()
