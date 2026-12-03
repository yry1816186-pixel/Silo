"""Qt 资源 (图标、字体、插图、翻译)。

v4.0.0 重做: 直接打包真实文件 (SVG / TTF / TS), 通过
:func:`resource_path` 解析路径, 兼容开发态与 PyInstaller 冻结态。

资源树::

    ui/resources/
        icons/*.svg          # Lucide 单色描边图标, 运行时按 palette 着色
        fonts/*.ttf          # Inter (Latin) + HarmonyOS Sans SC (CJK)
        illustrations/*.svg  # 双色调空状态插图
        i18n/*.ts, *.qm      # Qt 翻译源/编译文件

设计原则:
- 不用 .qrc / RCC: 避免 PyInstaller 重打包与 Qt rcc 工具链耦合
- 单一入口 :func:`resource_path`: 所有资源查找的唯一门面
- 缺失资源 fail-loud (抛 FileNotFoundError), 不静默回退到 emoji
"""

from __future__ import annotations

import sys
from functools import lru_cache
from importlib import resources as importlib_resources
from pathlib import Path

__all__ = ["resource_path", "resource_text", "RESOURCES_ROOT", "ICONS_DIR"]


def _package_root() -> Path:
    """定位 ``ui/resources`` 目录, 兼容源码与冻结 (PyInstaller) 环境。

    优先级:
    1. ``sys._MEIPASS`` (PyInstaller 解包目录) 下的相对路径
    2. ``importlib.resources`` 解析 (开发态 / wheel 安装态)
    """
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        # PyInstaller: 资源被打包到 _MEIPASS/src/silo/ui/resources
        candidate = Path(meipass) / "src" / "silo" / "ui" / "resources"
        if candidate.is_dir():
            return candidate
        # 部分打包配置会把 src layout 压平
        candidate = Path(meipass) / "silo" / "ui" / "resources"
        if candidate.is_dir():
            return candidate
    # 开发态: 通过 importlib 定位本包
    return Path(str(importlib_resources.files(__name__)))


RESOURCES_ROOT: Path = _package_root()
ICONS_DIR: Path = RESOURCES_ROOT / "icons"
FONTS_DIR: Path = RESOURCES_ROOT / "fonts"
ILLUSTRATIONS_DIR: Path = RESOURCES_ROOT / "illustrations"
I18N_DIR: Path = RESOURCES_ROOT / "i18n"


def resource_path(*parts: str) -> Path:
    """解析资源文件的绝对路径。

    Args:
        *parts: 相对于 ``ui/resources`` 的路径片段, 如 ``("icons", "refresh.svg")``

    Returns:
        绝对路径。若文件不存在则抛 :class:`FileNotFoundError`
        (fail-loud, 避免 UI 静默回退到 emoji)。
    """
    path = RESOURCES_ROOT.joinpath(*parts)
    if not path.exists():
        raise FileNotFoundError(
            f"资源文件不存在: {path} (parts={parts!r}). "
            f"运行 scripts/fetch_icons.py 拉取图标, 或检查打包配置。"
        )
    return path


@lru_cache(maxsize=128)
def resource_text(*parts: str) -> str:
    """读取资源文本内容 (带缓存)。用于 SVG 图标的 XML 读取。"""
    return resource_path(*parts).read_text(encoding="utf-8")
