"""``silo.datasources.manual.backend`` 测试。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from silo.datasources.base import HealthStatus, MessageType
from silo.datasources.manual.backend import ManualDataSource


@pytest.mark.unit
def test_health_check_no_files(tmp_path: Path) -> None:
    """无文件时健康检查 WARNING。"""
    ds = ManualDataSource({"import_dir": str(tmp_path)})
    report = ds.health_check()
    assert report.status == HealthStatus.WARNING


@pytest.mark.unit
def test_health_check_with_files(tmp_path: Path) -> None:
    """有文件时健康检查 OK。"""
    (tmp_path / "data.json").write_text("[]", encoding="utf-8")
    ds = ManualDataSource({"import_dir": str(tmp_path)})
    report = ds.health_check()
    assert report.status == HealthStatus.OK


@pytest.mark.unit
def test_read_ndjson(tmp_path: Path) -> None:
    """读取 NDJSON 文件。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": 1_000_000,
                        "chat_id": "c1",
                        "chat_display": "张三",
                        "sender_id": "s1",
                        "sender_display": "李四",
                        "msg_type": "text",
                        "text": "你好",
                    }
                ),
                json.dumps(
                    {
                        "timestamp": 1_000_001,
                        "chat_id": "c1",
                        "chat_display": "张三",
                        "sender_id": "me",
                        "sender_display": "我",
                        "msg_type": "text",
                        "text": "收到",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds._read_all_messages()
    assert len(msgs) == 2
    assert msgs[0].text == "你好"
    assert msgs[1].sender_display == "我"


@pytest.mark.unit
def test_read_csv(tmp_path: Path) -> None:
    """读取 CSV 文件。"""
    f = tmp_path / "msgs.csv"
    f.write_text(
        "timestamp,chat_id,chat_display,sender_id,sender_display,msg_type,text\n"
        "1000,c1,张三,s1,李四,text,你好\n"
        "1001,c1,张三,me,我,text,收到\n",
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds._read_all_messages()
    assert len(msgs) == 2
    assert msgs[0].chat_display == "张三"


@pytest.mark.unit
def test_read_json_array(tmp_path: Path) -> None:
    """读取单个 JSON 数组。"""
    f = tmp_path / "msgs.json"
    f.write_text(
        json.dumps(
            [
                {"timestamp": 1, "chat_id": "c1", "text": "hi", "sender_id": "s1"},
                {"timestamp": 2, "chat_id": "c1", "text": "yo", "sender_id": "s1"},
            ]
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds._read_all_messages()
    assert len(msgs) == 2


@pytest.mark.unit
def test_fetch_incremental_filters_by_time(tmp_path: Path) -> None:
    """增量读取按时间窗口过滤。"""
    import time

    f = tmp_path / "msgs.jsonl"
    now = int(time.time())
    f.write_text(
        "\n".join(
            [
                json.dumps(
                    {"timestamp": now - 1000, "chat_id": "c1", "text": "old", "sender_id": "s"}
                ),
                json.dumps(
                    {"timestamp": now - 10, "chat_id": "c1", "text": "new", "sender_id": "s"}
                ),
            ]
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    windows, cursor = ds.fetch_incremental(cursor=None, lookback_seconds=60)
    assert cursor > 0
    assert len(windows) == 1
    assert windows[0].msg_count == 1  # 只有 new 在窗口内
    assert windows[0].messages[0].text == "new"


@pytest.mark.unit
def test_fetch_incremental_aggregates_by_chat(tmp_path: Path) -> None:
    """不同会话的消息聚合成不同 ChatWindow。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": 999999999,
                        "chat_id": "c1",
                        "chat_display": "A",
                        "text": "a",
                        "sender_id": "s",
                    }
                ),
                json.dumps(
                    {
                        "timestamp": 999999999,
                        "chat_id": "c2",
                        "chat_display": "B",
                        "text": "b",
                        "sender_id": "s",
                    }
                ),
                json.dumps(
                    {
                        "timestamp": 999999999,
                        "chat_id": "c1",
                        "chat_display": "A",
                        "text": "a2",
                        "sender_id": "s",
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    # 用大 lookback 让所有消息都在窗口
    windows, _ = ds.fetch_incremental(cursor=None, lookback_seconds=10**9)
    by_chat = {w.chat_id: w for w in windows}
    assert len(by_chat) == 2
    assert by_chat["c1"].msg_count == 2
    assert by_chat["c2"].msg_count == 1


@pytest.mark.unit
def test_list_contacts(tmp_path: Path) -> None:
    """从消息提取联系人。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        json.dumps(
            {"timestamp": 1, "chat_id": "c1", "chat_display": "张三", "text": "x", "sender_id": "s"}
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    contacts = list(ds.list_contacts())
    assert len(contacts) == 1
    assert contacts[0].id == "c1"
    assert contacts[0].display == "张三"


@pytest.mark.unit
def test_message_type_preserved(tmp_path: Path) -> None:
    """msg_type 字段被正确映射到 MessageType。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        json.dumps(
            {"timestamp": 1, "chat_id": "c1", "text": "x", "sender_id": "s", "msg_type": "image"}
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds._read_all_messages()
    assert msgs[0].msg_type == MessageType.IMAGE


@pytest.mark.unit
def test_invalid_msg_skipped(tmp_path: Path) -> None:
    """无效消息被跳过而非崩溃。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        "\n".join(
            [
                "not valid json",
                json.dumps({"text": "missing fields"}),  # 缺 timestamp 等
            ]
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds._read_all_messages()
    # 缺 timestamp 的会默认 0, 仍能创建 (timestamp 默认 0)
    # 但 "not valid json" 被跳过
    assert len(msgs) <= 2


@pytest.mark.unit
def test_context_manager() -> None:
    """支持 with 语法。"""
    with ManualDataSource({}) as ds:
        assert ds._closed is False
    assert ds._closed is True


# ---------------------------------------------------------------------------
# Bug 3 修复: _fetch_context_impl (原默认返回 [], 导致手动导入待办无法查看原文)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fetch_context_returns_messages_around_timestamp(tmp_path: Path) -> None:
    """fetch_context 按 chat_id + 时间窗口返回附近消息。"""
    f = tmp_path / "msgs.jsonl"
    base_ts = 2_000_000
    lines = []
    # chat_id=c1 的 5 条消息, 围绕 base_ts
    for i, offset in enumerate([-600, -300, 0, 300, 600]):
        lines.append(
            json.dumps(
                {
                    "timestamp": base_ts + offset,
                    "chat_id": "c1",
                    "chat_display": "张三",
                    "sender_id": "s1",
                    "sender_display": "李四",
                    "msg_type": "text",
                    "text": f"消息{i}",
                }
            )
        )
    # 另一个会话的消息 (应被过滤)
    lines.append(
        json.dumps(
            {
                "timestamp": base_ts,
                "chat_id": "c2",
                "chat_display": "王五",
                "sender_id": "s2",
                "sender_display": "王五",
                "msg_type": "text",
                "text": "不应出现",
            }
        )
    )
    f.write_text("\n".join(lines), encoding="utf-8")

    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds.fetch_context(chat_id="c1", around_timestamp=base_ts, count=20)

    # 应只返回 c1 的消息, 不含 c2
    assert len(msgs) == 5
    assert all(m.chat_id == "c1" for m in msgs)
    # 按时间升序
    assert msgs == sorted(msgs, key=lambda m: m.timestamp)


@pytest.mark.unit
def test_fetch_context_empty_for_nonexistent_chat(tmp_path: Path) -> None:
    """chat_id 不存在时返回空 (不抛异常)。"""
    f = tmp_path / "msgs.jsonl"
    f.write_text(
        json.dumps(
            {
                "timestamp": 1_000_000,
                "chat_id": "c1",
                "chat_display": "x",
                "sender_id": "s",
                "sender_display": "s",
                "msg_type": "text",
                "text": "hi",
            }
        ),
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds.fetch_context(chat_id="nonexistent", around_timestamp=1_000_000, count=20)
    assert msgs == []


@pytest.mark.unit
def test_fetch_context_respects_count(tmp_path: Path) -> None:
    """count 限制返回条数。"""
    f = tmp_path / "msgs.jsonl"
    base = 3_000_000
    lines = [
        json.dumps(
            {
                "timestamp": base + i * 10,
                "chat_id": "c1",
                "chat_display": "x",
                "sender_id": "s",
                "sender_display": "s",
                "msg_type": "text",
                "text": f"m{i}",
            }
        )
        for i in range(50)
    ]
    f.write_text("\n".join(lines), encoding="utf-8")

    ds = ManualDataSource({"import_file": str(f)})
    msgs = ds.fetch_context(chat_id="c1", around_timestamp=base + 250, count=5)
    assert len(msgs) <= 5


@pytest.mark.unit
def test_fetch_context_invalid_params_return_empty(tmp_path: Path) -> None:
    """无效参数 (空 chat_id / ts<=0) 返回空, 不抛异常。"""
    ds = ManualDataSource({"import_dir": str(tmp_path)})
    assert ds.fetch_context("", 1_000_000, 20) == []
    assert ds.fetch_context("c1", 0, 20) == []
    assert ds.fetch_context("c1", -1, 20) == []
