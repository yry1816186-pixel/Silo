"""思路 Silo SQLite 持久层。

从原项目 ``store.py`` 移植, 改进:
- 返回类型化的 :mod:`silo.core.models` 对象 (而非裸 dict)
- 修复原 ``feedback.py`` 越权访问 ``_tx()`` 私有的问题:
  本模块暴露公开 API 供 feedback 层使用
- WAL 模式 + 单连接 + RLock (UI 线程也能读)
- 表结构兼容原 schema (但新增 ``run_status`` 列)

表:
    state           全局状态 kv (游标/上次刷新/权重缓存等)
    todos           待办事项
    contacts        联系人/群画像 (缓存)
    sessions        会话摘要 (每会话每窗口一条)
    pending_files   待处理文件
    messages_seen   已分析消息指纹 (去重)
    run_log         运行日志摘要
    chat_weights    会话权重 (反馈学习)
    feedback_rules  反馈规则 (文本模式学习)
"""

from __future__ import annotations

import contextlib
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, overload

# v4: row→model 转换函数已提取到 silo.core._mappers (集中 schema 演进点)
from silo.core._mappers import (
    row_to_contact,
    row_to_feedback,
    row_to_file,
    row_to_run,
    row_to_session,
    row_to_todo,
    row_to_weight,
)
from silo.core.models import (
    ChatWeight,
    Contact,
    FeedbackRule,
    FileItem,
    FileStatus,
    Priority,
    RunRecord,
    Session,
    Todo,
    TodoStatus,
)

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS todos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint   TEXT UNIQUE NOT NULL,
    title         TEXT NOT NULL,
    detail        TEXT DEFAULT '',
    source_chat   TEXT DEFAULT '',
    source_wxid   TEXT DEFAULT '',
    source_sender TEXT DEFAULT '',
    source_sender_id TEXT DEFAULT '',
    extracted_from_msg_fp TEXT DEFAULT '',
    source_msg_ts INTEGER DEFAULT 0,
    priority      INTEGER DEFAULT 3,
    due_hint      TEXT DEFAULT '',
    due_at        REAL,
    status        TEXT DEFAULT 'open',
    confidence    REAL DEFAULT 1.0,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL,
    done_at       REAL
);
CREATE INDEX IF NOT EXISTS idx_todos_status ON todos(status, source_msg_ts DESC);
CREATE INDEX IF NOT EXISTS idx_todos_chat ON todos(source_wxid);

CREATE TABLE IF NOT EXISTS contacts (
    username    TEXT PRIMARY KEY,
    display     TEXT DEFAULT '',
    nickname    TEXT DEFAULT '',
    remark      TEXT DEFAULT '',
    is_group    INTEGER DEFAULT 0,
    updated_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    window_start    REAL NOT NULL,
    window_end      REAL NOT NULL,
    source_wxid     TEXT NOT NULL,
    source_chat     TEXT DEFAULT '',
    is_group        INTEGER DEFAULT 0,
    msg_count       INTEGER DEFAULT 0,
    sender_count    INTEGER DEFAULT 0,
    snippet         TEXT DEFAULT '',
    created_at      REAL NOT NULL,
    UNIQUE(window_start, window_end, source_wxid)
);
CREATE INDEX IF NOT EXISTS idx_sessions_time ON sessions(window_end DESC, source_wxid);

CREATE TABLE IF NOT EXISTS pending_files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint   TEXT UNIQUE NOT NULL,
    file_name     TEXT DEFAULT '',
    file_size     INTEGER DEFAULT 0,
    sender        TEXT DEFAULT '',
    source_chat   TEXT DEFAULT '',
    source_wxid   TEXT DEFAULT '',
    source_msg_ts INTEGER DEFAULT 0,
    status        TEXT DEFAULT 'pending',
    created_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_files_status ON pending_files(status, source_msg_ts DESC);

CREATE TABLE IF NOT EXISTS messages_seen (
    fingerprint TEXT PRIMARY KEY,
    analyzed_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS run_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at   REAL NOT NULL,
    finished_at  REAL,
    ok           INTEGER DEFAULT 0,
    run_status   TEXT DEFAULT 'failed',
    window_start REAL,
    window_end   REAL,
    msgs_fetched INTEGER DEFAULT 0,
    todos_added  INTEGER DEFAULT 0,
    files_added  INTEGER DEFAULT 0,
    errors       TEXT DEFAULT '',
    note         TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_run_log_started ON run_log(started_at DESC);

CREATE TABLE IF NOT EXISTS chat_weights (
    username      TEXT PRIMARY KEY,
    display       TEXT DEFAULT '',
    is_group      INTEGER DEFAULT 0,
    weight        REAL DEFAULT 50.0,
    dismiss_count INTEGER DEFAULT 0,
    done_count    INTEGER DEFAULT 0,
    updated_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS feedback_rules (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    source_wxid  TEXT DEFAULT '',
    text_pattern TEXT NOT NULL,
    action       TEXT NOT NULL,
    count        INTEGER DEFAULT 1,
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    UNIQUE(source_wxid, text_pattern, action)
);
CREATE INDEX IF NOT EXISTS idx_feedback_wxid ON feedback_rules(source_wxid);
"""


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------


class Repository:
    """SQLite 持久层 (线程安全)。

    持有一个长连接 (``check_same_thread=False`` + 内部 RLock),
    避免反复开关连接造成的 WAL 残留与性能开销。``close()`` 显式释放。

    用法::

        repo = Repository(db_path())
        repo.add_todo(todo=Todo(...))
        todos = repo.list_todos(status=TodoStatus.OPEN)
        repo.close()
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None
        self._init_schema()

    # ---- 连接管理 ----

    def _connect(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        conn = sqlite3.connect(self.db_path, timeout=15, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        with contextlib.suppress(sqlite3.Error):
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
        self._conn = conn
        return conn

    def close(self) -> None:
        """显式关闭连接, 释放 WAL/SHM 文件。"""
        with self._lock:
            if self._conn is None:
                return
            with contextlib.suppress(sqlite3.Error):
                self._conn.execute("PRAGMA journal_mode=DELETE;")
            with contextlib.suppress(sqlite3.Error):
                self._conn.close()
            self._conn = None

    def __enter__(self) -> Repository:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _init_schema(self) -> None:
        with self._lock, self._tx() as c:
            c.executescript(_SCHEMA)
            # 迁移: 老 run_log 无 run_status 列则补
            cols = {row[1] for row in c.execute("PRAGMA table_info(run_log)").fetchall()}
            if "run_status" not in cols:
                c.execute("ALTER TABLE run_log ADD COLUMN run_status TEXT DEFAULT 'failed'")
            # v2 迁移: todos 新增列 (due_at / confidence / source_sender_id / extracted_from_msg_fp)
            todo_cols = {row[1] for row in c.execute("PRAGMA table_info(todos)").fetchall()}
            for col, ddl in [
                ("due_at", "REAL"),
                ("confidence", "REAL DEFAULT 1.0"),
                ("source_sender_id", "TEXT DEFAULT ''"),
                ("extracted_from_msg_fp", "TEXT DEFAULT ''"),
            ]:
                if col not in todo_cols:
                    c.execute(f"ALTER TABLE todos ADD COLUMN {col} {ddl}")
            # 部分索引: 必须在 due_at 列存在后才能创建 (迁移后)
            c.execute(
                "CREATE INDEX IF NOT EXISTS idx_todos_due ON todos(due_at) WHERE due_at IS NOT NULL"
            )
            # v3 迁移: feedback_rules 新增 sender_id 列 (发送人画像维度)
            fb_cols = {row[1] for row in c.execute("PRAGMA table_info(feedback_rules)").fetchall()}
            if "sender_id" not in fb_cols:
                c.execute("ALTER TABLE feedback_rules ADD COLUMN sender_id TEXT DEFAULT ''")
            c.execute(
                "CREATE INDEX IF NOT EXISTS idx_feedback_sender "
                "ON feedback_rules(sender_id, source_wxid) WHERE sender_id != ''"
            )

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        """事务上下文 (自动提交/回滚)。"""
        with self._lock:
            conn = self._connect()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    # ---- state (kv) ----

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._tx() as c:
            row = c.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return row["value"]

    def set_state(self, key: str, value: Any) -> None:
        v = json.dumps(value, ensure_ascii=False)
        with self._tx() as c:
            c.execute(
                "INSERT INTO state(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, v),
            )

    def delete_state(self, key: str) -> None:
        with self._tx() as c:
            c.execute("DELETE FROM state WHERE key=?", (key,))

    # ---- todos ----

    def add_todo(
        self,
        *,
        fingerprint: str,
        title: str,
        detail: str = "",
        source_chat: str = "",
        source_wxid: str = "",
        source_sender: str = "",
        source_sender_id: str = "",
        extracted_from_msg_fp: str = "",
        source_msg_ts: int = 0,
        priority: Priority | int = Priority.LOW,
        due_hint: str = "",
        due_at: float | None = None,
        confidence: float = 1.0,
        status: TodoStatus = TodoStatus.OPEN,
    ) -> bool:
        """添加待办。指纹冲突则忽略。返回是否新增。

        v2: 若 ``due_at`` 未提供但 ``due_hint`` 有内容, 自动尝试解析。
        """
        now = time.time()
        pri = int(priority)
        # 自动解析 due_hint → due_at (若调用方未显式给)
        if due_at is None and due_hint:
            try:
                from silo.core.due_date import parse_hint_to_due_at

                due_at = parse_hint_to_due_at(due_hint)
            except Exception:
                log.debug("解析 due_hint 失败: %r", due_hint, exc_info=True)
                due_at = None
        with self._tx() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO todos "
                "(fingerprint,title,detail,source_chat,source_wxid,source_sender,"
                "source_sender_id,extracted_from_msg_fp,source_msg_ts,priority,due_hint,"
                "due_at,status,confidence,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    fingerprint,
                    title,
                    detail,
                    source_chat,
                    source_wxid,
                    source_sender,
                    source_sender_id,
                    extracted_from_msg_fp,
                    source_msg_ts,
                    pri,
                    due_hint,
                    due_at,
                    status.value,
                    confidence,
                    now,
                    now,
                ),
            )
            return cur.rowcount > 0

    @overload
    def list_todos(
        self, *, status: TodoStatus | Sequence[TodoStatus], limit: int = ...
    ) -> list[Todo]: ...
    @overload
    def list_todos(self, *, status: None = ..., limit: int = ...) -> list[Todo]: ...

    def list_todos(
        self,
        *,
        status: TodoStatus | Sequence[TodoStatus] | None = None,
        limit: int = 200,
        include_deleted: bool = False,
    ) -> list[Todo]:
        """列出待办。

        ``status=None`` 表示全部 (Phase 4: 默认排除 DELETED 软删除项,
        除非 ``include_deleted=True``)。
        """
        clauses: list[str] = []
        params: list[Any] = []
        if status is not None:
            if isinstance(status, TodoStatus):
                statuses = [status]
            else:
                statuses = list(status)
            placeholders = ",".join("?" * len(statuses))
            clauses.append(f"status IN ({placeholders})")
            params.extend(s.value for s in statuses)
        elif not include_deleted:
            # Phase 4: status=None 时默认隐藏软删除项
            clauses.append("status != ?")
            params.append(TodoStatus.DELETED.value)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM todos{where} ORDER BY priority ASC, source_msg_ts DESC LIMIT ?"
        params.append(limit)
        with self._tx() as c:
            rows = c.execute(sql, params).fetchall()
        return [row_to_todo(r) for r in rows]

    def get_todo(self, todo_id: int) -> Todo | None:
        """按 id 取单条待办。"""
        with self._tx() as c:
            row = c.execute("SELECT * FROM todos WHERE id=?", (todo_id,)).fetchone()
        return row_to_todo(row) if row else None

    def set_todo_status(self, todo_id: int, status: TodoStatus) -> None:
        """更新待办状态 (自动设置 done_at)。

        G2: 发布 TODOS_UPDATED 事件, 让托盘 badge 即时刷新 (原代码只在
        调度器 tick 时刷新 badge, 用户标记 DONE 后 badge 要等 60min 才变)。
        """
        now = time.time()
        done_at = now if status in {TodoStatus.DONE, TodoStatus.DISMISSED} else None
        with self._tx() as c:
            if done_at is not None:
                c.execute(
                    "UPDATE todos SET status=?, updated_at=?, done_at=? WHERE id=?",
                    (status.value, now, done_at, todo_id),
                )
            else:
                c.execute(
                    "UPDATE todos SET status=?, updated_at=? WHERE id=?",
                    (status.value, now, todo_id),
                )
        # G2: 通知事件总线 (非阻塞, 失败不影响写库)
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, status=status.value)
        except Exception:
            log.debug("TODOS_UPDATED 事件发布失败", exc_info=True)

    def soft_delete_todo(self, todo_id: int) -> bool:
        """Phase 4: 软删除待办 (status=DELETED, 数据保留可撤销)。

        与硬删除的区别: 行保留在 todos 表, ``list_todos`` 默认不返回,
        但 ``get_todo`` 仍可取到 (供"撤销删除"恢复)。

        Returns:
            True = 已标记删除; False = 待办不存在或已删除。
        """
        todo = self.get_todo(todo_id)
        if todo is None or todo.status == TodoStatus.DELETED:
            return False
        self.set_todo_status(todo_id, TodoStatus.DELETED)
        return True

    def restore_todo(self, todo_id: int) -> bool:
        """Phase 4: 恢复软删除的待办 (status=OPEN)。供"撤销删除"使用。"""
        todo = self.get_todo(todo_id)
        if todo is None or todo.status != TodoStatus.DELETED:
            return False
        self.set_todo_status(todo_id, TodoStatus.OPEN)
        return True

    def update_todo_fields(
        self,
        todo_id: int,
        *,
        title: str | None = None,
        detail: str | None = None,
        priority: int | None = None,
        due_hint: str | None = None,
        due_at: float | None = None,
    ) -> bool:
        """Phase 4: 更新待办可编辑字段 (供 TodoEditDialog 使用)。

        只更新非 None 的字段。返回 True 表示找到并更新。

        Args:
            todo_id: 待办 id。
            title: 新标题 (None 不改)。
            detail: 新详情。
            priority: 新优先级 (1=高/2=中/3=低)。
            due_hint: 新截止提示文本。
            due_at: 新截止时间戳 (None 清除截止; 与 due_hint 独立)。
        """
        sets: list[str] = []
        params: list[Any] = []
        if title is not None:
            sets.append("title=?")
            params.append(title)
        if detail is not None:
            sets.append("detail=?")
            params.append(detail)
        if priority is not None:
            sets.append("priority=?")
            params.append(priority)
        if due_hint is not None:
            sets.append("due_hint=?")
            params.append(due_hint)
        if due_at is not None:
            sets.append("due_at=?")
            params.append(due_at)
        if not sets:
            return self.get_todo(todo_id) is not None
        sets.append("updated_at=?")
        params.append(time.time())
        params.append(todo_id)
        with self._tx() as c:
            cur = c.execute(f"UPDATE todos SET {', '.join(sets)} WHERE id=?", params)
            affected = cur.rowcount
        if affected:
            try:
                from silo.core.events import EventType, get_event_bus

                get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id)
            except Exception:
                log.debug("TODOS_UPDATED 事件发布失败", exc_info=True)
        return bool(affected)

    def update_todo_due(self, todo_id: int, due_at: float | None) -> None:
        """更新待办的截止时间 (供 UI "推迟" 操作使用)。

        Args:
            todo_id: 待办 id。
            due_at: 新的截止 Unix 秒; None=清除截止。
        """
        import time as _time

        now = _time.time()
        with self._tx() as c:
            c.execute(
                "UPDATE todos SET due_at=?, updated_at=? WHERE id=?",
                (due_at, now, todo_id),
            )
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, action="postpone")
        except Exception:
            log.debug("TODOS_UPDATED 事件发布失败 (postpone)", exc_info=True)

    def count_todos(self, *, status: TodoStatus | None = None) -> int:
        """精确计数 (G2/G8: 原代码用 len(list_todos(limit=999)) 把 >999 的截断成 999)。"""
        with self._tx() as c:
            if status is None:
                row = c.execute("SELECT COUNT(*) AS n FROM todos").fetchone()
            else:
                row = c.execute(
                    "SELECT COUNT(*) AS n FROM todos WHERE status=?", (status.value,)
                ).fetchone()
            return int(row["n"]) if row else 0

    def upcoming_due_todos(
        self,
        *,
        within_seconds: float = 86400,
        limit: int = 50,
    ) -> list[Todo]:
        """查询即将到期 (R1 新增, 供 ReminderService 用)。

        返回所有 OPEN 且 due_at 在 [now, now+within_seconds] 区间的待办,
        按 due_at 升序。
        """
        now = time.time()
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM todos "
                "WHERE status='open' AND due_at IS NOT NULL "
                "AND due_at >= ? AND due_at <= ? "
                "ORDER BY due_at ASC LIMIT ?",
                (now, now + within_seconds, limit),
            ).fetchall()
        return [row_to_todo(r) for r in rows]

    def count_upcoming_due_todos(self, *, within_seconds: float = 86400) -> int:
        """精确计数即将到期的 OPEN 待办。"""
        now = time.time()
        with self._tx() as c:
            row = c.execute(
                "SELECT COUNT(*) AS n FROM todos "
                "WHERE status='open' AND due_at IS NOT NULL "
                "AND due_at >= ? AND due_at <= ?",
                (now, now + within_seconds),
            ).fetchone()
        return int(row["n"]) if row else 0

    def overdue_todos(self, *, limit: int = 50) -> list[Todo]:
        """查询已过期但 OPEN 的待办 (R1 新增)。"""
        now = time.time()
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM todos "
                "WHERE status='open' AND due_at IS NOT NULL AND due_at < ? "
                "ORDER BY due_at ASC LIMIT ?",
                (now, limit),
            ).fetchall()
        return [row_to_todo(r) for r in rows]

    def count_overdue_todos(self) -> int:
        """精确计数已过期但仍 OPEN 的待办。"""
        now = time.time()
        with self._tx() as c:
            row = c.execute(
                "SELECT COUNT(*) AS n FROM todos "
                "WHERE status='open' AND due_at IS NOT NULL AND due_at < ?",
                (now,),
            ).fetchone()
        return int(row["n"]) if row else 0

    def age_stale_todos(self, stale_hours: int) -> int:
        """把超期 open 的待办标记 stale。返回标记数量。"""
        cutoff = time.time() - stale_hours * 3600
        with self._tx() as c:
            cur = c.execute(
                "UPDATE todos SET status='stale', updated_at=? "
                "WHERE status='open' AND source_msg_ts>0 AND source_msg_ts<?",
                (time.time(), cutoff),
            )
            return cur.rowcount

    def archive_all_open_todos(self) -> int:
        """归档所有 open 待办 (重新分析前清理)。"""
        now = time.time()
        with self._tx() as c:
            cur = c.execute(
                "UPDATE todos SET status='archived', updated_at=? WHERE status='open'",
                (now,),
            )
            return cur.rowcount

    # ---- contacts ----

    def upsert_contact(
        self,
        *,
        username: str,
        display: str = "",
        nickname: str = "",
        remark: str = "",
        is_group: bool = False,
    ) -> None:
        now = time.time()
        with self._tx() as c:
            c.execute(
                "INSERT INTO contacts(username,display,nickname,remark,is_group,updated_at) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT(username) DO UPDATE SET "
                "display=excluded.display, nickname=excluded.nickname, "
                "remark=excluded.remark, is_group=excluded.is_group, "
                "updated_at=excluded.updated_at",
                (username, display, nickname, remark, int(is_group), now),
            )

    def get_contact(self, username: str) -> Contact | None:
        with self._tx() as c:
            row = c.execute("SELECT * FROM contacts WHERE username=?", (username,)).fetchone()
        return row_to_contact(row) if row else None

    def all_contacts(self) -> dict[str, Contact]:
        with self._tx() as c:
            rows = c.execute("SELECT * FROM contacts").fetchall()
        return {r["username"]: row_to_contact(r) for r in rows}

    # ---- sessions ----

    def add_session(
        self,
        *,
        window_start: float,
        window_end: float,
        source_wxid: str,
        source_chat: str,
        is_group: bool,
        msg_count: int,
        sender_count: int,
        snippet: str,
    ) -> bool:
        """记录会话摘要。UNIQUE 冲突忽略。返回是否新增。"""
        now = time.time()
        with self._tx() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO sessions "
                "(window_start,window_end,source_wxid,source_chat,is_group,"
                "msg_count,sender_count,snippet,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    window_start,
                    window_end,
                    source_wxid,
                    source_chat,
                    int(is_group),
                    msg_count,
                    sender_count,
                    snippet,
                    now,
                ),
            )
            return cur.rowcount > 0

    def sessions_since(self, ts: float) -> list[Session]:
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM sessions WHERE window_end>=? "
                "ORDER BY window_end DESC, msg_count DESC",
                (ts,),
            ).fetchall()
        return [row_to_session(r) for r in rows]

    # ---- pending files ----

    def add_pending_file(
        self,
        *,
        fingerprint: str,
        file_name: str,
        file_size: int = 0,
        sender: str = "",
        source_chat: str = "",
        source_wxid: str = "",
        source_msg_ts: int = 0,
    ) -> bool:
        now = time.time()
        with self._tx() as c:
            cur = c.execute(
                "INSERT OR IGNORE INTO pending_files "
                "(fingerprint,file_name,file_size,sender,source_chat,source_wxid,"
                "source_msg_ts,status,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    fingerprint,
                    file_name,
                    file_size,
                    sender,
                    source_chat,
                    source_wxid,
                    source_msg_ts,
                    "pending",
                    now,
                ),
            )
            return cur.rowcount > 0

    def list_pending_files(
        self, status: FileStatus = FileStatus.PENDING, limit: int = 100
    ) -> list[FileItem]:
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM pending_files WHERE status=? ORDER BY source_msg_ts DESC LIMIT ?",
                (status.value, limit),
            ).fetchall()
        return [row_to_file(r) for r in rows]

    def count_pending_files(self, *, status: FileStatus | None = FileStatus.PENDING) -> int:
        """精确计数待处理文件。``status=None`` 表示全部文件记录。"""
        with self._tx() as c:
            if status is None:
                row = c.execute("SELECT COUNT(*) AS n FROM pending_files").fetchone()
            else:
                row = c.execute(
                    "SELECT COUNT(*) AS n FROM pending_files WHERE status=?",
                    (status.value,),
                ).fetchone()
        return int(row["n"]) if row else 0

    def set_file_status(self, file_id: int, status: FileStatus) -> None:
        with self._tx() as c:
            c.execute("UPDATE pending_files SET status=? WHERE id=?", (status.value, file_id))
        try:
            from silo.core.events import EventType, get_event_bus

            get_event_bus().publish(EventType.FILES_UPDATED, file_id=file_id, status=status.value)
        except Exception:
            log.debug("FILES_UPDATED 事件发布失败", exc_info=True)

    # ---- messages_seen ----

    def mark_seen(self, fingerprints: Iterable[str]) -> int:
        """批量标记已分析。返回新增数。"""
        fps = list(dict.fromkeys(f for f in fingerprints if f))
        if not fps:
            return 0
        now = time.time()
        with self._tx() as c:
            cur = c.executemany(
                "INSERT OR IGNORE INTO messages_seen(fingerprint,analyzed_at) VALUES(?,?)",
                [(fp, now) for fp in fps],
            )
            return cur.rowcount

    def filter_unseen(self, fingerprints: list[str]) -> list[str]:
        """从给定指纹列表中筛出未分析过的。"""
        if not fingerprints:
            return []
        placeholders = ",".join("?" * len(fingerprints))
        with self._tx() as c:
            rows = c.execute(
                f"SELECT fingerprint FROM messages_seen WHERE fingerprint IN ({placeholders})",
                fingerprints,
            ).fetchall()
        seen = {r["fingerprint"] for r in rows}
        return [f for f in fingerprints if f not in seen]

    # ---- run log ----

    def log_run(self, run: RunRecord) -> None:
        """记录一次刷新运行。"""
        with self._tx() as c:
            c.execute(
                "INSERT INTO run_log(started_at,finished_at,ok,run_status,window_start,"
                "window_end,msgs_fetched,todos_added,files_added,errors,note) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run.started_at,
                    run.finished_at,
                    int(run.ok),
                    run.status.value,
                    run.window_start,
                    run.window_end,
                    run.msgs_fetched,
                    run.todos_added,
                    run.files_added,
                    run.errors[:2000],
                    run.note[:500],
                ),
            )

    def recent_runs(self, limit: int = 10) -> list[RunRecord]:
        with self._tx() as c:
            rows = c.execute(
                "SELECT * FROM run_log ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [row_to_run(r) for r in rows]

    # ---- chat weights (反馈学习) ----

    def get_chat_weight(self, username: str) -> float:
        """获取会话权重 (0-100), 不存在返回默认值。"""
        with self._tx() as c:
            row = c.execute(
                "SELECT weight FROM chat_weights WHERE username=?", (username,)
            ).fetchone()
        if row is None:
            return 20.0 if "@chatroom" in username else 60.0
        return float(row["weight"])

    def get_all_chat_weights(self) -> dict[str, ChatWeight]:
        with self._tx() as c:
            rows = c.execute("SELECT * FROM chat_weights").fetchall()
        return {r["username"]: row_to_weight(r) for r in rows}

    def upsert_chat_weight(self, weight: ChatWeight) -> None:
        now = time.time()
        with self._tx() as c:
            c.execute(
                "INSERT INTO chat_weights(username,display,is_group,weight,"
                "dismiss_count,done_count,updated_at) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(username) DO UPDATE SET display=excluded.display, "
                "is_group=excluded.is_group, weight=excluded.weight, "
                "updated_at=excluded.updated_at",
                (
                    weight.username,
                    weight.display,
                    int(weight.is_group),
                    weight.weight,
                    weight.dismiss_count,
                    weight.done_count,
                    now,
                ),
            )

    def adjust_chat_weight(
        self,
        username: str,
        delta: float,
        *,
        dismiss: bool = False,
        done: bool = False,
    ) -> float:
        """调整会话权重 (反馈学习)。返回调整后的权重。

        这是 feedback 层应调用的公开 API (修复原项目越权问题)。
        """
        now = time.time()
        with self._tx() as c:
            row = c.execute(
                "SELECT weight, dismiss_count, done_count FROM chat_weights WHERE username=?",
                (username,),
            ).fetchone()
            if row is None:
                base = 20.0 if "@chatroom" in username else 60.0
                new_weight = max(0.0, min(100.0, base + delta))
                c.execute(
                    "INSERT INTO chat_weights(username,weight,dismiss_count,"
                    "done_count,updated_at) VALUES(?,?,?,?,?)",
                    (
                        username,
                        new_weight,
                        1 if dismiss else 0,
                        1 if done else 0,
                        now,
                    ),
                )
                return new_weight
            new_weight = float(max(0.0, min(100.0, row["weight"] + delta)))
            c.execute(
                "UPDATE chat_weights SET weight=?, dismiss_count=?, done_count=?, "
                "updated_at=? WHERE username=?",
                (
                    new_weight,
                    row["dismiss_count"] + (1 if dismiss else 0),
                    row["done_count"] + (1 if done else 0),
                    now,
                    username,
                ),
            )
            return new_weight

    # ---- feedback rules ----

    def add_feedback(
        self,
        *,
        source_wxid: str,
        text_pattern: str,
        action: str,
        sender_id: str = "",
    ) -> None:
        """记录反馈 (忽略/完成)。相同模式 count++。

        Args:
            source_wxid: 会话 wxid。
            text_pattern: 归一化的文本模式。
            action: "dismiss" 或 "done"。
            sender_id: 发送人 id (v3 新增, 用于发送人画像)。空表示未提供。
        """
        now = time.time()
        with self._tx() as c:
            c.execute(
                "INSERT INTO feedback_rules(source_wxid,sender_id,text_pattern,action,"
                "count,created_at,updated_at) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(source_wxid,text_pattern,action) DO UPDATE SET "
                "count=count+1, updated_at=excluded.updated_at, "
                "sender_id=excluded.sender_id",
                (source_wxid, sender_id, text_pattern, action, 1, now, now),
            )

    def get_feedback_rules(self, source_wxid: str = "") -> list[FeedbackRule]:
        """获取反馈规则 (用于分析时降权)。"""
        with self._tx() as c:
            if source_wxid:
                rows = c.execute(
                    "SELECT * FROM feedback_rules WHERE source_wxid=? OR source_wxid=''",
                    (source_wxid,),
                ).fetchall()
            else:
                rows = c.execute("SELECT * FROM feedback_rules").fetchall()
        return [row_to_feedback(r) for r in rows]

    def get_dismiss_patterns(self, source_wxid: str = "") -> set[str]:
        """获取被忽略的文本模式集合。"""
        return {
            r.text_pattern for r in self.get_feedback_rules(source_wxid) if r.action == "dismiss"
        }

    def get_sender_feedback_stats(
        self, sender_id: str, source_wxid: str = ""
    ) -> dict[str, int]:
        """查询某发送人的反馈统计 (dismiss/done 计数)。

        用于发送人画像 (trust_score 计算), 让 importance 层能对低可信
        发送人的消息降权。

        Args:
            sender_id: 发送人 id。
            source_wxid: 可选, 限定会话; 空则跨所有会话聚合。

        Returns:
            ``{"dismiss": int, "done": int}``。
        """
        if not sender_id:
            return {"dismiss": 0, "done": 0}
        with self._tx() as c:
            if source_wxid:
                rows = c.execute(
                    "SELECT action, COALESCE(SUM(count), 0) AS total FROM feedback_rules "
                    "WHERE sender_id=? AND source_wxid=? GROUP BY action",
                    (sender_id, source_wxid),
                ).fetchall()
            else:
                rows = c.execute(
                    "SELECT action, COALESCE(SUM(count), 0) AS total FROM feedback_rules "
                    "WHERE sender_id=? GROUP BY action",
                    (sender_id,),
                ).fetchall()
        result = {"dismiss": 0, "done": 0}
        for row in rows:
            action = row["action"] if "action" in row.keys() else row[0]
            total = row["total"] if "total" in row.keys() else row[1]
            if action in result:
                result[action] = int(total or 0)
        return result


__all__ = ["Repository"]
