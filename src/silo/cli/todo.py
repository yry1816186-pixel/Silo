"""``silo add`` — 快速新增待办。"""

from __future__ import annotations

import argparse
import sys


def cmd_add(args: argparse.Namespace) -> int:
    """``silo add`` — 不依赖 UI/微信/LLM, 直接写入一条待办。"""
    text = " ".join(getattr(args, "text", []) or []).strip()
    if not text:
        print("用法: silo add 明天10点交报告", file=sys.stderr)
        return 1

    from silo.core.quick_add import create_quick_todo
    from silo.core.repository import Repository
    from silo.platform.paths import db_path

    repo = Repository(db_path())
    try:
        result = create_quick_todo(
            repo,
            text,
            detail=getattr(args, "detail", "") or "",
            priority=getattr(args, "priority", None),
            due_hint=getattr(args, "due", "") or "",
        )
    finally:
        repo.close()

    pri_label = {1: "高", 2: "中", 3: "低"}[int(result.priority)]
    due = f" · 截止: {result.due_hint}" if result.due_hint else ""
    print(f"✓ 已新增: {result.title} · 优先级: {pri_label}{due}")
    return 0 if result.added else 1


__all__ = ["cmd_add"]
