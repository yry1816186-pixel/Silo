"""``silo companion`` — 微信 ↔ Silo 联动启动管理。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.ui.i18n import tr


def cmd_companion(args: argparse.Namespace) -> int:
    """``silo companion <status|install|uninstall|on|off>`` — 微信↔Silo 联动管理。"""
    from silo.platform import companion

    sub = getattr(args, "companion_cmd", None)
    if sub is None:
        print(tr("用法: silo companion {status|install|uninstall|on|off}"), file=sys.stderr)
        return 1

    if sub == "status":
        st = companion.companion_status()
        print("=" * 44)
        print(tr(" 微信 ↔ Silo 联动状态"))
        print("=" * 44)
        print(tr("微信运行中:    {status}").format(status=tr("是") if st["wechat_running"] else tr("否")))
        print(tr("微信路径:      {path}").format(path=st["wechat_exe"] or tr("(未发现)")))
        print(tr("Silo 自启已装: {status}").format(status=tr("是") if st["silo_autostart_installed"] else tr("否")))
        print(tr("退出监控运行:  {status}").format(status=tr("是") if st["exit_monitor_running"] else tr("否")))
        from silo.core.config import load_settings

        cfg = load_settings().wechat_companion
        print()
        print(tr("Silo 启动带起微信:     {status}").format(status=tr("开") if cfg.launch_wechat_with_silo else tr("关")))
        print(tr("微信启动带起 Silo:     {status}").format(status=tr("开") if cfg.launch_silo_with_wechat else tr("关")))
        print(tr("微信退出同步退出 Silo: {status}").format(status=tr("开") if cfg.quit_silo_when_wechat_exits else tr("关")))
        print(tr("Silo 退出同步关微信:   {status}").format(status=tr("开") if cfg.close_wechat_with_silo else tr("关")))
        return 0

    if sub in {"on", "off"}:
        from silo.core.config import load_settings, save_settings

        settings = load_settings()
        settings.wechat_companion.launch_wechat_with_silo = sub == "on"
        save_settings(settings)
        verb = tr("开启") if sub == "on" else tr("关闭")
        print(tr("✓ 已{verb} '启动 Silo 时带起微信'").format(verb=verb))
        return 0

    if sub == "install":
        ok = companion.install_silo_follows_wechat()
        msg = tr("✓ 已安装联动") if ok else tr("✗ 安装失败 (仅 Windows 支持)")
        print(
            msg,
            file=sys.stderr if not ok else sys.stdout,
        )
        return 0 if ok else 1

    if sub == "uninstall":
        ok = companion.uninstall_silo_follows_wechat()
        print(tr("✓ 已卸载联动") if ok else tr("✗ 卸载失败"))
        return 0 if ok else 1

    print(tr("未知子命令: {sub}").format(sub=sub), file=sys.stderr)
    return 1
