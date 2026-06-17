"""``silo test`` — 运行测试套件 (开发用)。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys


def cmd_test(args: argparse.Namespace) -> int:
    """``silo test`` — 运行测试套件 (开发用)。"""
    import subprocess

    cmd_list = [sys.executable, "-m", "pytest"]
    if getattr(args, "quick", False):
        cmd_list.extend(["-m", "not slow"])
    if not getattr(args, "llm", False):
        cmd_list.extend(["-m", "not llm"])
    print(f"运行: {' '.join(cmd_list)}")
    return subprocess.call(cmd_list)
