"""Agent 工具集: 微信消息/文件/待办的检索能力。

每个工具返回 LLM 友好的 dict 列表 (而非 RawMessage), 便于直接序列化为
tool message 喂回 LLM。

工具列表:
    - search_messages: 跨会话关键词搜索微信消息 (含 zstd 解压)
    - search_files: 搜索待处理文件 + 历史文件消息
    - list_todos: 查询现有待办
    - get_message_context: 获取某会话某时间点的上下文消息

实现复用 message_parser 的解压/解析/联系人映射函数, 不引入新依赖。
"""

from __future__ import annotations

import logging
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from silo.platform.paths import cache_dir

if TYPE_CHECKING:
    from silo.core.repository import Repository

log = logging.getLogger(__name__)

ToolResult = dict[str, Any]

# 搜索性能限制
_MAX_TABLES_PER_DB = 600  # 每个 message_N.db 最多扫多少张表
_PER_TABLE_LIMIT = 30  # 每张表最多返回多少条匹配
_TOTAL_LIMIT = 50  # 单次搜索总上限
_TEXT_TRUNCATE = 300  # 每条消息文本截断长度 (喂给 LLM)


def _coerce_int(value: object, default: int, *, min_value: int = 1, max_value: int = 200) -> int:
    """把 LLM 传来的数字参数兜底成安全整数。"""
    try:
        n = int(value) if isinstance(value, int | float | str) else default
    except (TypeError, ValueError):
        n = default
    return max(min_value, min(max_value, n))


def _message_parser() -> Any:
    """懒加载微信消息解析器, 避免 list_todos 等工具被微信依赖拖垮。"""
    from silo.datasources.wechat import message_parser

    return message_parser


def _get_decrypted_dir() -> Path:
    """获取解密产物目录。"""
    return cache_dir() / "wechat_decrypted"


def _format_time(ts: int) -> str:
    """timestamp -> 'MM-DD HH:MM' 简短格式 (给 LLM 看)。"""
    if not ts:
        return ""
    try:
        t = time.localtime(ts)
        return f"{t.tm_year}-{t.tm_mon:02d}-{t.tm_mday:02d} {t.tm_hour:02d}:{t.tm_min:02d}"
    except Exception:
        return str(ts)


def search_messages(
    keyword: str,
    *,
    days_back: int = 7,
    chat_name: str | None = None,
    limit: int = _TOTAL_LIMIT,
) -> list[ToolResult]:
    """跨会话搜索微信消息 (关键词子串匹配, 含 zstd 解压)。

    Args:
        keyword: 搜索关键词 (中文子串匹配)。
        days_back: 回看天数 (从现在往前)。
        chat_name: 可选会话名过滤 (模糊匹配 wxid / display)。
        limit: 返回上限。

    Returns:
        LLM 友好的 dict 列表::

            [{"chat": "群名", "sender": "张三", "time": "06-15 14:30",
              "text": "消息内容..."}]
    """
    keyword = str(keyword or "")
    days_back = _coerce_int(days_back, 7, min_value=1, max_value=365)
    limit = _coerce_int(limit, _TOTAL_LIMIT, min_value=1, max_value=100)
    if chat_name is not None:
        chat_name = str(chat_name)

    if not keyword or not keyword.strip():
        return [{"error": "关键词不能为空"}]

    keyword = keyword.strip()
    decrypted = _get_decrypted_dir()
    msg_dir = decrypted / "message"
    if not msg_dir.exists():
        return [{"error": f"解密消息目录不存在: {msg_dir}。请先运行 silo setup。"}]

    mp = _message_parser()

    # 加载联系人映射 (mtime 缓存: 多次搜索 / 轮询时秒回)
    names = mp.load_names_from_contact_db(decrypted)
    db_storage = _find_db_storage()
    self_username = (
        mp.derive_self_username(str(db_storage), str(db_storage), names) if db_storage else ""
    )

    # md5(wxid) -> (wxid, display, is_group) (复用 helper, 不再手写循环)
    hash_to_wxid = mp.build_hash_to_wxid(names)

    # 会话名过滤预处理
    chat_filter_lower = chat_name.lower().strip() if chat_name else None

    # 时间阈值
    now = int(time.time())
    ts_threshold = now - days_back * 86400

    results: list[ToolResult] = []
    msg_dbs = sorted(
        d for d in msg_dir.glob("message_*.db") if re.fullmatch(r"message_\d+\.db", d.name)
    )

    for db_path in msg_dbs:
        if len(results) >= limit:
            break
        try:
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
        except sqlite3.Error:
            continue

        try:
            id2u = mp.load_name2id_cached(db_path)
            for u in id2u.values():
                names.setdefault(u, u)

            tables_scanned = 0
            for table in mp.iter_msg_tables(conn):
                if tables_scanned >= _MAX_TABLES_PER_DB:
                    break
                tables_scanned += 1

                table_hash = table[4:]  # 去 'Msg_'
                info = hash_to_wxid.get(table_hash)
                if info is None:
                    continue
                wxid, display, is_group = info

                # 会话名过滤
                if chat_filter_lower:  # noqa: SIM102
                    if (
                        chat_filter_lower not in wxid.lower()
                        and chat_filter_lower not in display.lower()
                    ):
                        continue

                try:
                    rows = conn.execute(
                        f"SELECT local_id, local_type, create_time, real_sender_id, "
                        f"message_content, WCDB_CT_message_content "
                        f"FROM [{table}] "
                        f"WHERE create_time >= ?",
                        (ts_threshold,),
                    ).fetchall()
                except sqlite3.Error:
                    continue

                for row in rows:
                    if len(results) >= limit:
                        break
                    # 解压消息内容
                    ct_val = row["WCDB_CT_message_content"] or 0
                    raw_text = mp.decompress(row["message_content"], ct_val)
                    if not raw_text:
                        continue

                    # 子串匹配 (关键词在解压后的明文里)
                    if keyword.lower() not in raw_text.lower():
                        continue

                    # 渲染发送者
                    sender_display = ""
                    if is_group:
                        sender_display, clean_text = mp.parse_group_sender(raw_text)
                        text = clean_text or raw_text
                    else:
                        sender_id = id2u.get(row["real_sender_id"], "")
                        sender_display = (
                            "我" if sender_id == self_username else (display or sender_id)
                        )
                        text = raw_text

                    # 渲染文本 (各消息类型)
                    try:
                        rendered = mp.render_text(
                            row["local_type"],
                            text,
                            is_group,
                            display,
                            self_username,
                            names,
                        )
                    except Exception:
                        rendered = text
                    if not rendered:
                        rendered = text[:_TEXT_TRUNCATE]
                    rendered = rendered[:_TEXT_TRUNCATE]

                    results.append(
                        {
                            "chat": display or wxid,
                            "sender": sender_display or "未知",
                            "time": _format_time(row["create_time"]),
                            "text": rendered,
                            "_ts": row["create_time"],
                        }
                    )
        finally:
            conn.close()

        if len(results) >= limit:
            break

    # 按时间降序 (最新在前), 统一截取
    results.sort(key=lambda r: r.get("_ts", 0), reverse=True)
    for r in results:
        r.pop("_ts", None)  # 清理内部字段

    log.info("search_messages('%s', days=%d): %d 条匹配", keyword, days_back, len(results))
    return results[:limit] if results else [{"info": f"未找到包含 '{keyword}' 的消息"}]


def search_files(
    keyword: str = "",
    *,
    repo: Repository | None = None,
    limit: int = 20,
) -> list[ToolResult]:
    """搜索文件: silo 的 pending_files (待处理) + 微信 type=49 文件消息。

    Args:
        keyword: 文件名/发送者关键词 (空 = 列出全部待处理)。
        repo: Repository 实例 (查 pending_files)。
        limit: 返回上限。

    Returns:
        [{"name": "报告.pdf", "size": "2.1MB", "sender": "张三", "chat": "群名", "status": "pending"}]
    """
    results: list[ToolResult] = []
    keyword = str(keyword or "")
    limit = _coerce_int(limit, 20, min_value=1, max_value=100)
    kw_lower = keyword.lower().strip() if keyword else ""

    # 1. silo pending_files
    if repo is not None:
        try:
            files = repo.list_pending_files(limit=limit * 2)
            for f in files:
                name = f.file_name or ""
                sender = f.sender or ""
                if kw_lower and kw_lower not in name.lower() and kw_lower not in sender.lower():
                    continue
                results.append(
                    {
                        "name": name,
                        "size": f.size_human,
                        "sender": sender,
                        "chat": f.source_chat or "",
                        "status": f.status.value,
                        "time": _format_time(f.source_msg_ts),
                    }
                )
                if len(results) >= limit:
                    return results
        except Exception:
            log.debug("search_files 查 pending_files 失败", exc_info=True)

    # 2. type=49 文件消息 (从解密 db)
    if len(results) < limit:
        decrypted = _get_decrypted_dir()
        msg_dir = decrypted / "message"
        if msg_dir.exists():
            kw_filter = kw_lower or None
            for d in _scan_file_messages(msg_dir, kw_filter, limit - len(results)):
                results.append(d)
                if len(results) >= limit:
                    break

    return results[:limit] if results else [{"info": "未找到匹配的文件"}]


def _scan_file_messages(msg_dir: Path, kw_filter: str | None, limit: int) -> list[ToolResult]:
    """从解密 db 扫描 type=49 文件消息。"""
    mp = _message_parser()
    results: list[ToolResult] = []
    names = mp.load_names_from_contact_db(msg_dir.parent)
    # file 搜索只需 (wxid, display), 复用 helper 后取前两列
    hash_to_wxid = {
        h: (wxid, display) for h, (wxid, display, _g) in mp.build_hash_to_wxid(names).items()
    }

    for db_path in sorted(msg_dir.glob("message_*.db")):
        if len(results) >= limit:
            break
        if not re.fullmatch(r"message_\d+\.db", db_path.name):
            continue
        try:
            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
        except sqlite3.Error:
            continue
        try:
            id2u = mp.load_name2id_cached(db_path)
            for table in mp.iter_msg_tables(conn):
                if len(results) >= limit:
                    break
                table_hash = table[4:]
                info = hash_to_wxid.get(table_hash)
                if info is None:
                    continue
                wxid, display = info
                try:
                    rows = conn.execute(
                        f"SELECT message_content, WCDB_CT_message_content, "
                        f"create_time, real_sender_id FROM [{table}] "
                        f"WHERE local_type = 49 ORDER BY create_time DESC LIMIT 20"
                    ).fetchall()
                except sqlite3.Error:
                    continue
                for row in rows:
                    ct_val = row["WCDB_CT_message_content"] or 0
                    raw = mp.decompress(row["message_content"], ct_val)
                    fname, fsize = mp.parse_file_message(raw)
                    if kw_filter and kw_filter not in fname.lower():
                        continue
                    if not fname:
                        continue
                    results.append(
                        {
                            "name": fname,
                            "size": str(fsize) if fsize else "",
                            "sender": id2u.get(row["real_sender_id"], ""),
                            "chat": display or wxid,
                            "time": _format_time(row["create_time"]),
                        }
                    )
                    if len(results) >= limit:
                        break
        finally:
            conn.close()
    return results


def list_todos(
    status: str = "open",
    *,
    repo: Repository | None = None,
    limit: int = 30,
) -> list[ToolResult]:
    """查询现有待办。

    Args:
        status: "open" / "done" / "dismissed" / "all"。
        repo: Repository 实例。
        limit: 返回上限。

    Returns:
        [{"title": "...", "priority": 2, "detail": "...", "due_hint": "...", "source_chat": "..."}]
    """
    if repo is None:
        return [{"error": "Repository 不可用"}]

    from silo.core.models import TodoStatus

    status_map = {
        "open": (TodoStatus.OPEN,),
        "done": (TodoStatus.DONE,),
        "dismissed": (TodoStatus.DISMISSED,),
        "all": None,
    }
    status_key = str(status or "open").lower()
    status_filter = status_map.get(status_key, (TodoStatus.OPEN,))
    limit = _coerce_int(limit, 30, min_value=1, max_value=100)

    try:
        todos = repo.list_todos(status=status_filter, limit=limit)
    except Exception:
        log.debug("list_todos 失败", exc_info=True)
        return [{"error": "查询待办失败"}]

    if not todos:
        return [{"info": f"没有 {status} 状态的待办"}]

    return [
        {
            "id": t.id,
            "title": t.title,
            "priority": int(t.priority),
            "detail": (t.detail or "")[:150],
            "due_hint": t.due_hint or "",
            "due_at": _format_time(int(t.due_at)) if t.due_at else "",
            "source_chat": t.source_chat or "",
            "sender": t.source_sender or "",
            "time": _format_time(t.source_msg_ts),
            "confidence": round(t.confidence, 2),
        }
        for t in todos
    ]


def get_message_context(
    chat_name: str,
    *,
    around_date: str = "",
    count: int = 20,
    data_sources: list[Any] | None = None,
) -> list[ToolResult]:
    """获取某会话的上下文消息。

    Args:
        chat_name: 会话名 (模糊匹配 display)。
        around_date: 可选日期 (如 "06-15", 围绕这天)。
        count: 消息条数。
        data_sources: DataSource 列表 (用 fetch_context)。

    Returns:
        [{"chat": "...", "sender": "...", "time": "...", "text": "..."}]
    """
    chat_name = str(chat_name or "")
    around_date = str(around_date or "")
    count = _coerce_int(count, 20, min_value=1, max_value=100)

    if not data_sources:
        return search_messages(chat_name, days_back=30, chat_name=chat_name, limit=count)
    if not chat_name.strip():
        return [{"error": "会话名不能为空"}]

    # 解析日期 -> timestamp
    around_ts = 0
    if around_date:
        try:
            now = datetime.now().astimezone()
            for fmt in ("%Y-%m-%d", "%m-%d"):
                try:
                    parsed = datetime.strptime(around_date, fmt).replace(tzinfo=now.tzinfo)
                    if fmt == "%m-%d":
                        parsed = parsed.replace(year=now.year)
                    around_ts = int(parsed.timestamp())
                    break
                except ValueError:
                    continue
        except Exception:
            log.debug("日期解析失败", exc_info=True)
    if around_ts == 0:
        around_ts = int(time.time())

    # 找匹配的 chat_id
    for ds in data_sources:
        try:
            for contact in ds.list_contacts():
                if chat_name.lower() in (contact.id.lower(), contact.display.lower()):
                    msgs = ds.fetch_context(
                        chat_id=contact.id,
                        around_timestamp=around_ts,
                        count=count,
                    )
                    return [
                        {
                            "chat": contact.display,
                            "sender": m.sender_display,
                            "time": _format_time(m.timestamp),
                            "text": (m.text or m.raw_content or "")[:_TEXT_TRUNCATE],
                        }
                        for m in msgs
                    ]
        except Exception:
            log.debug("get_message_context 遍历数据源失败", exc_info=True)
            continue

    return [{"error": f"未找到会话 '{chat_name}'"}]


def _find_db_storage() -> Path | None:
    """从 config 找 db_storage 目录 (用于 derive_self_username)。"""
    try:
        from silo.core.config import load_settings

        for entry in load_settings().datasources:
            if entry.backend == "wechat":
                db_dir = getattr(entry, "db_dir", "")
                if db_dir:
                    return Path(db_dir)
    except Exception:
        log.debug("查找 db_storage 失败", exc_info=True)
    return None


__all__ = [
    "get_message_context",
    "list_todos",
    "search_files",
    "search_messages",
]
