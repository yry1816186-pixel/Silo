"""国际化 (i18n) 基础设施 (v4.0.0)。

修复: 项目早有 ``SiloSettings.language`` 字段 (zh-CN / en-US) 但全 UI 零 ``tr()``
调用, 改语言无效果。本模块提供:

- :func:`tr`: ``QCoreApplication.translate`` 的短别名, 统一翻译上下文 "Silo"
- :func:`install_translator`: 启动时按 ``settings.language`` 装载 ``.qm``
- :func:`reload_translator`: 设置变更时热切换语言

约定:
- 源代码用中文硬编码 (zh-CN 是基准源语言), 经 ``tr("Silo", "中文")`` 包裹后,
  en-US locale 下从 ``i18n/silo_en_US.qm`` 取译文; zh-CN 下原样返回
- ``.ts`` (XML 源) 由 ``scripts/update_translations.py`` 用 pyside6-lupdate 生成,
  ``.qm`` (编译产物) 由 pyside6-lrelease 编译; 二进制 ``.qm`` 提交仓库 (避免运行时依赖 lrelease)
- 翻译缺失不报错 (Qt 回退到源字符串), 保证增量补全不阻塞功能

线程安全: translator 装卸必须在主线程 (QCoreApplication 限制)。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QLocale, QTranslator

from silo.ui.resources import I18N_DIR

if TYPE_CHECKING:
    # Phase 3: install/removeTranslator 定义在 QCoreApplication, 放宽类型避免
    # create_app (返回 QCoreApplication 子类 QApplication) 与本模块类型冲突。
    from PySide6.QtCore import QCoreApplication as _App

log = logging.getLogger(__name__)

__all__ = ["current_language", "install_translator", "reload_translator", "tr"]

# 翻译上下文名 (所有 tr() 调用的第一参数, 对应 .ts/.qm 文件名前缀)
_CONTEXT = "Silo"

# 已装的 translator 实例 (持有引用避免 GC, 装新语言前移除旧的)
_active_translator: QTranslator | None = None
_active_language: str = "zh-CN"


def tr(source_text: str, *, disambiguation: str = "", n: int = -1) -> str:
    """翻译快捷方式。

    用法::

        from silo.ui.i18n import tr
        label.setText(tr("待办"))

    Args:
        source_text: 源字符串 (中文, 即 zh-CN 基准)
        disambiguation: 消歧上下文 (同源文本在不同位置含义不同时)
        n: 复数计数 (-1 表示单数)

    Returns:
        当前 locale 下的译文; 缺失则原样返回 source_text。
    """
    return QCoreApplication.translate(_CONTEXT, source_text, disambiguation, n)


def _qm_path(language: str) -> object:
    """返回 ``i18n/silo_<lang>.qm`` 的 Path; 不存在返回 None。"""
    # zh-CN 是基准源语言, 不需要 .qm
    if language in ("zh-CN", "zh_CN", "zh", ""):
        return None
    qm = I18N_DIR / f"silo_{language}.qm"
    return qm if qm.exists() else None


def install_translator(app: _App, language: str) -> bool:
    """启动时装载翻译。

    Args:
        app: :class:`QApplication`
        language: BCP-47 语言标签 (zh-CN / en-US)

    Returns:
        是否成功装载非基准翻译 (zh-CN 或缺失 .qm 返回 False, 但不影响功能)。
    """
    global _active_translator, _active_language
    _active_language = language

    qm = _qm_path(language)
    if qm is None:
        log.debug("语言 %s 为基准或无翻译文件, 跳过 translator", language)
        return False

    translator = QTranslator(app)
    if translator.load(str(qm), str(I18N_DIR)):
        app.installTranslator(translator)
        _active_translator = translator
        log.info("已装载翻译: %s (%s)", language, qm.name)
        return True
    log.warning("翻译文件加载失败: %s", qm)
    return False


def reload_translator(app: _App, language: str) -> bool:
    """切换语言: 卸载旧 translator, 装载新的。

    注意: Qt 不支持运行时热刷新已显示控件的文本 (需要重新 ``setText(tr(...))``)。
    本函数只切换 translator; 调用方负责触发 UI 重绘 (如重建主窗口)。
    """
    global _active_translator
    if _active_translator is not None:
        app.removeTranslator(_active_translator)
        _active_translator = None
    return install_translator(app, language)


def current_language() -> str:
    """当前生效的语言标签。"""
    return _active_language


def supported_languages() -> list[str]:
    """支持的语言列表 (基准 + 所有已打包 .qm 对应的语言)。"""
    langs = ["zh-CN"]
    try:
        for qm in I18N_DIR.glob("silo_*.qm"):
            stem = qm.stem  # silo_en_US
            lang = stem.split("_", 1)[1].replace("_", "-")
            langs.append(lang)
    except OSError:
        pass
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for lg in langs:
        if lg not in seen:
            seen.add(lg)
            out.append(lg)
    return out


def locale_for(language: str) -> QLocale:
    """语言标签 -> QLocale。"""
    return QLocale(language.replace("-", "_"))
