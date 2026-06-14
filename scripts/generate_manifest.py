#!/usr/bin/env python3
"""生成自动更新 manifest (latest.yml)。

用法:
    python scripts/generate_manifest.py --version v1.0.0
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="生成 latest.yml (自动更新 manifest)")
    parser.add_argument("--version", required=True, help="版本号 (如 v1.0.0)")
    parser.add_argument("--dist-dir", default="dist", help="dist 目录 (默认: dist)")
    parser.add_argument(
        "--output",
        default=None,
        help="输出路径 (默认: <dist-dir>/latest.yml)",
    )
    args = parser.parse_args()

    version = args.version.lstrip("v")
    dist = Path(args.dist_dir)

    # 找安装包
    installer = dist / f"Silo-Setup-{args.version}.exe"
    if not installer.exists():
        # 也试不带 v 前缀
        installer = dist / f"Silo-Setup-{version}.exe"
    if not installer.exists():
        print(f"✗ 安装包不存在: {installer}", file=sys.stderr)
        return 1

    # 计算 SHA256
    sha256 = hashlib.sha256()
    size = 0
    with installer.open("rb") as f:
        while chunk := f.read(65536):
            sha256.update(chunk)
            size += len(chunk)

    release_date = datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")[:-4] + "Z"

    # electron-updater 兼容的 latest.yml 格式
    content = f"""version: {version}
files:
  - url: Silo-Setup-{args.version}.exe
    sha256: {sha256.hexdigest()}
    size: {size}
path: Silo-Setup-{args.version}.exe
sha256: {sha256.hexdigest()}
releaseDate: {release_date}
"""

    output = Path(args.output) if args.output else dist / "latest.yml"
    output.write_text(content, encoding="utf-8")

    print(f"✓ 已生成: {output}")
    print(f"  版本:   {version}")
    print(f"  SHA256: {sha256.hexdigest()[:16]}...")
    print(f"  大小:   {size / 1024 / 1024:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
