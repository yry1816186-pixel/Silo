"""生成 / 更新 Qt 翻译源文件 (.ts) (v4.0.0)。

扫描 ``src/silo/ui`` 下所有用 ``tr("Silo", "...")`` 包裹的中文字符串,
生成 ``resources/i18n/silo_<lang>.ts``。

zh-CN 是基准源语言 (源码即中文), 不需要 .ts/.qm。
本脚本生成 en-US (以及任何未来新增语言) 的 .ts 模板, 人工翻译后用
``pyside6-lrelease`` 编译为 .qm。

依赖: PySide6 自带 ``pyside6-lupdate`` (在 PATH 或 PySide6 包内)。

用法::

    python scripts/update_translations.py            # 更新 en-US
    python scripts/update_translations.py --lang ja-JP  # 生成新语言模板
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).parent.parent
_SRC = _REPO / "src" / "silo"
_I18N = _REPO / "src" / "silo" / "ui" / "resources" / "i18n"


def _find_lupdate() -> str | None:
    """定位 pyside6-lupdate 可执行文件。"""
    for name in ("pyside6-lupdate", "pyside6-lupdate.exe"):
        exe = shutil.which(name)
        if exe:
            return exe
    # 回退: PySide6 包内
    try:
        import PySide6

        candidate = Path(PySide6.__file__).parent / "pyside6-lupdate.exe"
        if candidate.exists():
            return str(candidate)
    except ImportError:
        pass
    return None


def _ensure_ts_skeleton(lang: str) -> Path:
    """确保 .ts 文件存在 (lupdate 需要已存在的 -ts 目标来更新而非新建)。"""
    ts = _I18N / f"silo_{lang.replace('-', '_')}.ts"
    _I18N.mkdir(parents=True, exist_ok=True)
    if not ts.exists():
        lang_ql = lang.replace("-", "_")
        ts.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            f'<!DOCTYPE TS><TS version="2.1" language="{lang_ql}">\n'
            "<context><name>Silo</name></context>\n</TS>\n",
            encoding="utf-8",
        )
    return ts


def main() -> int:
    parser = argparse.ArgumentParser(description="生成/更新 Qt .ts 翻译源")
    parser.add_argument("--lang", default="en-US", help="目标语言 (BCP-47, 默认 en-US)")
    parser.add_argument("--compile", action="store_true", help="随后用 lrelease 编译为 .qm")
    args = parser.parse_args()

    if args.lang.startswith("zh"):
        print("zh-CN 是基准源语言, 无需 .ts/.qm")
        return 0

    lupdate = _find_lupdate()
    if not lupdate:
        print(
            "未找到 pyside6-lupdate。请确保 PySide6 已安装: pip install PySide6",
            file=sys.stderr,
        )
        return 1

    ts = _ensure_ts_skeleton(args.lang)
    # 扫描整个 ui 包 (递归)
    py_files = [str(p) for p in _SRC.rglob("*.py")]
    cmd = [lupdate, *py_files, "-ts", str(ts)]
    print(f"$ {' '.join(cmd[:1])} ... {len(py_files)} sources -ts {ts.name}")
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", check=False)
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        return result.returncode
    print(f"✓ 已更新 {ts}")
    if result.stdout.strip():
        print(result.stdout)

    if args.compile:
        lrelease = shutil.which("pyside6-lrelease") or shutil.which("pyside6-lrelease.exe")
        if not lrelease:
            print("未找到 pyside6-lrelease, 跳过编译", file=sys.stderr)
            return 1
        qm = ts.with_suffix(".qm")
        subprocess.run([lrelease, str(ts), "-qm", str(qm)], check=True)
        print(f"✓ 已编译 {qm}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
