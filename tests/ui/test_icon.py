"""v4.0.0 图标系统测试。"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.mark.unit
def test_icon_names_includes_essentials() -> None:
    """白名单包含所有用到的关键图标。"""
    from silo.ui.widgets.icon import icon_names

    names = icon_names()
    essential = {
        "refresh",
        "settings",
        "search",
        "brand",
        "list-checks",
        "paperclip",
        "message-square",
        "clock",
        "alert-triangle",
        "command",
    }
    missing = essential - names
    assert not missing, f"缺图标: {missing}"


@pytest.mark.unit
def test_recolor_svg_replaces_placeholders() -> None:
    """recolor_svg 正确替换 currentColor / __ACCENT__ / __SUB__。"""
    from silo.ui.widgets.icon import recolor_svg

    svg = '<g stroke="currentColor" fill="__ACCENT__" stop="__SUB__"/>'
    out = recolor_svg(svg, color="#FF0000", accent="#00FF00", sub="#0000FF")
    assert "#FF0000" in out
    assert "#00FF00" in out
    assert "#0000FF" in out
    assert "currentColor" not in out
    assert "__ACCENT__" not in out
    assert "__SUB__" not in out
    # 不传色则保留占位
    out2 = recolor_svg(svg)
    assert "currentColor" in out2


@pytest.mark.unit
def test_render_icon_pixmap(qapp) -> None:
    """render_icon_pixmap 生成非空 QPixmap, 且主题色正确注入。"""
    from PySide6.QtGui import QPixmap

    from silo.ui.themes.manager import LIGHT_WARM, MIDNIGHT
    from silo.ui.widgets.icon import render_icon_pixmap

    for p in (LIGHT_WARM, MIDNIGHT):
        pix = render_icon_pixmap("refresh", color=p.accent, size=24, palette=p)
        assert isinstance(pix, QPixmap)
        assert not pix.isNull(), f"{p.bg} 主题渲染失败"


@pytest.mark.unit
def test_render_icon_missing_raises() -> None:
    """缺失图标 fail-loud (FileNotFoundError)。"""
    from silo.ui.widgets.icon import render_icon_pixmap

    with pytest.raises(FileNotFoundError):
        render_icon_pixmap("does-not-exist-xyz", color="#000", size=16)


@pytest.mark.unit
def test_render_illustration_colored(qapp) -> None:
    """插图 SVG 按 palette 注入主色。"""
    from silo.ui.themes.manager import LIGHT_WARM
    from silo.ui.widgets.icon import render_illustration_svg

    for name in ("empty-todos", "empty-files", "empty-sessions", "empty-general"):
        svg = render_illustration_svg(name, palette=LIGHT_WARM)
        assert LIGHT_WARM.accent in svg, f"{name} 未注入主色"
        assert "__ACCENT__" not in svg


@pytest.mark.unit
def test_icon_label_and_button(qapp) -> None:
    """IconLabel / IconButton 可构造, 重着色不崩。"""
    from silo.ui.themes.manager import LIGHT_WARM, MIDNIGHT
    from silo.ui.widgets.icon import IconButton, IconLabel

    lbl = IconLabel("refresh", size=20, palette=LIGHT_WARM)
    assert lbl.pixmap() is not None
    assert not lbl.pixmap().isNull()
    # 重着色
    lbl.update_color(LIGHT_WARM.accent)
    lbl.update_palette(MIDNIGHT)

    btn = IconButton("settings", size=20, palette=LIGHT_WARM, tooltip="设置")
    assert btn.accessibleName() == "设置"
    btn.update_palette(MIDNIGHT)
    btn.update_color(MIDNIGHT.accent)


@pytest.mark.unit
def test_clear_icon_cache(qapp) -> None:
    """缓存可清空且后续渲染仍正常。"""
    from silo.ui.themes.manager import LIGHT_WARM
    from silo.ui.widgets.icon import clear_icon_cache, render_icon_pixmap

    render_icon_pixmap("brand", color=LIGHT_WARM.text, size=16, palette=LIGHT_WARM)
    clear_icon_cache()
    pix = render_icon_pixmap("brand", color=LIGHT_WARM.text, size=16, palette=LIGHT_WARM)
    assert not pix.isNull()
