"""测试用 mock 微信解密数据库构造器。

从原项目 ``_integration_test.py`` 移植, 完整复现微信 4.x 解密后的 schema:
- contact.db (contact 表 + 群表)
- message_N.db (Msg_<md5(wxid)> 表 + Name2Id 表)
- zstd 压缩的 message_content
- 群消息 sender 前缀
- type=49 文件 XML

用于 :mod:`message_parser` 和 :mod:`backend` 的集成测试,
不依赖真实微信或解密。
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import zstandard as zstd


def md5_hex(s: str) -> str:
    """计算字符串的 md5 hex (用于表名)。"""
    return hashlib.md5(s.encode()).hexdigest()


def make_zstd_bytes(text: str) -> bytes:
    """把文本 zstd 压缩为 bytes (模拟 WCDB_CT_message_content=4)。"""
    return zstd.ZstdCompressor().compress(text.encode("utf-8"))


def build_mock_decrypted_db(
    root: Path,
    *,
    self_wxid: str = "wxid_self_abc",
    contacts: dict[str, dict] | None = None,
    messages: list[dict] | None = None,
) -> Path:
    """构造一个完整的 mock 解密数据库目录。

    Args:
        root: 根目录 (会创建 contact/ 和 message/ 子目录)
        self_wxid: 自己的 wxid (用于推导)
        contacts: {wxid: {nick_name, remark, is_group}} 联系人
        messages: [{chat_wxid, sender_wxid, type, content, timestamp}] 消息列表

    Returns:
        root 路径。

    默认数据 (contacts/messages 为 None 时):
        - 张三 (私聊), 含 1 条文本消息
        - 工作群 (群聊), 含 2 条消息
        - 含一个 type=49 文件消息
    """
    root = Path(root)
    contacts = contacts or _default_contacts()
    messages = messages or _default_messages(self_wxid)

    # ---- contact.db ----
    contact_dir = root / "contact"
    contact_dir.mkdir(parents=True, exist_ok=True)
    contact_db = contact_dir / "contact.db"

    conn = sqlite3.connect(contact_db)
    try:
        conn.execute(
            """CREATE TABLE contact (
                username TEXT,
                nick_name TEXT,
                remark TEXT,
                local_type INTEGER DEFAULT 0
            )"""
        )
        for wxid, info in contacts.items():
            local_type = 1  # 普通联系人
            conn.execute(
                "INSERT INTO contact (username, nick_name, remark, local_type) VALUES (?, ?, ?, ?)",
                (wxid, info.get("nick_name", ""), info.get("remark", ""), local_type),
            )
        conn.commit()
    finally:
        conn.close()

    # ---- message_0.db ----
    msg_dir = root / "message"
    msg_dir.mkdir(parents=True, exist_ok=True)
    msg_db = msg_dir / "message_0.db"

    conn = sqlite3.connect(msg_db)
    try:
        # Name2Id 表
        conn.execute(
            """CREATE TABLE Name2Id (
                user_name TEXT
            )"""
        )
        # 收集所有出现的 sender_wxid
        all_wxids = set(contacts.keys())
        all_wxids.add(self_wxid)
        for msg in messages:
            if msg.get("sender_wxid"):
                all_wxids.add(msg["sender_wxid"])
            if msg.get("chat_wxid"):
                all_wxids.add(msg["chat_wxid"])
        # rowid 从 1 开始 (Name2Id 用 rowid 作为 id)
        for _i, wxid in enumerate(sorted(all_wxids), 1):
            conn.execute("INSERT INTO Name2Id (user_name) VALUES (?)", (wxid,))
        # 同时插入自己 (rowid 必须可查)
        wxid_to_rowid = {}
        rows = conn.execute("SELECT rowid, user_name FROM Name2Id").fetchall()
        for rowid, uname in rows:
            wxid_to_rowid[uname] = rowid

        # 为每个 chat_wxid 创建 Msg_<md5> 表
        chats: dict[str, list[dict]] = {}
        for msg in messages:
            chats.setdefault(msg["chat_wxid"], []).append(msg)

        for chat_wxid, chat_msgs in chats.items():
            table_hash = md5_hex(chat_wxid)
            table_name = f"Msg_{table_hash}"
            conn.execute(
                f"""CREATE TABLE [{table_name}] (
                    local_id INTEGER,
                    local_type INTEGER,
                    create_time INTEGER,
                    real_sender_id INTEGER,
                    message_content BLOB,
                    WCDB_CT_message_content INTEGER DEFAULT 0
                )"""
            )
            for i, msg in enumerate(chat_msgs, 1):
                content, ct = _build_content(msg, contacts)
                sender_rowid = wxid_to_rowid.get(msg.get("sender_wxid", ""), 0)
                conn.execute(
                    f"INSERT INTO [{table_name}] "
                    f"(local_id, local_type, create_time, real_sender_id, "
                    f"message_content, WCDB_CT_message_content) VALUES (?, ?, ?, ?, ?, ?)",
                    (i, msg.get("type", 1), msg.get("timestamp", 0), sender_rowid, content, ct),
                )
        conn.commit()
    finally:
        conn.close()

    return root


def _default_contacts() -> dict[str, dict]:
    """默认联系人数据。"""
    return {
        "wxid_zhangsan": {"nick_name": "张三", "remark": "老张"},
        "12345@chatroom": {"nick_name": "工作群", "remark": ""},
        "wxid_lisi": {"nick_name": "李四", "remark": ""},
    }


def _default_messages(self_wxid: str) -> list[dict]:
    """默认消息数据。"""
    return [
        # 张三私聊: 文本 + 文件
        {
            "chat_wxid": "wxid_zhangsan",
            "sender_wxid": "wxid_zhangsan",
            "type": 1,
            "text": "明天10点前把报告发我",
            "timestamp": 1_700_000_100,
        },
        {
            "chat_wxid": "wxid_zhangsan",
            "sender_wxid": "wxid_zhangsan",
            "type": 49,
            "file_name": "季度总结.docx",
            "file_size": 102400,
            "timestamp": 1_700_000_200,
        },
        # 工作群: 群消息 (带 sender 前缀)
        {
            "chat_wxid": "12345@chatroom",
            "sender_wxid": "wxid_lisi",
            "type": 1,
            "text": "周五前提交报名表",
            "is_group": True,
            "timestamp": 1_700_000_300,
        },
        {
            "chat_wxid": "12345@chatroom",
            "sender_wxid": self_wxid,
            "type": 1,
            "text": "收到",
            "is_group": True,
            "timestamp": 1_700_000_400,
        },
    ]


def _build_content(msg: dict, contacts: dict[str, dict]) -> tuple[bytes, int]:
    """构造 message_content + WCDB_CT 标志。

    群消息: 加 sender_wxid:\\n 前缀
    type=49 文件: appmsg XML
    其他: 纯文本 zstd 压缩 (ct=4)
    """
    is_group = msg.get("is_group", False)
    sender = msg.get("sender_wxid", "")
    msg_type = msg.get("type", 1)

    if msg_type == 49:  # 文件/链接
        fname = msg.get("file_name", "")
        fsize = msg.get("file_size", 0)
        xml = f"""<msg><appmsg><title>{fname}</title><type>6</type><appattach><totallen>{fsize}</totallen></appattach></appmsg></msg>"""
        text = xml
    else:
        text = msg.get("text", "")

    if is_group and sender:
        # 群消息: "sender_wxid:\n" + body
        full = f"{sender}:\n{text}"
    else:
        full = text

    # zstd 压缩
    return make_zstd_bytes(full), 4


__all__ = [
    "build_mock_decrypted_db",
    "make_zstd_bytes",
    "md5_hex",
]
