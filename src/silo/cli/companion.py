"""``silo companion`` — 微信 ↔ Silo 联动启动管理。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys


def cmd_companion(args: argparse.Namespace) -> int:
    """``silo companion <status|install|uninstall|on|off>`` — 微信↔Silo 联动管理。"""
    from silo.platform import companion

    sub = getattr(args, "companion_cmd", None)
    if sub is None:
        print("用法: silo companion {status|install|uninstall|on|off}", file=sys.stderr)
        return 1

    if sub == "status":
        st = companion.companion_status()
        print("=" * 44)
        print(" 微信 ↔ Silo 联动状态")
        print("=" * 44)
        print(f"微信运行中:    {'是' if st['wechat_running'] else '否'}")
        print(f"微信路径:      {st['wechat_exe'] or '(未发现)'}")
        print(f"Silo 自启已装: {'是' if st['silo_autostart_installed'] else '否'}")
        print(f"退出监控运行:  {'是' if st['exit_monitor_running'] else '否'}")
        from silo.core.config import load_settings

        cfg = load_settings().wechat_companion
        print()
        print(f"Silo 启动带起微信:     {'开' if cfg.launch_wechat_with_silo else '关'}")
        print(f"微信启动带起 Silo:     {'开' if cfg.launch_silo_with_wechat else '关'}")
        print(f"微信退出同步退出 Silo: {'开' if cfg.quit_silo_when_wechat_exits else '关'}")
        print(f"Silo 退出同步关微信:   {'开' if cfg.close_wechat_with_silo else '关'}")
        return 0

    if sub in {"on", "off"}:
        from silo.core.config import load_settings, save_settings

        settings = load_settings()
        settings.wechat_companion.launch_wechat_with_silo = sub == "on"
        save_settings(settings)
        verb = "开启" if sub == "on" else "关闭"
        print(f"✓ 已{verb} '启动 Silo 时带起微信'")
        return 0

    if sub == "install":
        ok = companion.install_silo_follows_wechat()
        print(
            "✓ 已安装联动" if ok else "✗ 安装失败 (仅 Windows 支持)",
            file=sys.stderr if not ok else sys.stdout,
        )
        return 0 if ok else 1

    if sub == "uninstall":
        ok = companion.uninstall_silo_follows_wechat()
        print("✓ 已卸载联动" if ok else "✗ 卸载失败")
        return 0 if ok else 1

    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1
