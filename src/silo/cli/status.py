"""``silo status`` — 查看当前运行状态。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse

from silo import __version__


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
        last_warning = repo.get_state("last_warning", "")
        from silo.core.models import TodoStatus

        todos_open = repo.count_todos(status=TodoStatus.OPEN)
        files_pending = repo.count_pending_files()
        repo.close()

        from datetime import datetime

        last_str = (
            datetime.fromtimestamp(last_success).strftime("%Y-%m-%d %H:%M:%S")
            if last_success
            else "(从未)"
        )
        print(f"刷新次数:    {refresh_count}")
        print(f"上次成功:    {last_str}")
        print(f"待办:        {todos_open} open")
        print(f"待处理文件:  {files_pending}")
        if last_error:
            if "目标进程未运行, 跳过" in str(last_error):
                print(f"数据源提示:  {str(last_error)[:80]}")
            else:
                print(f"上次错误:    {str(last_error)[:80]}")
        elif last_warning:
            print(f"数据源提示:  {str(last_warning)[:80]}")
    except Exception:
        print("(数据库未初始化)")
    return 0
