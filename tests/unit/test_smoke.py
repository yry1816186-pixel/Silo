"""思路 Silo — 导入冒烟测试。

验证所有公开模块可以无错导入, 且版本元数据一致。
这是 Phase 0 的"骨架完整性"验收测试。
"""

from __future__ import annotations

import importlib

import pytest


def test_version_constants() -> None:
    """版本相关常量存在且类型正确。"""
    import silo

    assert isinstance(silo.__version__, str)
    assert isinstance(silo.__title__, str)
    assert isinstance(silo.__license__, str)
    # 版本字符串符合 semver-ish
    assert silo.__version__[0].isdigit()
    assert "." in silo.__version__


def test_version_info() -> None:
    """``VERSION_INFO`` 正确解析。"""
    import silo

    assert isinstance(silo.VERSION_INFO, tuple)
    assert len(silo.VERSION_INFO) == 5
    major, minor, patch, pre_type, _ = silo.VERSION_INFO
    assert isinstance(major, int)
    assert isinstance(minor, int)
    assert isinstance(patch, int)
    assert pre_type in {"final", "a", "b", "rc"}
    assert isinstance(silo.IS_PRERELEASE, bool)


@pytest.mark.unit
@pytest.mark.parametrize(
    "module",
    [
        "silo",
        "silo.cli",
        "silo.cli_handlers",
        # platform 层
        "silo.platform",
        "silo.platform.paths",
        "silo.platform.single_instance",
        # 各子包 __init__
        "silo.core",
        "silo.datasources",
        "silo.datasources.base",
        "silo.datasources.registry",
        "silo.datasources.wechat",
        "silo.datasources.manual",
        "silo.llm",
        "silo.scheduler",
        "silo.ui",
        "silo.ui.widgets",
        "silo.ui.dialogs",
        "silo.ui.themes",
    ],
)
def test_module_importable(module: str) -> None:
    """每个公开模块都能成功导入。"""
    m = importlib.import_module(module)
    assert m is not None


@pytest.mark.unit
def test_cli_parser_built() -> None:
    """CLI 解析器能成功构建, 且 ``--version`` 选项存在。"""
    from silo.cli import build_parser

    parser = build_parser()
    # --help/--version 是 argparse 内置
    assert any(a.option_strings == ["--version"] for a in parser._actions)


@pytest.mark.unit
def test_app_name_constant() -> None:
    """``APP_NAME`` 常量一致。"""
    from silo.platform.paths import APP_NAME

    assert APP_NAME == "silo"
