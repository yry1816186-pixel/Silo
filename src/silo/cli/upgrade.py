"""``silo upgrade`` — 检查并应用更新。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner


def cmd_upgrade(args: argparse.Namespace) -> int:
    """``silo upgrade`` — 检查并应用应用更新。"""
    _print_banner()
    print("\n🔄 检查更新...")
    try:
        from silo.platform.updater import apply_update, check_for_updates

        result = check_for_updates()
        if result.error:
            print(f"✗ {result.error}", file=sys.stderr)
            return 1
        if not result.available or result.latest is None:
            print("✓ 已是最新版本")
            return 0
        info = result.latest
        print(f"发现新版本: {info.version}")
        print(f"  发布时间: {info.released_at}")
        print(f"  更新说明: {info.notes[:200]}")
        ans = input("立即下载并安装? [y/N] ").strip().lower()
        if ans in {"y", "yes"}:
            path = apply_update(info)
            print(f"✓ 更新已下载: {path}")
            return 0
        print("已取消")
        return 0
    except ImportError:
        print("⚠ 更新器依赖缺失, 请前往 Releases 手动下载:")
        print("  https://github.com/yry1816186-pixel/Silo/releases")
        return 0
    except Exception as e:
        print(f"✗ 检查更新失败: {e}", file=sys.stderr)
        return 1
