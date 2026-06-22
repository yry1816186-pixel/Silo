"""``silo`` (无子命令) — 正常启动应用 (UI + 调度器)。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse

from silo.cli._common import _print_banner
from silo.ui.i18n import tr


def cmd_run(args: argparse.Namespace) -> int:
    """默认: 正常启动应用 (UI + 调度器)。"""
    _print_banner()
    if args.headless:
        from silo.app import run_headless

        return run_headless()

    # 单实例检查: 已有实例在跑 → 发 SHOW 让它的窗口显示, 本进程退出
    # (修复"双击启动看不到窗口": 第二个实例不再静默启动第二个隐藏窗口)
    try:
        from silo.core.config import load_settings
        from silo.platform.single_instance import is_running, send_command

        port = load_settings().single_instance_port
        if is_running(port):
            print(tr("✓ 检测到已有实例运行, 激活其窗口..."))
            try:
                send_command("SHOW", port=port)
                print(tr("✓ 已激活现有窗口"))
            except Exception:
                # SHOW 可能不在白名单/旧版本不支持, 不阻断
                pass
            return 0
    except Exception:
        pass  # 单实例检测失败不阻断启动

    from silo.app import run_app

    return run_app()
