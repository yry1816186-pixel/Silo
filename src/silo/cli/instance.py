"""``silo refresh`` / ``silo stop`` — 与运行中实例交互。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.ui.i18n import tr


def cmd_refresh(args: argparse.Namespace) -> int:
    """``silo refresh`` — 触发运行中实例刷新。"""
    from silo.platform.single_instance import send_command

    try:
        send_command("REFRESH")
    except Exception as e:
        print(tr("✗ 无法触发刷新: {error}").format(error=e), file=sys.stderr)
        return 1
    print(tr("✓ 已发送刷新指令到运行中的实例"))
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    """``silo stop`` — 让运行中的实例优雅退出。"""
    from silo.platform.single_instance import send_command

    try:
        send_command("QUIT")
    except Exception as e:
        print(tr("✗ 无法停止: {error}").format(error=e), file=sys.stderr)
        return 1
    print(tr("✓ 已发送退出指令"))
    return 0
