"""``silo data`` — 数据管理 (导出/导入/重置/清缓存)。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from silo import __version__


def cmd_data(args: argparse.Namespace) -> int:
    """``silo data <subcommand>`` — 数据管理。

    修复 v1: ``reset`` 无确认无备份 (一键清空全部待办/反馈/权重, 不可逆);
    v2 默认要求交互确认 + 自动备份。
    """
    sub = getattr(args, "data_cmd", None)
    if sub is None:
        print("用法: silo data {clear-cache|export|import|reset}", file=sys.stderr)
        return 1

    from silo.platform.paths import cache_dir, db_path

    if sub == "clear-cache":
        import shutil

        cache = cache_dir()
        if cache.exists():
            try:
                shutil.rmtree(cache)
                cache.mkdir()
                print(f"✓ 已清除缓存: {cache}")
            except OSError as e:
                print(f"✗ 清除缓存失败 (可能有进程占用): {e}", file=sys.stderr)
                return 1
        return 0

    if sub == "export":
        return _data_export(db_path())

    if sub == "import":
        return _data_import(getattr(args, "file", None))

    if sub == "reset":
        return _data_reset(
            db_path(),
            yes=getattr(args, "yes", False),
            no_backup=getattr(args, "no_backup", False),
        )

    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1


def _data_export(db: str | Path) -> int:
    """导出为 JSON (脱敏: 不含 passphrase, 联系人字段保留以供恢复)。"""
    import json
    from datetime import datetime
    from pathlib import Path

    db = Path(db)
    if not db.exists():
        print(f"✗ 数据库不存在: {db}", file=sys.stderr)
        return 1
    from silo.core.repository import Repository

    repo = Repository(db)
    try:
        from silo.core.models import TodoStatus

        todo_limit = max(repo.count_todos(status=None), 1)
        open_todo_limit = max(repo.count_todos(status=TodoStatus.OPEN), 1)
        pending_file_limit = max(repo.count_pending_files(), 1)
        data = {
            "exported_at": datetime.now().isoformat(),
            "silo_version": __version__,
            "todos": [
                t.model_dump(mode="json") for t in repo.list_todos(status=None, limit=todo_limit)
            ],
            "open_todos": [
                t.model_dump(mode="json")
                for t in repo.list_todos(status=(TodoStatus.OPEN,), limit=open_todo_limit)
            ],
            "pending_files": [
                f.model_dump(mode="json") for f in repo.list_pending_files(limit=pending_file_limit)
            ],
            "sessions": [s.model_dump(mode="json") for s in repo.sessions_since(0)],
            "chat_weights": {
                k: v.model_dump(mode="json") for k, v in repo.get_all_chat_weights().items()
            },
            "feedback_rules": [r.model_dump(mode="json") for r in repo.get_feedback_rules()],
            "state": {
                "refresh_count": repo.get_state("refresh_count", 0),
                "last_success_ts": repo.get_state("last_success_ts", 0),
            },
        }
    finally:
        repo.close()

    out = db.parent / f"silo-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ 已导出到: {out} ({len(data['todos'])} 待办, {len(data['pending_files'])} 文件)")
    return 0


def _data_import(path_str: str | None) -> int:
    """从 JSON 导入 (合并模式: 不删现有, 按 fingerprint 去重)。"""
    import json
    from pathlib import Path

    if not path_str:
        print("✗ 缺少导入文件路径", file=sys.stderr)
        return 1
    p = Path(path_str)
    if not p.exists():
        print(f"✗ 文件不存在: {p}", file=sys.stderr)
        return 1
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"✗ JSON 解析失败: {e}", file=sys.stderr)
        return 1

    from silo.core.repository import Repository
    from silo.platform.paths import db_path

    repo = Repository(db_path())
    added_todos = added_files = 0
    try:
        for t in data.get("todos", []):
            ok = repo.add_todo(
                fingerprint=t["fingerprint"],
                title=t.get("title", ""),
                detail=t.get("detail", ""),
                source_chat=t.get("source_chat", ""),
                source_wxid=t.get("source_wxid", ""),
                source_sender=t.get("source_sender", ""),
                source_sender_id=t.get("source_sender_id", ""),
                extracted_from_msg_fp=t.get("extracted_from_msg_fp", ""),
                source_msg_ts=t.get("source_msg_ts", 0),
                priority=t.get("priority", 3),
                due_hint=t.get("due_hint", ""),
                due_at=t.get("due_at"),
                confidence=t.get("confidence", 1.0),
            )
            added_todos += int(ok)
        for f in data.get("pending_files", []):
            ok = repo.add_pending_file(
                fingerprint=f["fingerprint"],
                file_name=f.get("file_name", ""),
                file_size=f.get("file_size", 0),
                sender=f.get("sender", ""),
                source_chat=f.get("source_chat", ""),
                source_wxid=f.get("source_wxid", ""),
                source_msg_ts=f.get("source_msg_ts", 0),
            )
            added_files += int(ok)
    finally:
        repo.close()
    print(f"✓ 导入完成: +{added_todos} 待办, +{added_files} 文件 (重复已跳过)")
    return 0


def _data_reset(db: str | Path, *, yes: bool, no_backup: bool) -> int:
    """重置数据库: 默认要求交互确认 + 自动备份。"""
    import shutil
    from datetime import datetime
    from pathlib import Path

    db = Path(db)
    if not db.exists():
        print(f"✓ 数据库不存在, 无需重置: {db}")
        return 0

    # 交互式确认 (除非 --yes)
    if not yes:
        print("=" * 60, file=sys.stderr)
        print("⚠️  警告: 即将删除所有数据!", file=sys.stderr)
        print(f"   数据库: {db}", file=sys.stderr)
        print("   包含: 全部待办 / 反馈学习 / 会话权重 / 文件提醒", file=sys.stderr)
        print("=" * 60, file=sys.stderr)
        try:
            ans = input("输入 'DELETE' 确认彻底删除: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消", file=sys.stderr)
            return 1
        if ans != "DELETE":
            print("已取消 (输入不是 'DELETE')", file=sys.stderr)
            return 1

    # 自动备份 (除非 --no-backup)
    if not no_backup:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = db.with_name(f"{db.stem}.backup-{ts}{db.suffix}")
        try:
            shutil.copy2(db, backup)
            print(f"✓ 已自动备份到: {backup}")
        except OSError as e:
            print(f"⚠ 备份失败 ({e}), 继续删除? 输入 'FORCE' 强制: ", file=sys.stderr, end="")
            try:
                if input().strip() != "FORCE":
                    print("已取消", file=sys.stderr)
                    return 1
            except (EOFError, KeyboardInterrupt):
                print("\n已取消", file=sys.stderr)
                return 1

    try:
        db.unlink()
        # 清理 WAL/SHM 旁车
        for suffix in ("-wal", "-shm", "-journal"):
            db.with_name(db.name + suffix).unlink(missing_ok=True)
        print(f"✓ 已重置数据库: {db}")
        print("  (如需恢复, 使用上一步的备份文件)")
        return 0
    except OSError as e:
        print(f"✗ 删除失败: {e}", file=sys.stderr)
        return 1
