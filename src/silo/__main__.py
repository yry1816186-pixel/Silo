"""思路 Silo 命令行入口。

用法::

    python -m silo              # 正常启动 (UI + 调度器)
    python -m silo --headless   # 仅调度器, 无 UI
    python -m silo --once       # 跑一次刷新就退出
    python -m silo init         # 初始化向导
    python -m silo status       # 查看状态
    python -m silo --version    # 打印版本

也作为 ``silo`` (安装后的 console script) 的入口。
"""

from __future__ import annotations

import sys
from typing import NoReturn


def main() -> NoReturn:
    """CLI 主入口。"""
    # 延迟导入以加快 --version 响应
    from silo.cli import build_parser, dispatch

    parser = build_parser()
    args = parser.parse_args()
    rc = dispatch(args)
    sys.exit(rc or 0)


if __name__ == "__main__":
    main()
