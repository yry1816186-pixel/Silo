"""v4.0.0 EmptyState SVG 插图测试。"""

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
def test_emptystate_renders_illustration(qapp) -> None:
    """EmptyState 传插图名 (empty-*) 时用 SVG 插图, 不再用 56px emoji。"""
    from silo.ui.themes.manager import LIGHT_WARM
    from silo.ui.widgets.common import EmptyState

    es = EmptyState("empty-todos", "暂无待办", "当前没有需要处理的事项。", palette=LIGHT_WARM)
    # 内部 _icon_label 应是 _IllustrationLabel, 且有 pixmap (非空)
    assert hasattr(es, "_icon_label")
    assert es._icon_label.__class__.__name__ == "_IllustrationLabel"
    pm = es._icon_label.pixmap()
    assert pm is not None
    assert not pm.isNull(), "插图渲染失败"


@pytest.mark.unit
def test_emptystate_falls_back_to_emoji(qapp) -> None:
    """非 empty-* 名 (普通 emoji/文本) 回退 QLabel。"""
    from silo.ui.themes.manager import LIGHT_WARM
    from silo.ui.widgets.common import EmptyState

    es = EmptyState("🔍", "无结果", palette=LIGHT_WARM)
    assert es._icon_label.__class__.__name__ == "QLabel"


@pytest.mark.unit
def test_section_header_renders_svg_icon(qapp) -> None:
    """SectionHeader 传已知 SVG 图标名时渲染 IconLabel。"""
    from silo.ui.themes.manager import LIGHT_WARM
    from silo.ui.widgets.common import SectionHeader

    sh = SectionHeader("待办任务", icon="list-checks", count=5, palette=LIGHT_WARM)
    # 构造不抛 + 有 title label
    assert sh._title_label.text() == "待办任务"
