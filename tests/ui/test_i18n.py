"""v4.0.0 i18n 基础设施测试。"""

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
def test_tr_returns_source_for_zh(qapp) -> None:
    """zh-CN 基准下 tr() 原样返回源字符串。"""
    from silo.ui.i18n import tr

    assert tr("待办") == "待办"
    assert tr("刷新") == "刷新"


@pytest.mark.unit
def test_install_zh_is_noop(qapp) -> None:
    """zh-CN 不需要 translator, install_translator 返回 False 但不报错。"""
    from silo.ui.i18n import install_translator

    assert install_translator(qapp, "zh-CN") is False
    assert install_translator(qapp, "zh") is False
    assert install_translator(qapp, "") is False


@pytest.mark.unit
def test_install_missing_qm_falls_back(qapp) -> None:
    """无对应 .qm 文件时安全回退 (返回 False, 不抛异常)。"""
    from silo.ui.i18n import install_translator

    # 一种尚未翻译的语言 (无 .qm)
    assert install_translator(qapp, "xx-XX") is False
    # tr 仍返回源字符串
    from silo.ui.i18n import tr

    assert tr("待办") == "待办"


@pytest.mark.unit
def test_supported_languages_includes_zh(qapp) -> None:
    """supported_languages 至少含 zh-CN 基准。"""
    from silo.ui.i18n import supported_languages

    langs = supported_languages()
    assert "zh-CN" in langs


@pytest.mark.unit
def test_reload_translator(qapp) -> None:
    """reload_translator 不崩 (zh-CN 路径)。"""
    from silo.ui.i18n import current_language, reload_translator

    reload_translator(qapp, "zh-CN")
    assert current_language() == "zh-CN"
