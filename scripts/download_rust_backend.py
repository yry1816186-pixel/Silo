#!/usr/bin/env python3
"""下载 Rust 后端二进制 (CI/首次运行用)。

用法:
    python scripts/download_rust_backend.py [--platform windows|linux|darwin]
                                            [--force]
                                            [--no-mirrors]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 让脚本能 import silo 包 (src layout)
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from silo.datasources.wechat import binary_manager


def main() -> int:
    parser = argparse.ArgumentParser(description="下载 Rust 后端二进制")
    parser.add_argument(
        "--platform",
        choices=["windows", "linux", "darwin"],
        default=None,
        help="目标平台 (默认: 当前平台)",
    )
    parser.add_argument("--force", action="store_true", help="强制重新下载")
    parser.add_argument("--no-mirrors", action="store_true", help="不使用国内镜像")
    args = parser.parse_args()

    platform = None
    if args.platform:
        # 构造指定平台的 PlatformInfo
        from silo.datasources.wechat.binary_manager import PlatformInfo

        arch = "x86_64"
        if args.platform == "darwin":
            import platform as pf

            if pf.machine() == "arm64":
                arch = "arm64"
        asset_map = {
            "windows": "silo-backend-windows-x86_64.exe",
            "linux": "silo-backend-linux-x86_64",
            "darwin": f"silo-backend-darwin-{arch}",
        }
        platform = PlatformInfo(
            os=args.platform,
            arch=arch,
            asset_name=asset_map[args.platform],
            key=f"{args.platform}-{arch}",
        )

    try:
        path = binary_manager.download_backend(
            platform=platform,
            force=args.force,
            use_mirrors=not args.no_mirrors,
        )
        print(f"✓ 已安装到: {path}")
        return 0
    except RuntimeError as e:
        print(f"✗ 下载失败: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
