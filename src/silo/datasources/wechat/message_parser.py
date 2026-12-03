"""微信解密后数据库的消息解析 (复用自原项目 ``delta_fetch.py``)。

核心解析逻辑 (逐字保留, 经验证正确):
- zstd 解压 (WCDB_CT_message_content=4)
- 群消息 sender 前缀剥离
- type=49 (appmsg) XML 文件信息提取
- 各类型消息渲染为可读文本
- contact.db 的 username -> 显示名映射

改动 (相对原项目):
- 产出 :class:`silo.datasources.base.RawMessage` (统一模型) 而非旧 Message
- 拆分为多个小函数 (原 674 行单文件 -> 模块化)
- 消息类型用 :class:`MessageType` 枚举

不依赖微信进程或解密代码 —— 只读已解密的明文 SQLite。
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import sqlite3
import threading
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import zstandard as zstd

from silo.datasources.base import MessageType, RawMessage

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# mtime 感知的解析缓存
# ---------------------------------------------------------------------------
# 微信增量轮询 (默认 ~30s) 会反复调用 load_names_from_contact_db /
# load_name2id, 每次都重新打开 SQLite 并扫全表 —— 在 contact.db 很大时
# (几千联系人) 单次开销可观。这里加一层基于 (path, mtime, size) 的轻量
# TTL 缓存: 文件未变化则秒回缓存值, 文件被微信重写 (mtime/size 变了)
# 立即失效重算。线程安全 (silo scheduler + agent 可能并发调用)。

_NAMES_CACHE: dict[tuple[str, int, int], dict[str, str]] = {}
_NAME2ID_CACHE: dict[tuple[str, int, int], dict[int, str]] = {}
_CACHE_LOCK = threading.Lock()


def _cache_key(path: Path) -> tuple[str, int, int] | None:
    """构造缓存键 (path, mtime_ns, size); 文件不存在返回 None。"""
    try:
        st = path.stat()
    except OSError:
        return None
    return (str(path), st.st_mtime_ns, st.st_size)


def clear_parser_cache() -> None:
    """清空解析缓存 (测试 / 配置切换时调用)。"""
    with _CACHE_LOCK:
        _NAMES_CACHE.clear()
        _NAME2ID_CACHE.clear()


# 消息基础类型常量 (微信 4.x)
T_TEXT = 1
T_IMAGE = 3
T_VOICE = 34
T_VIDEO = 43
T_STICKER = 47
T_LOCATION = 48
T_LINK_OR_FILE = 49
T_VOIP = 50
T_SYSTEM = 10000
T_RECALL = 10002

# zstd 解压上下文 (线程安全, 可复用)
_zstd_dctx = zstd.ZstdDecompressor()

# 群消息 content 里 sender 前缀的几种形态
_GROUP_SENDER_RE = re.compile(r"^([A-Za-z0-9_\-@.]+):(\n|<\?xml|<msg|<msglist|<voipmsg|<sysmsg)")

# XML 大小防御上限
_MAX_XML = 200_000


# ---------------------------------------------------------------------------
# 内容解压与渲染 (逐字保留算法)
# ---------------------------------------------------------------------------


def decompress(content: object, ct: int) -> str:
    """解压 zstd (ct==4) 或直接 decode。返回解压后字符串。

    Args:
        content: 原始 message_content (bytes 或 str)。
        ct: WCDB_CT_message_content 标志 (4 = zstd 压缩)。
    """
    if content is None:
        return ""
    if ct == 4 and isinstance(content, bytes | bytearray):
        try:
            return _zstd_dctx.decompress(content).decode("utf-8", errors="replace")
        except Exception:
            return ""
    if isinstance(content, bytes | bytearray):
        try:
            return content.decode("utf-8", errors="replace")
        except Exception:
            return ""
    return content if isinstance(content, str) else ""


def parse_group_sender(content: str) -> tuple[str, str]:
    """群消息 content 剥离 'sender:\\n' 或 'sender:<xml' 前缀。

    Returns:
        ``(sender_username, body)``
    """
    if not content:
        return "", ""
    if ":\n" in content:
        sender, body = content.split(":\n", 1)
        if re.fullmatch(r"[A-Za-z0-9_\-@.]+", sender):
            return sender, body
    m = _GROUP_SENDER_RE.match(content)
    if m:
        sender = m.group(1)
        body = content[len(sender) + 1 :]
        return sender, body
    return "", content


def parse_file_message(content: str) -> tuple[str, int]:
    """从 type=49 (appmsg) 的 XML 提取文件名和大小。

    Returns:
        ``(filename, size)``; 非文件类型返回 ``("", 0)``。
    """
    if not content or "<msg>" not in content:
        return "", 0
    try:
        if len(content) > _MAX_XML:
            content = content[:_MAX_XML]
        root = ET.fromstring(content)
    except ET.ParseError:
        return "", 0

    appmsg = root.find(".//appmsg")
    if appmsg is None:
        appmsg = root if root.tag == "appmsg" else None
    if appmsg is None:
        return "", 0

    title_el = appmsg.find(".//title")
    filename = (title_el.text or "").strip() if title_el is not None and title_el.text else ""

    type_el = appmsg.find(".//type")
    app_type = 0
    if type_el is not None and type_el.text:
        with contextlib.suppress(ValueError):
            app_type = int(type_el.text)

    size = 0
    totallen_el = appmsg.find(".//totallen")
    if totallen_el is None:
        totallen_el = appmsg.find(".//appattach/totallen")
    if totallen_el is not None and totallen_el.text:
        with contextlib.suppress(ValueError):
            size = int(totallen_el.text)

    # 只在确认为文件类型时返回文件名 (app_type=6 是文件)
    if app_type == 6 and filename:
        return filename, size
    return "", 0


def render_text(
    msg_type: int,
    content: str,
    is_group: bool,
    chat_display: str,
    self_username: str,
    names: dict[str, str],
) -> str:
    """把消息渲染成简洁可读文本。"""
    base = msg_type & 0xFFFFFFFF if msg_type > 0xFFFFFFFF else msg_type

    if base == T_TEXT:
        if is_group:
            _, body = parse_group_sender(content)
            return body.strip()
        return content.strip()

    if base == T_LINK_OR_FILE:
        fname, _ = parse_file_message(content)
        if fname:
            return f"[文件] {fname}"
        try:
            root = ET.fromstring(content[:_MAX_XML]) if "<msg>" in content else None
            if root is not None:
                title_el = root.find(".//title")
                if title_el is not None and title_el.text:
                    return f"[链接] {title_el.text.strip()}"
        except ET.ParseError:
            pass
        return "[链接/文件]"

    if base == T_IMAGE:
        return "[图片]"
    if base == T_VOICE:
        return "[语音]"
    if base == T_VIDEO:
        return "[视频]"
    if base == T_STICKER:
        return "[表情]"
    if base == T_LOCATION:
        return "[位置]"
    if base == T_VOIP:
        return "[通话]"
    if base == T_SYSTEM:
        return content.strip()[:100] if content else "[系统消息]"
    if base == T_RECALL:
        return "[撤回消息]"
    return f"[消息类型{base}]"


def _base_type(local_type: int) -> int:
    """取消息基础类型 (剥离高位标志)。"""
    return local_type & 0xFFFFFFFF if local_type > 0xFFFFFFFF else local_type


def _msg_type_enum(base: int) -> MessageType:
    """微信 type -> :class:`MessageType` 映射。"""
    mapping = {
        T_TEXT: MessageType.TEXT,
        T_IMAGE: MessageType.IMAGE,
        T_VOICE: MessageType.VOICE,
        T_VIDEO: MessageType.VIDEO,
        T_STICKER: MessageType.STICKER,
        T_LOCATION: MessageType.LOCATION,
        T_LINK_OR_FILE: MessageType.FILE,
        T_VOIP: MessageType.CALL,
        T_SYSTEM: MessageType.SYSTEM,
        T_RECALL: MessageType.RECALL,
    }
    return mapping.get(base, MessageType.OTHER)


# ---------------------------------------------------------------------------
# 联系人加载 (逐字保留算法)
# ---------------------------------------------------------------------------


def load_names_from_contact_db(
    decrypted_dir: str | Path,
) -> dict[str, str]:
    """从 contact.db 加载 username -> 显示名映射。

    显示名优先级: 备注 > 昵称 > username。

    真实微信 4.x contact 表字段: username, nick_name, remark, local_type, ...
    (注意是 nick_name 不是 nickname)。local_type=3 是群成员记录, 需过滤。
    本函数对 schema 差异做了容错: 先查 PRAGMA table_info 决定可用列。

    结果按 (path, mtime, size) 缓存 —— 增量轮询时 contact.db 通常不变,
    直接秒回缓存, 避免重复扫表。调用方可安全 mutate 返回值 (内部已 copy)。
    """
    contact_db = Path(decrypted_dir) / "contact" / "contact.db"

    # 缓存命中检查
    key = _cache_key(contact_db)
    if key is not None:
        with _CACHE_LOCK:
            cached = _NAMES_CACHE.get(key)
        if cached is not None:
            return dict(cached)  # 防止调用方 mutate 污染缓存

    names = _load_names_uncached(contact_db)

    # 写缓存 (key 为 None 时 = 文件不存在, 不缓存)
    if key is not None:
        with _CACHE_LOCK:
            _NAMES_CACHE[key] = dict(names)
    return names


def _load_names_uncached(contact_db: Path) -> dict[str, str]:
    """实际的 contact.db 读取 (无缓存)。"""
    names: dict[str, str] = {}
    if not contact_db.exists():
        return names

    conn = sqlite3.connect(contact_db)
    conn.row_factory = sqlite3.Row
    try:
        try:
            cols = {row[1] for row in conn.execute("PRAGMA table_info(contact)").fetchall()}
        except sqlite3.Error:
            cols = set()

        nick_col = (
            "nick_name" if "nick_name" in cols else ("nickname" if "nickname" in cols else None)
        )
        has_remark = "remark" in cols
        has_local_type = "local_type" in cols

        if not cols or "username" not in cols:
            return names

        sel = ["username"]
        if nick_col:
            sel.append(nick_col)
        if has_remark:
            sel.append("remark")
        sql = "SELECT " + ", ".join(f"[{c}]" for c in sel) + " FROM contact"
        if has_local_type:
            sql += " WHERE local_type != 3"  # 过滤群成员记录

        try:
            rows = conn.execute(sql).fetchall()
        except sqlite3.Error as e:
            log.warning("查 contact 表失败: %s", e)
            rows = []

        for r in rows:
            uname = r["username"] or ""
            if not uname:
                continue
            nick = (r[nick_col] or "").strip() if nick_col else ""
            remark = (r["remark"] or "").strip() if has_remark else ""
            display = remark or nick or uname
            names[uname] = display

        # 群名兜底: 某些版本在 groupcontact / chatroom 表
        for grp_table in ("groupcontact", "chatroom", "group"):
            try:
                test = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                    (grp_table,),
                ).fetchone()
                if not test:
                    continue
                gcols = {
                    row[1] for row in conn.execute(f"PRAGMA table_info({grp_table})").fetchall()
                }
                g_nick = (
                    "nick_name"
                    if "nick_name" in gcols
                    else (
                        "nickname"
                        if "nickname" in gcols
                        else ("group_name" if "group_name" in gcols else None)
                    )
                )
                if "username" not in gcols and "chatroom" not in gcols:
                    continue
                id_col = "username" if "username" in gcols else "chatroom"
                if g_nick:
                    grp_rows = conn.execute(
                        f"SELECT [{id_col}], [{g_nick}] FROM [{grp_table}]"
                    ).fetchall()
                    for r in grp_rows:
                        uname = r[id_col] or ""
                        if uname:
                            nick = (r[g_nick] or "").strip()
                            if uname not in names or nick:
                                names[uname] = nick or names.get(uname, uname)
                break
            except sqlite3.Error:
                continue
    finally:
        conn.close()

    return names


def load_name2id(conn: sqlite3.Connection) -> dict[int, str]:
    """message_N.db 里的 Name2Id 表: rowid -> username。

    纯函数 (不缓存) —— 用于调用方已持有 connection 的场景。
    热路径 (轮询) 请优先用 :func:`load_name2id_cached`。
    """
    out: dict[int, str] = {}
    try:
        rows = conn.execute("SELECT rowid, user_name FROM Name2Id").fetchall()
    except sqlite3.Error:
        return out
    for rowid, user_name in rows:
        if user_name:
            out[rowid] = user_name
    return out


def load_name2id_cached(db_path: str | Path) -> dict[int, str]:
    """:func:`load_name2id` 的 mtime 感知缓存版本 (按 db 路径)。

    增量轮询时同一个 message_N.db 会被反复打开; Name2Id 表内容稳定,
    缓存命中可省掉一次 SELECT。文件 mtime/size 变化时自动失效。
    """
    path = Path(db_path)
    key = _cache_key(path)
    if key is not None:
        with _CACHE_LOCK:
            cached = _NAME2ID_CACHE.get(key)
        if cached is not None:
            return dict(cached)

    out: dict[int, str] = {}
    try:
        conn = sqlite3.connect(path)
        out = load_name2id(conn)
        conn.close()
    except sqlite3.Error:
        return out

    if key is not None:
        with _CACHE_LOCK:
            _NAME2ID_CACHE[key] = dict(out)
    return out


def build_hash_to_wxid(names: dict[str, str]) -> dict[str, tuple[str, str, bool]]:
    """预建 ``md5(wxid) -> (wxid, display, is_group)`` 反向索引。

    微信 message_N.db 的表名是 ``Msg_<md5(wxid)>``, 解析时需要按表名反查
    会话信息。本函数把 O(n) 的构建集中到一处, 避免在多处热路径里重复。
    """
    out: dict[str, tuple[str, str, bool]] = {}
    for wxid, display in names.items():
        h = hashlib.md5(wxid.encode()).hexdigest()
        out[h] = (wxid, display, wxid.endswith("@chatroom"))
    return out


def iter_msg_tables(conn: sqlite3.Connection) -> Iterator[str]:
    """枚举 db 中所有 Msg_<md5> 表。"""
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'Msg\\_%' ESCAPE '\\'"
        ).fetchall()
    except sqlite3.Error:
        return
    for (name,) in rows:
        if re.fullmatch(r"Msg_[0-9a-f]{32}", name):
            yield name


def derive_self_username(
    wechat_base_dir: str | Path | None,
    wechat_db_dir: str | Path | None,
    names: dict[str, str],
) -> str:
    """从 db_storage 路径推导自己的 wxid。

    路径形如 .../xwechat_files/wxid_btxzomoll4s422_07ed/db_storage
    -> wxid_btxzomoll4s422 (去 4 位 hex 后缀) 或完整名。
    """
    base = str(wechat_base_dir or wechat_db_dir or "")
    base = base.replace("\\", "/").rstrip("/")
    # 如果是 db_storage 路径, 取上一级 (xwechat_files/<wxid_xx>/db_storage -> <wxid_xx>)
    if base.endswith("/db_storage"):
        base = base[: -len("/db_storage")]
    base = base.split("/")[-1] if base else ""
    candidates = [base]
    m = re.fullmatch(r"(.+)_([0-9a-fA-F]{4,})", base)
    if m:
        candidates.insert(0, m.group(1))
    for c in candidates:
        if c and c in names:
            return c
    return candidates[0] if candidates else ""


# ---------------------------------------------------------------------------
# 指纹 (用于消息去重)
# ---------------------------------------------------------------------------


def message_fingerprint(
    db_path: str, table: str, local_id: int, create_time: int, sender: str
) -> str:
    """生成稳定的消息指纹 (sha1)。"""
    h = hashlib.sha1()
    h.update(f"{db_path}|{table}|{local_id}|{create_time}|{sender}".encode())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Row -> RawMessage 转换
# ---------------------------------------------------------------------------


def row_to_raw_message(
    row: sqlite3.Row,
    *,
    db_path: str,
    table: str,
    chat_wxid: str,
    chat_display: str,
    is_group: bool,
    self_username: str,
    names: dict[str, str],
    id2u: dict[int, str],
) -> RawMessage:
    """把 SQLite row 转换为 :class:`RawMessage`。"""
    content = decompress(row["message_content"], row["WCDB_CT_message_content"])
    local_type = row["local_type"]
    base = _base_type(local_type)
    create_time = row["create_time"]

    # 解析发送者
    if is_group:
        sender_uname, body = parse_group_sender(content)
        if not sender_uname:
            sender_uname = id2u.get(row["real_sender_id"], "")
        sender_display = (
            "me"
            if sender_uname == self_username
            else names.get(sender_uname, sender_uname or "群成员")
        )
        render_content = body if base == T_TEXT else content
    else:
        sender_uname = id2u.get(row["real_sender_id"], "")
        is_self = bool(sender_uname and sender_uname == self_username)
        sender_display = "me" if is_self else chat_display
        render_content = content

    text = render_text(local_type, render_content, is_group, chat_display, self_username, names)

    file_name, file_size = "", 0
    if base == T_LINK_OR_FILE:
        file_name, file_size = parse_file_message(render_content)

    return RawMessage(
        source_id=f"{db_path}:{table}:{row['local_id']}",
        fingerprint=message_fingerprint(db_path, table, row["local_id"], create_time, sender_uname),
        timestamp=create_time,
        chat_id=chat_wxid,
        chat_display=chat_display,
        is_group=is_group,
        sender_id=sender_uname,
        sender_display=sender_display,
        msg_type=_msg_type_enum(base),
        text=text,
        raw_content=content,
        file_name=file_name,
        file_size=file_size,
    )


__all__ = [
    "T_IMAGE",
    "T_LINK_OR_FILE",
    "T_LOCATION",
    "T_RECALL",
    "T_STICKER",
    "T_SYSTEM",
    "T_TEXT",
    "T_VIDEO",
    "T_VOICE",
    "T_VOIP",
    "build_hash_to_wxid",
    "clear_parser_cache",
    "decompress",
    "derive_self_username",
    "iter_msg_tables",
    "load_name2id",
    "load_name2id_cached",
    "load_names_from_contact_db",
    "message_fingerprint",
    "parse_file_message",
    "parse_group_sender",
    "render_text",
    "row_to_raw_message",
]
