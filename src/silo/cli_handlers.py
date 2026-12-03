"""CLI 子命令 handler (向后兼容 shim)。

实际实现已拆分到 :mod:`silo.cli` 包; 本模块仅做 re-export,
保持 ``from silo.cli_handlers import cmd_*`` 的旧调用零改动。
"""

from __future__ import annotations

from silo.cli import (
    _data_export,
    _data_import,
    _data_reset,
    _maybe_auto_configure_ollama,
    _print_banner,
    cmd_companion,
    cmd_config,
    cmd_data,
    cmd_doctor,
    cmd_init,
    cmd_refresh,
    cmd_run,
    cmd_setup,
    cmd_status,
    cmd_stop,
    cmd_test,
    cmd_upgrade,
)

__all__ = [
    "_data_export",
    "_data_import",
    "_data_reset",
    "_maybe_auto_configure_ollama",
    "_print_banner",
    "cmd_companion",
    "cmd_config",
    "cmd_data",
    "cmd_doctor",
    "cmd_init",
    "cmd_refresh",
    "cmd_run",
    "cmd_setup",
    "cmd_status",
    "cmd_stop",
    "cmd_test",
    "cmd_upgrade",
]
