"""``silo upgrade`` — 检查并应用更新。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner
from silo.ui.i18n import tr


def cmd_upgrade(args: argparse.Namespace) -> int:
    """``silo upgrade`` — 检查并应用应用更新。"""
    _print_banner()
    print(tr("\n🔄 检查更新..."))
    try:
        from silo.platform.updater import apply_update, check_for_updates

        result = check_for_updates()
        if result.error:
            print(tr("✗ {error}").format(error=result.error), file=sys.stderr)
            return 1
        if not result.available or result.latest is None:
            print(tr("✓ 已是最新版本"))
            return 0
        info = result.latest
        print(tr("发现新版本: {version}").format(version=info.version))
        print(tr("  发布时间: {time}").format(time=info.released_at))
        print(tr("  更新说明: {notes}").format(notes=info.notes[:200]))
        ans = input(tr("立即下载并安装? [y/N] ")).strip().lower()
        if ans in {"y", "yes"}:
            path = apply_update(info)
            print(tr("✓ 更新已下载: {path}").format(path=path))
            return 0
        print(tr("已取消"))
        return 0
    except ImportError:
        print(tr("⚠ 更新器依赖缺失, 请前往 Releases 手动下载:"))
        print("  https://github.com/yry1816186-pixel/Silo/releases")
        return 0
    except Exception as e:
        print(tr("✗ 检查更新失败: {error}").format(error=e), file=sys.stderr)
        return 1
