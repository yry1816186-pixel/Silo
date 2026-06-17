"""微信 4.x master key 内存提取器 (向后兼容 shim)。

⚠️ 此脚本保留用于历史兼容。实际逻辑已迁移至包内模块:
    ``silo.datasources.wechat.key_extractor``

原 ``auto_setup.py`` 的 ``from scripts.extract_wechat_key import ...`` 在打包/
安装运行时无法解析 (scripts 不在包内), 故把提取器下沉为包内模块。

用法不变::

    python scripts/extract_wechat_key.py <db_path>
    # 或
    python -m silo.datasources.wechat.key_extractor <db_path>
"""

from __future__ import annotations

import sys


def main() -> int:
    """CLI shim: 委托给包内模块。"""
    try:
        from silo.datasources.wechat.key_extractor import main as _real_main
    except ImportError as e:
        print(
            f"✗ 无法导入包内 key_extractor: {e}\n"
            "  请在项目根目录运行 (确保 src/silo 可被导入), 或安装本包: pip install -e .",
            file=sys.stderr,
        )
        return 1
    return _real_main()


if __name__ == "__main__":
    sys.exit(main())
