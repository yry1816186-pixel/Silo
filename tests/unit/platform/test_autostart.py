"""``silo.platform.autostart`` 测试。"""

from __future__ import annotations

import sys

import pytest

from silo.platform import autostart


@pytest.mark.unit
def test_is_supported() -> None:
    """is_supported 返回 bool。"""
    assert isinstance(autostart.is_supported(), bool)
    # 在 Windows 上应为 True
    if sys.platform == "win32":
        assert autostart.is_supported() is True


@pytest.mark.windows
@pytest.mark.unit
def test_install_uninstall_cycle() -> None:
    """安装 -> 检测 -> 卸载 -> 检测 (仅 Windows)。"""
    if not autostart.is_supported():
        pytest.skip("仅 Windows")

    # 确保干净状态
    autostart.uninstall()
    assert autostart.is_installed() is False

    # 安装
    assert autostart.install() is True
    assert autostart.is_installed() is True

    # 重复安装不报错
    assert autostart.install() is True

    # 卸载
    assert autostart.uninstall() is True
    assert autostart.is_installed() is False

    # 重复卸载返回 False (本来就没有)
    assert autostart.uninstall() is False


@pytest.mark.unit
def test_status_structure() -> None:
    """status 返回正确结构。"""
    s = autostart.status()
    assert "supported" in s
    assert "installed" in s
    assert "platform" in s
    assert isinstance(s["supported"], bool)
    assert isinstance(s["installed"], bool)


@pytest.mark.unit
def test_aliases_exist() -> None:
    """兼容性别名存在。"""
    assert autostart.install_autostart is autostart.install
    assert autostart.uninstall_autostart is autostart.uninstall


@pytest.mark.unit
def test_method_enum() -> None:
    """AutostartMethod 枚举值齐全。"""
    values = {m.value for m in autostart.AutostartMethod}
    assert "registry" in values
    assert "schtasks" in values
