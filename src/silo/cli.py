"""思路 Silo 命令行接口。

集中所有子命令的定义与分发,使 ``__main__.py`` 保持精简。
"""

from __future__ import annotations

import argparse

from silo import __version__


def build_parser() -> argparse.ArgumentParser:
    """构建顶层 CLI 解析器。

    Returns:
        配置好的 :class:`argparse.ArgumentParser`。
    """
    parser = argparse.ArgumentParser(
        prog="silo",
        description="思路 Silo — 本地优先的智能事务助手",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  silo              正常启动 (UI + 调度器)\n"
            "  silo --headless   仅后台, 无 UI\n"
            "  silo init         一键初始化向导\n"
            "  silo status       查看当前状态\n"
            "  silo --version    打印版本\n"
        ),
    )

    # 全局参数
    parser.add_argument(
        "--version",
        action="version",
        version=f"思路 Silo {__version__} (AGPL-3.0-or-later)",
    )
    parser.add_argument("--headless", action="store_true", help="无界面模式 (仅调度器)")
    parser.add_argument("--once", action="store_true", help="只跑一次刷新就退出")
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="指定配置文件路径 (默认: %%APPDATA%%/silo/config.toml)",
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="count",
        default=0,
        help="增加日志详细度 (-v INFO, -vv DEBUG)",
    )
    parser.add_argument(
        "--log-file",
        type=str,
        default=None,
        help="日志文件路径 (默认: %%APPDATA%%/silo/logs/silo.log)",
    )

    # 子命令
    sub = parser.add_subparsers(dest="cmd", metavar="<command>")

    # init —— 一键初始化向导
    sub.add_parser("init", help="首次运行: 启动初始化向导")

    # status —— 查看运行状态
    sub.add_parser("status", help="查看当前数据源、LLM、调度器状态")

    # refresh —— 触发运行中实例刷新
    sub.add_parser("refresh", help="触发运行中的 Silo 实例立即刷新")

    # doctor —— 环境诊断
    sub.add_parser("doctor", help="诊断环境与依赖是否满足运行条件")

    # test —— 跑测试 (开发用)
    p_test = sub.add_parser("test", help="运行测试套件")
    p_test.add_argument("--quick", action="store_true", help="跳过慢测试")
    p_test.add_argument("--llm", action="store_true", help="包含 LLM 测试 (需后端)")

    # data —— 数据管理
    p_data = sub.add_parser("data", help="数据管理")
    p_data_sub = p_data.add_subparsers(dest="data_cmd", required=False)
    p_data_sub.add_parser("clear-cache", help="清除解密缓存")
    p_data_sub.add_parser("export", help="导出应用数据 (JSON, 脱敏)")
    p_imp = p_data_sub.add_parser("import", help="从 JSON 导入数据 (合并模式)")
    p_imp.add_argument("file", help="要导入的 JSON 文件路径")
    p_reset = p_data_sub.add_parser("reset", help="重置应用数据 (危险! 自动备份后删除)")
    p_reset.add_argument("--yes", "-y", action="store_true", help="跳过交互式确认 (用于脚本)")
    p_reset.add_argument("--no-backup", action="store_true", help="跳过自动备份 (默认会备份)")

    # config —— 配置管理 (脚本/自动化友好)
    p_cfg = sub.add_parser("config", help="配置管理")
    p_cfg_sub = p_cfg.add_subparsers(dest="config_cmd", required=False)
    p_cfg_get = p_cfg_sub.add_parser("get", help="读取配置项")
    p_cfg_get.add_argument("key", help="点分隔路径 (如 llm.provider)")
    p_cfg_set = p_cfg_sub.add_parser("set", help="写入配置项")
    p_cfg_set.add_argument("key", help="点分隔路径")
    p_cfg_set.add_argument("value", help="新值 (自动按类型转换)")
    p_cfg_sub.add_parser("list", help="列出所有配置项")
    p_cfg_sub.add_parser("path", help="打印配置文件路径")

    # upgrade —— 检查并应用更新
    sub.add_parser("upgrade", help="检查并应用应用更新")
    sub.add_parser("stop", help="向运行中的实例发送退出命令")

    return parser


def dispatch(args: argparse.Namespace) -> int:
    """根据解析结果分发到对应 handler。

    Args:
        args: 已解析的命令行参数。

    Returns:
        进程退出码 (0 表示成功)。
    """
    # 子命令优先
    cmd: str | None = getattr(args, "cmd", None)
    if cmd == "init":
        from silo.cli_handlers import cmd_init

        return cmd_init(args)
    if cmd == "status":
        from silo.cli_handlers import cmd_status

        return cmd_status(args)
    if cmd == "refresh":
        from silo.cli_handlers import cmd_refresh

        return cmd_refresh(args)
    if cmd == "doctor":
        from silo.cli_handlers import cmd_doctor

        return cmd_doctor(args)
    if cmd == "test":
        from silo.cli_handlers import cmd_test

        return cmd_test(args)
    if cmd == "data":
        from silo.cli_handlers import cmd_data

        return cmd_data(args)
    if cmd == "config":
        from silo.cli_handlers import cmd_config

        return cmd_config(args)
    if cmd == "upgrade":
        from silo.cli_handlers import cmd_upgrade

        return cmd_upgrade(args)
    if cmd == "stop":
        from silo.cli_handlers import cmd_stop

        return cmd_stop(args)

    # 默认: 正常启动
    from silo.cli_handlers import cmd_run

    return cmd_run(args)


def _format_help_example() -> str:  # pragma: no cover
    """供测试引用的内部示例字符串。"""
    return f"silo v{__version__}"


__all__: list[str] = ["build_parser", "dispatch"]
