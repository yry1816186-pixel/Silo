"""思路 Silo 子命令 handler (占位实现)。

Phase 0 阶段所有 handler 都是骨架,仅打印说明并返回。
后续 Phase 会逐步填充实际逻辑。

每个 handler 签名一致: ``(args: argparse.Namespace) -> int``,
返回进程退出码。
"""

from __future__ import annotations

import argparse
import sys
from typing import TextIO

from silo import IS_PRERELEASE, __version__


def _print_banner(out: TextIO = sys.stdout) -> None:
    """打印应用横幅。"""
    pre = " (预发布)" if IS_PRERELEASE else ""
    print("=" * 56, file=out)
    print(f"  思路 Silo v{__version__}{pre}", file=out)
    print("  本地优先的智能事务助手", file=out)
    print("=" * 56, file=out)


def cmd_run(args: argparse.Namespace) -> int:
    """默认: 正常启动应用 (UI + 调度器)。"""
    _print_banner()
    # Phase 5 将实现真实启动: QApplication + Scheduler
    print(
        "\n[骨架] 完整启动逻辑将在 Phase 4-5 实现。\n"
        "当前可用子命令:\n"
        "  silo init     初始化向导\n"
        "  silo doctor   环境诊断\n"
        "  silo status   查看状态\n",
        file=sys.stderr,
    )
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    """``silo init`` — 首次运行初始化向导。"""
    _print_banner()
    print("\n[骨架] 初始化向导将在 Phase 4 (UI) 实现。", file=sys.stderr)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """``silo status`` — 查看 Silo 当前状态。"""
    from silo.platform.paths import app_data_dir

    print("=" * 40)
    print(" 思路 Silo 状态")
    print("=" * 40)
    print(f"版本:        {__version__}")
    print(f"数据目录:    {app_data_dir()}")
    print("\n[骨架] 完整状态将在 Phase 1-4 逐步填充。")
    return 0


def cmd_refresh(args: argparse.Namespace) -> int:
    """``silo refresh`` — 触发运行中实例刷新。"""
    from silo.platform.single_instance import send_command

    ok = send_command("REFRESH")
    if ok:
        print("✓ 已发送刷新指令到运行中的实例")
        return 0
    print("✗ 没有找到运行中的 Silo 实例", file=sys.stderr)
    return 1


def cmd_doctor(args: argparse.Namespace) -> int:
    """``silo doctor`` — 环境诊断。"""
    _print_banner()
    print("\n🔍 环境诊断\n")
    # Phase 4 将实现完整的依赖检测 (Python/Ollama/数据源/Rust 后端)
    print("[骨架] 诊断逻辑将在 Phase 2-4 实现。")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """``silo test`` — 运行测试套件 (开发用)。"""
    import subprocess

    cmd = [sys.executable, "-m", "pytest"]
    if getattr(args, "quick", False):
        cmd.append("-m")
        cmd.append("not slow")
    if not getattr(args, "llm", False):
        cmd.append("-m")
        cmd.append("not llm")
    print(f"运行: {' '.join(cmd)}")
    return subprocess.call(cmd)


def cmd_data(args: argparse.Namespace) -> int:
    """``silo data <subcommand>`` — 数据管理。"""
    sub = getattr(args, "data_cmd", None)
    if sub is None:
        print("用法: silo data {clear-cache|export|reset}", file=sys.stderr)
        return 1
    print(f"[骨架] silo data {sub} 将在 Phase 4 实现。", file=sys.stderr)
    return 0


__all__: list[str] = [
    "cmd_data",
    "cmd_doctor",
    "cmd_init",
    "cmd_refresh",
    "cmd_run",
    "cmd_status",
    "cmd_test",
]
