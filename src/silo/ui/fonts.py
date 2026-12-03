"""字体注册 (v4.0.0)。

在 ``create_app()`` 启动时把 ``resources/fonts/`` 下的 ``.ttf`` / ``.otf``
注册到 Qt 字体数据库, 让 ``Tokens.font_family`` 首选的 Inter / HarmonyOS Sans SC
跨机器一致可用 (不依赖系统已装)。

设计:
- 缺失字体不报错 (字体文件未打包时, Qt 回退到系统字体链)
- 每个文件只注册一次 (QFontDatabase.addApplicationFont 幂等)
- 返回成功注册的字体族名列表 (供日志)

字体获取 (未内置二进制, 避免仓库膨胀):
    用户/打包流程可下载 Inter (https://rsms.me/inter) 与 HarmonyOS Sans SC
    放入 ``src/silo/ui/resources/fonts/``, 本模块自动注册。
"""

from __future__ import annotations

import logging

from silo.ui.resources import FONTS_DIR

log = logging.getLogger(__name__)

__all__ = ["register_bundled_fonts"]


def register_bundled_fonts() -> list[str]:
    """注册 ``resources/fonts/`` 下所有 ttf/otf 字体。

    Returns:
        成功注册的字体族名 (family) 列表。无字体文件时返回空列表 (不报错)。
    """
    # PySide6 6.5+ 用 QFontDatabase.addApplicationFont (静态方法)
    from PySide6.QtGui import QFontDatabase

    registered: list[str] = []
    try:
        font_files = sorted(FONTS_DIR.glob("*.ttf")) + sorted(FONTS_DIR.glob("*.otf"))
    except OSError:
        return registered

    if not font_files:
        log.debug("resources/fonts/ 无字体文件, 使用系统字体回退链")
        return registered

    for fp in font_files:
        try:
            font_id = QFontDatabase.addApplicationFont(str(fp))
            if font_id < 0:
                log.warning("字体注册失败: %s", fp.name)
                continue
            families = QFontDatabase.applicationFontFamilies(font_id)
            registered.extend(families)
            log.info("已注册字体: %s -> %s", fp.name, families)
        except Exception:
            log.debug("字体注册异常: %s", fp.name, exc_info=True)

    if registered:
        log.info("字体注册完成: %d 个族 %s", len(registered), sorted(set(registered)))
    return registered
