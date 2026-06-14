"""``silo.datasources.wechat.message_parser`` 测试 (含 mock DB 集成)。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.datasources.base import MessageType
from silo.datasources.wechat import message_parser as mp
from tests.fixtures.mock_wechat_db import build_mock_decrypted_db, make_zstd_bytes


@pytest.mark.unit
def test_decompress_plain() -> None:
    """非压缩 content 直接 decode。"""
    assert mp.decompress("hello", 0) == "hello"
    assert mp.decompress(b"hello", 0) == "hello"


@pytest.mark.unit
def test_decompress_zstd() -> None:
    """zstd 压缩 (ct=4) 正确解压。"""
    original = "你好世界 hello world"
    compressed = make_zstd_bytes(original)
    assert mp.decompress(compressed, 4) == original


@pytest.mark.unit
def test_decompress_none() -> None:
    """None content 返回空字符串。"""
    assert mp.decompress(None, 0) == ""


@pytest.mark.unit
def test_parse_group_sender_with_newline() -> None:
    """群消息 sender:\\n 前缀剥离。"""
    sender, body = mp.parse_group_sender("wxid_abc:\n明天交报告")
    assert sender == "wxid_abc"
    assert body == "明天交报告"


@pytest.mark.unit
def test_parse_group_sender_with_xml() -> None:
    """群消息 sender: 前缀 (XML 内容)。"""
    sender, _body = mp.parse_group_sender('wxid_abc:<?xml version="1.0"?>')
    assert sender == "wxid_abc"


@pytest.mark.unit
def test_parse_group_sender_no_prefix() -> None:
    """无私聊前缀返回 ('', 原文)。"""
    sender, body = mp.parse_group_sender("普通消息")
    assert sender == ""
    assert body == "普通消息"


@pytest.mark.unit
def test_parse_file_message_file_type() -> None:
    """type=6 文件消息提取文件名和大小。"""
    xml = (
        "<msg><appmsg><title>报告.docx</title><type>6</type>"
        "<appattach><totallen>102400</totallen></appattach></appmsg></msg>"
    )
    fname, size = mp.parse_file_message(xml)
    assert fname == "报告.docx"
    assert size == 102400


@pytest.mark.unit
def test_parse_file_message_link_not_file() -> None:
    """非 type=6 的链接消息不返回文件名。"""
    xml = "<msg><appmsg><title>某链接</title><type>5</type></appmsg></msg>"
    fname, size = mp.parse_file_message(xml)
    assert fname == ""
    assert size == 0


@pytest.mark.unit
def test_parse_file_message_invalid_xml() -> None:
    """无效 XML 返回空。"""
    assert mp.parse_file_message("not xml") == ("", 0)
    assert mp.parse_file_message("") == ("", 0)


@pytest.mark.unit
def test_render_text_types() -> None:
    """各类型消息渲染正确。"""
    assert mp.render_text(1, "hi", False, "", "", {}) == "hi"
    assert mp.render_text(3, "", False, "", "", {}) == "[图片]"
    assert mp.render_text(34, "", False, "", "", {}) == "[语音]"
    assert mp.render_text(43, "", False, "", "", {}) == "[视频]"
    assert mp.render_text(47, "", False, "", "", {}) == "[表情]"
    assert mp.render_text(50, "", False, "", "", {}) == "[通话]"
    assert mp.render_text(10002, "", False, "", "", {}) == "[撤回消息]"


@pytest.mark.unit
def test_render_text_file() -> None:
    """文件消息渲染为 [文件] xxx。"""
    xml = "<msg><appmsg><title>doc.pdf</title><type>6</type></appmsg></msg>"
    assert mp.render_text(49, xml, False, "", "", {}) == "[文件] doc.pdf"


@pytest.mark.unit
def test_render_text_link() -> None:
    """链接消息渲染为 [链接] xxx。"""
    xml = "<msg><appmsg><title>某文章</title><type>5</type></appmsg></msg>"
    result = mp.render_text(49, xml, False, "", "", {})
    assert "[链接]" in result


@pytest.mark.unit
def test_message_fingerprint_stable() -> None:
    """相同输入产生相同指纹。"""
    fp1 = mp.message_fingerprint("db", "Msg_x", 1, 1000, "sender")
    fp2 = mp.message_fingerprint("db", "Msg_x", 1, 1000, "sender")
    assert fp1 == fp2
    # 不同输入不同指纹
    fp3 = mp.message_fingerprint("db", "Msg_x", 2, 1000, "sender")
    assert fp1 != fp3


# ---- 集成测试 (用 mock DB) ----


@pytest.mark.integration
def test_load_names_from_mock_db(tmp_path: Path) -> None:
    """从 mock contact.db 加载联系人映射。"""
    build_mock_decrypted_db(tmp_path)
    names = mp.load_names_from_contact_db(tmp_path)
    assert "wxid_zhangsan" in names
    assert names["wxid_zhangsan"] == "老张"  # remark 优先
    assert "12345@chatroom" in names


@pytest.mark.integration
def test_derive_self_username(tmp_path: Path) -> None:
    """推导 self username。"""
    names = {"wxid_self_abc": "我"}
    # 模拟 db_storage 路径
    result = mp.derive_self_username(
        "/path/to/xwechat_files/wxid_self_abc_07ed/db_storage",
        None,
        names,
    )
    assert result == "wxid_self_abc"


@pytest.mark.integration
def test_parse_messages_from_mock_db(tmp_path: Path) -> None:
    """从 mock DB 解析消息端到端 (不调用 Rust 后端)。"""
    import time

    # 构造 mock, 时间在当前窗口内
    now = int(time.time())
    messages = [
        {
            "chat_wxid": "wxid_zhangsan",
            "sender_wxid": "wxid_zhangsan",
            "type": 1,
            "text": "明天10点前把报告发我",
            "timestamp": now - 10,
        },
        {
            "chat_wxid": "wxid_zhangsan",
            "sender_wxid": "wxid_zhangsan",
            "type": 49,
            "file_name": "报告.docx",
            "file_size": 51200,
            "timestamp": now - 5,
        },
    ]
    contacts = {"wxid_zhangsan": {"nick_name": "张三", "remark": "老张"}}
    build_mock_decrypted_db(tmp_path, contacts=contacts, messages=messages)

    # 直接调用 _parse_messages (跳过解密步骤)
    from silo.datasources.wechat.backend import WeChatDataSource

    ds = WeChatDataSource(
        {
            "db_dir": "/fake",
            "passphrase_hex": "",  # 空跳过解密
            "decrypted_dir": str(tmp_path),
        }
    )
    windows = ds._parse_messages(start_ts=now - 100, end_ts=now + 100)

    assert len(windows) >= 1
    zhang_window = next((w for w in windows if w.chat_id == "wxid_zhangsan"), None)
    assert zhang_window is not None
    assert zhang_window.chat_display == "老张"
    assert zhang_window.msg_count == 2
    # 文本消息
    text_msg = next(m for m in zhang_window.messages if m.msg_type == MessageType.TEXT)
    assert "报告" in text_msg.text
    # 文件消息
    file_msg = next(m for m in zhang_window.messages if m.msg_type == MessageType.FILE)
    assert file_msg.file_name == "报告.docx"
    assert file_msg.file_size == 51200  # noqa: PLR2004


@pytest.mark.integration
def test_parse_group_messages_from_mock_db(tmp_path: Path) -> None:
    """群消息 sender 前缀正确剥离。"""
    import time

    now = int(time.time())
    messages = [
        {
            "chat_wxid": "12345@chatroom",
            "sender_wxid": "wxid_lisi",
            "type": 1,
            "text": "周五前提交报名表",
            "is_group": True,
            "timestamp": now - 10,
        },
    ]
    contacts = {"12345@chatroom": {"nick_name": "工作群", "remark": ""}}
    build_mock_decrypted_db(tmp_path, contacts=contacts, messages=messages)

    from silo.datasources.wechat.backend import WeChatDataSource

    ds = WeChatDataSource(
        {
            "db_dir": "/fake",
            "passphrase_hex": "",
            "decrypted_dir": str(tmp_path),
        }
    )
    windows = ds._parse_messages(start_ts=now - 100, end_ts=now + 100)

    group_win = next((w for w in windows if w.chat_id == "12345@chatroom"), None)
    assert group_win is not None
    assert group_win.is_group is True
    assert len(group_win.messages) == 1
    msg = group_win.messages[0]
    # sender 前缀被剥离, text 是纯内容
    assert msg.text == "周五前提交报名表"
    assert msg.sender_id == "wxid_lisi"
