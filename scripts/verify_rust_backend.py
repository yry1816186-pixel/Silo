#!/usr/bin/env python3
"""校验 Rust 后端二进制签名/SHA256。

用法:
    python scripts/verify_rust_backend.py
"""

from __future__ import annotations

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from silo.datasources.wechat import binary_manager
from silo.platform.paths import rust_backend_path


def main() -> int:
    p = rust_backend_path()
    if not p.exists():
        print(f"✗ 后端未安装: {p}", file=sys.stderr)
        return 1

    # SHA256 校验
    actual = binary_manager.sha256_file(p)
    platform = binary_manager.detect_platform()
    expected = binary_manager.PINNED_SHA256.get(platform.key, "")

    print(f"路径:     {p}")
    print(f"平台:     {platform.key}")
    print(f"SHA256:   {actual}")

    if not expected:
        print("⚠️  未配置此平台的预期 SHA256, 跳过校验")
        print("   (release 发布后请在 binary_manager.PINNED_SHA256 填入)")
        return 0

    if actual == expected:
        print("✓ SHA256 校验通过")
        return 0
    print("✗ SHA256 不匹配!", file=sys.stderr)
    print(f"   期望: {expected}", file=sys.stderr)
    print(f"   实际: {actual}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
