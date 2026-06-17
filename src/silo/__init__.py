"""思路 Silo — 本地优先的智能事务助手。

公共 API 速览
-------------

>>> import silo
>>> silo.__version__
'1.0.0a0'

子包结构
--------

- ``silo.core`` — 领域核心(纯逻辑,无 UI 依赖):
  配置、数据模型、SQLite 持久层、重要度评分、反馈学习、事件总线
- ``silo.datasources`` — 可插拔数据源后端(``DataSource`` 抽象):
  内置聊天客户端后端、手动导入后端
- ``silo.llm`` — LLM 抽象层(LiteLLM):
  本地 Ollama、可选云端 provider(DeepSeek/Qwen/GLM/Kimi)、提示词、分析器
- ``silo.scheduler`` — 调度引擎:定时/事件/手动触发,与 Qt 信号槽集成
- ``silo.platform`` — 平台特定:跨平台路径、单实例锁、系统托盘、通知、自启
- ``silo.ui`` — PySide6 界面:主窗口、悬浮窗、卡片、对话框、主题
"""

from __future__ import annotations

__all__ = [
    "__author__",
    "__license__",
    "__title__",
    "__url__",
    "__version__",
]


def _resolve_version() -> str:
    """v4: 版本单一来源 — 优先 importlib.metadata (从 pyproject.toml 读), 兜底字面量。

    避免 pyproject.toml / __init__.py / app.py 三处版本漂移 (原 app.py
    硬编码 "3.0.0" 已陈旧)。
    """
    try:
        from importlib.metadata import PackageNotFoundError, version

        return version("silo-assistant")
    except Exception:  # noqa: BLE001 - 未安装时 (源码直跑) 回退字面量
        return "4.0.0"


__version__ = _resolve_version()
__title__ = "思路 Silo"
__author__ = "思路 Silo Contributors"
__license__ = "AGPL-3.0-or-later"
__url__ = "https://github.com/yry1816186-pixel/Silo"


def _get_version_tuple() -> tuple[int, int, int, str, int]:
    """解析 ``__version__`` 为 (major, minor, patch, pre_type, pre_num)。"""
    import re

    pattern = r"^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$"
    m = re.match(pattern, __version__)
    if m is None:
        msg = f"无效的版本字符串: {__version__!r}"
        raise ValueError(msg)
    major, minor, patch = int(m[1]), int(m[2]), int(m[3])
    pre_type = m[4] or "final"
    pre_num = int(m[5]) if m[5] else 0
    return major, minor, patch, pre_type, pre_num


# 预解析,供其他模块快速判断稳定性
VERSION_INFO = _get_version_tuple()
IS_PRERELEASE = VERSION_INFO[3] != "final"
