#!/usr/bin/env python3
"""对更新 manifest 签名 (Ed25519)。

用法:
    python scripts/sign_manifests.py [--key <path>]

密钥来源 (优先级):
    1. --key 参数指定的路径
    2. SILO_UPDATE_SIGNING_KEY 环境变量 (base64)
    3. ~/.silo/SigningKey (开发用, 不入仓库)
"""

from __future__ import annotations

import base64
import os
import sys
from pathlib import Path


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="签名更新 manifest")
    parser.add_argument("--key", help="私钥路径")
    parser.add_argument("--dist-dir", default="dist", help="dist 目录")
    parser.add_argument(
        "--require-key",
        action="store_true",
        help="未配置签名密钥时返回失败 (Release CI 必须启用)",
    )
    args = parser.parse_args()

    dist = Path(args.dist_dir)
    manifest = dist / "latest.yml"
    if not manifest.exists():
        print(f"✗ manifest 不存在: {manifest}", file=sys.stderr)
        print("  请先运行: python scripts/generate_manifest.py --version <ver>", file=sys.stderr)
        return 1

    # 获取密钥
    key_material = None
    if args.key:
        key_material = Path(args.key).read_bytes()
    elif env_key := os.environ.get("SILO_UPDATE_SIGNING_KEY"):
        try:
            key_material = base64.b64decode(env_key)
        except Exception as e:
            print(f"✗ SILO_UPDATE_SIGNING_KEY 不是有效 base64: {e}", file=sys.stderr)
            return 1
    else:
        dev_key = Path.home() / ".silo" / "SigningKey"
        if dev_key.exists():
            key_material = dev_key.read_bytes()

    if key_material is None:
        msg = "未配置签名密钥"
        if args.require_key:
            print(f"✗ {msg}; Release CI 不能发布未签名 manifest", file=sys.stderr)
            print("  请配置 SILO_UPDATE_SIGNING_KEY secret", file=sys.stderr)
            return 1
        print(f"⚠️  {msg}, 跳过签名", file=sys.stderr)
        print("   CI release 会通过 SILO_UPDATE_SIGNING_KEY secret 自动签名", file=sys.stderr)
        return 0

    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError:
        if args.require_key:
            print("✗ cryptography 库未安装, 无法签名", file=sys.stderr)
            return 1
        print("⚠️  cryptography 库未安装, 跳过签名", file=sys.stderr)
        return 0

    # 加载私钥
    try:
        private_key = serialization.load_pem_private_key(key_material, password=None)
    except Exception as e:
        print(f"✗ 密钥加载失败: {e}", file=sys.stderr)
        return 1

    if not isinstance(private_key, Ed25519PrivateKey):
        print("✗ 密钥不是 Ed25519 类型", file=sys.stderr)
        return 1

    # 签名
    content = manifest.read_bytes()
    signature = private_key.sign(content)

    # 写 .sig 文件 (base64)
    sig_path = manifest.with_suffix(".sig")
    sig_path.write_text(base64.b64encode(signature).decode("ascii"), encoding="utf-8")

    print(f"✓ 已签名: {sig_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
