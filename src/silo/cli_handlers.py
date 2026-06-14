"""CLI 子命令 handler。"""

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
    if args.headless:
        from silo.app import run_headless

        return run_headless()
    from silo.app import run_app

    return run_app()


def cmd_init(args: argparse.Namespace) -> int:
    """``silo init`` — 首次运行初始化向导。"""
    _print_banner()
    print("\n[骨架] 初始化向导将在 Phase 5 完善。当前可手动编辑配置:", file=sys.stderr)
    from silo.platform.paths import config_path

    print(f"  {config_path()}", file=sys.stderr)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """``silo status`` — 查看 Silo 当前状态。"""
    from silo.platform.paths import app_data_dir, db_path

    print("=" * 40)
    print(" 思路 Silo 状态")
    print("=" * 40)
    print(f"版本:        {__version__}")
    print(f"数据目录:    {app_data_dir()}")
    print(f"数据库:      {db_path()}")

    try:
        from silo.core.repository import Repository

        repo = Repository(db_path())
        refresh_count = repo.get_state("refresh_count", 0)
        last_success = repo.get_state("last_success_ts", 0)
        last_error = repo.get_state("last_error", "")
        from silo.core.models import TodoStatus

        todos = repo.list_todos(status=(TodoStatus.OPEN,))
        files = repo.list_pending_files()
        repo.close()

        from datetime import datetime

        last_str = (
            datetime.fromtimestamp(last_success).strftime("%Y-%m-%d %H:%M:%S")
            if last_success
            else "(从未)"
        )
        print(f"刷新次数:    {refresh_count}")
        print(f"上次成功:    {last_str}")
        print(f"待办:        {len(todos)} open")
        print(f"待处理文件:  {len(files)}")
        if last_error:
            print(f"上次错误:    {last_error[:80]}")
    except Exception:
        print("(数据库未初始化)")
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

    issues: list[str] = []
    print(f"Python:      {sys.version.split()[0]}")

    from silo.core.config import load_settings

    try:
        settings = load_settings()
        print("配置文件:    已加载")
        print(f"LLM:         {settings.llm.provider.value}")
        print(f"数据源:      {len(settings.datasources)} 个")
        warns = settings.validate_runtime()
        issues.extend(warns)
    except Exception as e:
        issues.append(f"配置加载失败: {e}")

    try:
        from silo.datasources.registry import load_builtin_backends, registry

        load_builtin_backends()
        print(f"已注册后端:  {', '.join(registry.all().keys())}")
    except Exception as e:
        issues.append(f"后端注册失败: {e}")

    try:
        from silo.datasources.wechat.rust_bridge import backend_health

        health = backend_health()
        status_str = "已安装" if health.get("installed") else "未安装"
        print(f"Rust 后端:   {status_str} ({health.get('platform')})")
        if not health.get("installed"):
            issues.append("Rust 解密后端未安装")
    except Exception as e:
        issues.append(f"Rust 后端检查失败: {e}")

    try:
        import litellm  # noqa: F401

        print("LiteLLM:     已安装")
    except ImportError:
        issues.append("litellm 未安装")

    try:
        import PySide6

        print(f"PySide6:     已安装 ({PySide6.__version__})")
    except ImportError:
        issues.append("PySide6 未安装")

    if issues:
        print("\n⚠️ 发现问题:")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        return 1
    print("\n✓ 一切就绪")
    return 0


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


def cmd_data(args: argparse.Namespace) -> int:
    """``silo data <subcommand>`` — 数据管理。"""
    sub = getattr(args, "data_cmd", None)
    if sub is None:
        print("用法: silo data {clear-cache|export|reset}", file=sys.stderr)
        return 1

    from silo.platform.paths import cache_dir, db_path

    if sub == "clear-cache":
        import shutil

        cache = cache_dir()
        if cache.exists():
            shutil.rmtree(cache)
            cache.mkdir()
            print(f"✓ 已清除缓存: {cache}")
        return 0
    if sub == "export":
        print(f"[骨架] 导出功能待实现。数据库位置: {db_path()}", file=sys.stderr)
        return 0
    if sub == "reset":
        db = db_path()
        if db.exists():
            db.unlink()
            print(f"✓ 已重置数据库: {db}")
        return 0
    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1


__all__: list[str] = [
    "cmd_data",
    "cmd_doctor",
    "cmd_init",
    "cmd_refresh",
    "cmd_run",
    "cmd_status",
    "cmd_test",
]
