"""平台特定模块 (跨平台抽象)。

- :mod:`paths` — 跨平台路径解析 (唯一路径来源)
- :mod:`single_instance` — 单实例锁 + IPC 命令通道
- :mod:`autostart` — 开机自启 (Phase 4)
- :mod:`tray` — 系统托盘 (Phase 5)
- :mod:`notifications` — 原生通知 (Phase 5)
"""

from __future__ import annotations

from silo.platform.paths import (
    APP_NAME,
    DEFAULT_SINGLE_INSTANCE_PORT,
    app_data_dir,
    cache_dir,
    config_path,
    db_path,
    logs_dir,
    rust_backend_dir,
    rust_backend_path,
    secrets_dir,
)
from silo.platform.single_instance import (
    SingleInstance,
    SingleInstanceError,
    is_running,
    send_command,
)

__all__ = [
    "APP_NAME",
    "DEFAULT_SINGLE_INSTANCE_PORT",
    "SingleInstance",
    "SingleInstanceError",
    "app_data_dir",
    "cache_dir",
    "config_path",
    "db_path",
    "is_running",
    "logs_dir",
    "rust_backend_dir",
    "rust_backend_path",
    "secrets_dir",
    "send_command",
]
