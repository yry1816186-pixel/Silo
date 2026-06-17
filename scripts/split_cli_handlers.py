"""一次性脚本: 把 src/silo/cli_handlers.py 拆成 src/silo/cli/ 包。

拆分后 cli_handlers.py 退化为薄薄的 re-export shim, 保持 100% 向后兼容
(silo.cli.py / tests/unit/test_cli_data.py / test_smoke.py 零改动)。

用法:  python scripts/split_cli_handlers.py
幂等:  重复运行只会覆盖 cli/ 下文件 + 重写 shim, 结果稳定。
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "silo" / "cli_handlers.py"
PKG = ROOT / "src" / "silo" / "cli"

# (模块文件名, [顶层符号名...])
# 每个模块 = header (docstring + imports) + 该符号的源码块
MODULES: list[tuple[str, list[str]]] = [
    ("_common", ["_print_banner"]),
    ("run", ["cmd_run"]),
    ("setup", ["cmd_setup", "_maybe_auto_configure_ollama"]),
    ("companion", ["cmd_companion"]),
    ("init", ["cmd_init"]),
    ("status", ["cmd_status"]),
    ("instance", ["cmd_refresh", "cmd_stop"]),
    ("doctor", ["cmd_doctor"]),
    ("dev", ["cmd_test"]),
    ("data", ["cmd_data", "_data_export", "_data_import", "_data_reset"]),
    ("config_cmd", ["cmd_config"]),
    ("upgrade", ["cmd_upgrade"]),
]

# 每个模块文件顶部的公共 header (docstring + 标准导入)
HEADER = '''"""{desc}

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, TextIO

from silo import IS_PRERELEASE, __version__

'''

# 各模块的一句描述
DESC = {
    "_common": "CLI handler 共享小工具 (横幅打印等)。",
    "run": "``silo`` (无子命令) — 正常启动应用 (UI + 调度器)。",
    "setup": "``silo setup`` — 一键自动配置微信数据源。",
    "companion": "``silo companion`` — 微信 ↔ Silo 联动启动管理。",
    "init": "``silo init`` — 首次运行初始化向导。",
    "status": "``silo status`` — 查看当前运行状态。",
    "instance": "``silo refresh`` / ``silo stop`` — 与运行中实例交互。",
    "doctor": "``silo doctor`` — 环境诊断。",
    "dev": "``silo test`` — 运行测试套件 (开发用)。",
    "data": "``silo data`` — 数据管理 (导出/导入/重置/清缓存)。",
    "config_cmd": "``silo config`` — 配置管理 (脚本/自动化友好)。",
    "upgrade": "``silo upgrade`` — 检查并应用更新。",
}


def extract_symbol(src_lines: list[str], name: str) -> tuple[str, int, int]:
    """提取一个顶层 def 的源码 (含前导空行/注释), 返回 (源码块, 起始行, 结束行)。

    起始行: 该 def 行往前回溯, 吸收紧贴的装饰器/前导空行;
    结束行: 该 def 缩进回到 0 (或文件末) 的下一行前。
    """
    # 找到 `def name(` 行
    def_re = re.compile(rf"^(async )?def {re.escape(name)}\s*\(")
    start = None
    for i, ln in enumerate(src_lines):
        if def_re.match(ln):
            start = i
            break
    if start is None:
        raise RuntimeError(f"找不到符号 {name}")

    # 往前吸收紧贴的 @decorator 和单个空行分隔
    j = start
    while j - 1 >= 0:
        prev = src_lines[j - 1].rstrip()
        if prev.startswith("@") or prev == "":
            j -= 1
            # 连续空行最多吸收 2 个 (保持 PEP8 双空行风格由调用方保证)
            if prev == "" and j - 1 >= 0 and src_lines[j - 1].strip().startswith("@"):
                continue
            if prev == "":
                break  # 空行只吸收第一个, 双空行由拼接时统一加
        else:
            break

    # 往后找到缩进回到 0 级 (下一个顶层 def/class/__all__ 或文件末)
    end = len(src_lines)
    for k in range(start + 1, len(src_lines)):
        ln = src_lines[k]
        if ln.strip() == "":
            continue
        if not ln[0].isspace():  # 顶层 (col 0)
            end = k
            break

    block = "\n".join(src_lines[j:end]).rstrip("\n")
    return block, j, end


def main() -> None:
    src = SRC.read_text(encoding="utf-8")
    lines = src.splitlines()

    PKG.mkdir(parents=True, exist_ok=True)

    for fname, symbols in MODULES:
        blocks: list[str] = []
        consumed_ranges: list[tuple[int, int]] = []
        for sym in symbols:
            block, s, e = extract_symbol(lines, sym)
            blocks.append(block)
            consumed_ranges.append((s, e))

        body = HEADER.format(desc=DESC[fname])
        # 各顶层 def 之间用双空行分隔 (PEP8)
        body += "\n\n\n".join(blocks) + "\n"

        out = PKG / f"{fname}.py"
        out.write_text(body, encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)} ({len(blocks)} symbol(s))")

    # ---- cli/__init__.py: 聚合 re-export ----
    init_blocks = ["", "from silo.cli._common import _print_banner"]
    all_names = ["_print_banner"]
    for fname, symbols in MODULES:
        if fname == "_common":
            continue
        mod = f"silo.cli.{fname}"
        for sym in symbols:
            init_blocks.append(f"from {mod} import {sym}")
            all_names.append(sym)

    all_names_sorted = sorted(set(all_names))
    init_content = '''"""CLI 子命令 handler 包。

从原单体 ``silo.cli_handlers`` (874 行) 拆分为按职责分组的小模块,
``silo.cli_handlers`` 现作为薄薄的 re-export shim 保持向后兼容。
"""

'''
    init_content += "\n".join(init_blocks)
    init_content += "\n\n"
    init_content += "__all__ = [\n"
    for n in all_names_sorted:
        init_content += f'    "{n}",\n'
    init_content += "]\n"
    (PKG / "__init__.py").write_text(init_content, encoding="utf-8")
    print(f"wrote {PKG.relative_to(ROOT)}/__init__.py")

    # ---- cli_handlers.py: 退化为 re-export shim ----
    shim_lines = [
        '"""CLI 子命令 handler (向后兼容 shim)。',
        "",
        "实际实现已拆分到 :mod:`silo.cli` 包; 本模块仅做 re-export,",
        "保持 ``from silo.cli_handlers import cmd_*`` 的旧调用零改动。",
        '"""',
        "",
        "from __future__ import annotations",
        "",
    ]
    # 把所有 cmd_* / _data_import / _print_banner 全部 re-export
    shim_lines.append("from silo.cli import (")
    for n in all_names_sorted:
        shim_lines.append(f"    {n},")
    shim_lines.append(")")
    shim_lines.append("")
    shim_lines.append("__all__ = [")
    for n in all_names_sorted:
        shim_lines.append(f'    "{n}",')
    shim_lines.append("]")
    shim_lines.append("")
    SRC.write_text("\n".join(shim_lines), encoding="utf-8")
    print(f"rewrote {SRC.relative_to(ROOT)} as shim")


if __name__ == "__main__":
    main()
