"""``silo.core._mappers`` 单元测试 (Task 4 新增)。

覆盖全部 7 个 ``row_to_*`` 函数:
- row_to_todo / row_to_contact / row_to_session / row_to_file
- row_to_weight / row_to_feedback / row_to_run

测试用真实 ``sqlite3.Row`` (内存 db + row_factory) 构造数据,
所有连接用 try/finally 确保关闭, 避免 ``ResourceWarning: unclosed database``。
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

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
    RunStatus,
    Session,
    Todo,
    TodoStatus,
)


def _make_row(columns: dict[str, Any]) -> sqlite3.Row:
    """用内存 db 构造一个真实 ``sqlite3.Row``。

    用 try/finally 确保连接关闭, 避免 ResourceWarning。
    ``sqlite3.Row`` 取出后与连接解耦, 可在 close 后继续访问。
    """
    cols = ", ".join(columns.keys())
    placeholders = ", ".join("?" for _ in columns)
    conn = sqlite3.connect(":memory:")
    try:
        conn.row_factory = sqlite3.Row
        conn.execute(f"CREATE TABLE t ({cols});")
        conn.execute(
            f"INSERT INTO t ({cols}) VALUES ({placeholders});",
            tuple(columns.values()),
        )
        return conn.execute("SELECT * FROM t;").fetchone()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# row_to_todo
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_todo_full_row() -> None:
    """完整 Row (含 v2 新列) 正常映射到 Todo, 所有字段保留原值。"""
    row = _make_row(
        {
            "id": 1,
            "fingerprint": "fp1",
            "title": "交报告",
            "detail": "第三章",
            "source_chat": "张三",
            "source_wxid": "wxid_zs",
            "source_sender": "张三",
            "source_sender_id": "sender_1",
            "extracted_from_msg_fp": "msg_fp_1",
            "source_msg_ts": 1700000000,
            "priority": 1,
            "due_hint": "明天下午3点",
            "due_at": 1700100000.0,
            "status": "open",
            "confidence": 0.85,
            "created_at": 1700000000.0,
            "updated_at": 1700001000.0,
            "done_at": None,
        }
    )
    todo = row_to_todo(row)
    assert isinstance(todo, Todo)
    assert todo.id == 1
    assert todo.fingerprint == "fp1"
    assert todo.title == "交报告"
    assert todo.detail == "第三章"
    assert todo.source_chat == "张三"
    assert todo.source_wxid == "wxid_zs"
    assert todo.source_sender == "张三"
    assert todo.source_sender_id == "sender_1"
    assert todo.extracted_from_msg_fp == "msg_fp_1"
    assert todo.source_msg_ts == 1700000000
    assert todo.priority == Priority.HIGH
    assert todo.due_hint == "明天下午3点"
    assert todo.due_at == 1700100000.0
    assert todo.status == TodoStatus.OPEN
    assert todo.confidence == 0.85
    assert todo.created_at == 1700000000.0
    assert todo.updated_at == 1700001000.0
    assert todo.done_at is None


@pytest.mark.unit
def test_row_to_todo_none_optional_fields() -> None:
    """可选字段为 None 时, ``or`` 守卫回退到空字符串/0。"""
    row = _make_row(
        {
            "id": 2,
            "fingerprint": "fp2",
            "title": "任务",
            "detail": None,
            "source_chat": None,
            "source_wxid": None,
            "source_sender": None,
            "source_sender_id": "sid",
            "extracted_from_msg_fp": "mfp",
            "source_msg_ts": None,
            "priority": 3,
            "due_hint": None,
            "due_at": None,
            "status": "done",
            "confidence": 0.5,
            "created_at": 1700000000.0,
            "updated_at": 1700001000.0,
            "done_at": 1700002000.0,
        }
    )
    todo = row_to_todo(row)
    assert todo.detail == ""
    assert todo.source_chat == ""
    assert todo.source_wxid == ""
    assert todo.source_sender == ""
    assert todo.source_msg_ts == 0
    assert todo.due_hint == ""
    assert todo.due_at is None
    assert todo.done_at == 1700002000.0
    assert todo.priority == Priority.LOW
    assert todo.status == TodoStatus.DONE


@pytest.mark.unit
def test_row_to_todo_missing_v2_columns() -> None:
    """老库缺失 v2 新列 (source_sender_id/extracted_from_msg_fp/due_at/confidence) 时,
    用 ``row.keys()`` 防御性检查, 回退到默认值。"""
    row = _make_row(
        {
            "id": 3,
            "fingerprint": "fp3",
            "title": "旧库待办",
            "detail": "说明",
            "source_chat": "群A",
            "source_wxid": "wxid_a",
            "source_sender": "李四",
            # source_sender_id 缺失
            # extracted_from_msg_fp 缺失
            "source_msg_ts": 1700000000,
            "priority": 2,
            "due_hint": "下周",
            # due_at 缺失
            "status": "open",
            # confidence 缺失
            "created_at": 1700000000.0,
            "updated_at": 1700001000.0,
            "done_at": None,
        }
    )
    todo = row_to_todo(row)
    assert todo.source_sender_id == ""
    assert todo.extracted_from_msg_fp == ""
    assert todo.due_at is None
    assert todo.confidence == 1.0
    assert todo.priority == Priority.MEDIUM


# ---------------------------------------------------------------------------
# row_to_contact
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_contact_full_row() -> None:
    """完整 Row 正常映射到 Contact。"""
    row = _make_row(
        {
            "username": "wxid_zs",
            "display": "张三",
            "nickname": "三三",
            "remark": "备注张三",
            "is_group": 0,
            "updated_at": 1700000000.0,
        }
    )
    contact = row_to_contact(row)
    assert isinstance(contact, Contact)
    assert contact.username == "wxid_zs"
    assert contact.display == "张三"
    assert contact.nickname == "三三"
    assert contact.remark == "备注张三"
    assert contact.is_group is False
    assert contact.updated_at == 1700000000.0


@pytest.mark.unit
def test_row_to_contact_none_fields() -> None:
    """display/nickname/remark 为 None 时回退到空字符串, is_group 为 1 转 True。"""
    row = _make_row(
        {
            "username": "group@chatroom",
            "display": None,
            "nickname": None,
            "remark": None,
            "is_group": 1,
            "updated_at": 1700000000.0,
        }
    )
    contact = row_to_contact(row)
    assert contact.display == ""
    assert contact.nickname == ""
    assert contact.remark == ""
    assert contact.is_group is True


# ---------------------------------------------------------------------------
# row_to_session
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_session_full_row() -> None:
    """完整 Row 正常映射到 Session。"""
    row = _make_row(
        {
            "id": 10,
            "window_start": 1700000000.0,
            "window_end": 1700003600.0,
            "source_wxid": "wxid_a",
            "source_chat": "群A",
            "is_group": 1,
            "msg_count": 42,
            "sender_count": 5,
            "snippet": "讨论需求",
            "created_at": 1700004000.0,
        }
    )
    session = row_to_session(row)
    assert isinstance(session, Session)
    assert session.id == 10
    assert session.window_start == 1700000000.0
    assert session.window_end == 1700003600.0
    assert session.source_wxid == "wxid_a"
    assert session.source_chat == "群A"
    assert session.is_group is True
    assert session.msg_count == 42
    assert session.sender_count == 5
    assert session.snippet == "讨论需求"
    assert session.created_at == 1700004000.0


@pytest.mark.unit
def test_row_to_session_none_fields() -> None:
    """source_chat/snippet 为 None → "", msg_count/sender_count 为 None → 0。"""
    row = _make_row(
        {
            "id": 11,
            "window_start": 1700000000.0,
            "window_end": 1700003600.0,
            "source_wxid": "wxid_b",
            "source_chat": None,
            "is_group": 0,
            "msg_count": None,
            "sender_count": None,
            "snippet": None,
            "created_at": 1700004000.0,
        }
    )
    session = row_to_session(row)
    assert session.source_chat == ""
    assert session.msg_count == 0
    assert session.sender_count == 0
    assert session.snippet == ""
    assert session.is_group is False


# ---------------------------------------------------------------------------
# row_to_file
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_file_full_row() -> None:
    """完整 Row 正常映射到 FileItem。"""
    row = _make_row(
        {
            "id": 100,
            "fingerprint": "file_fp1",
            "file_name": "report.pdf",
            "file_size": 2048,
            "sender": "王五",
            "source_chat": "群B",
            "source_wxid": "wxid_w",
            "source_msg_ts": 1700000000,
            "status": "pending",
            "created_at": 1700001000.0,
        }
    )
    file_item = row_to_file(row)
    assert isinstance(file_item, FileItem)
    assert file_item.id == 100
    assert file_item.fingerprint == "file_fp1"
    assert file_item.file_name == "report.pdf"
    assert file_item.file_size == 2048
    assert file_item.sender == "王五"
    assert file_item.source_chat == "群B"
    assert file_item.source_wxid == "wxid_w"
    assert file_item.source_msg_ts == 1700000000
    assert file_item.status == FileStatus.PENDING
    assert file_item.created_at == 1700001000.0


@pytest.mark.unit
def test_row_to_file_none_fields() -> None:
    """file_name/sender/source_chat/source_wxid 为 None → "", file_size/source_msg_ts 为 None → 0。"""
    row = _make_row(
        {
            "id": 101,
            "fingerprint": "file_fp2",
            "file_name": None,
            "file_size": None,
            "sender": None,
            "source_chat": None,
            "source_wxid": None,
            "source_msg_ts": None,
            "status": "handled",
            "created_at": 1700001000.0,
        }
    )
    file_item = row_to_file(row)
    assert file_item.file_name == ""
    assert file_item.file_size == 0
    assert file_item.sender == ""
    assert file_item.source_chat == ""
    assert file_item.source_wxid == ""
    assert file_item.source_msg_ts == 0
    assert file_item.status == FileStatus.HANDLED


# ---------------------------------------------------------------------------
# row_to_weight
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_weight_full_row() -> None:
    """完整 Row 正常映射到 ChatWeight。"""
    row = _make_row(
        {
            "username": "wxid_x",
            "display": "赵六",
            "is_group": 0,
            "weight": 75.5,
            "dismiss_count": 3,
            "done_count": 8,
            "updated_at": 1700000000.0,
        }
    )
    weight = row_to_weight(row)
    assert isinstance(weight, ChatWeight)
    assert weight.username == "wxid_x"
    assert weight.display == "赵六"
    assert weight.is_group is False
    assert weight.weight == 75.5
    assert weight.dismiss_count == 3
    assert weight.done_count == 8
    assert weight.updated_at == 1700000000.0


@pytest.mark.unit
def test_row_to_weight_none_fields() -> None:
    """display 为 None → "", dismiss_count/done_count 为 None → 0。"""
    row = _make_row(
        {
            "username": "group@chatroom",
            "display": None,
            "is_group": 1,
            "weight": 20.0,
            "dismiss_count": None,
            "done_count": None,
            "updated_at": 1700000000.0,
        }
    )
    weight = row_to_weight(row)
    assert weight.display == ""
    assert weight.is_group is True
    assert weight.dismiss_count == 0
    assert weight.done_count == 0


# ---------------------------------------------------------------------------
# row_to_feedback
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_feedback_full_row() -> None:
    """完整 Row 正常映射到 FeedbackRule。"""
    row = _make_row(
        {
            "id": 1,
            "source_wxid": "wxid_a",
            "text_pattern": "提交报告",
            "action": "dismiss",
            "count": 5,
            "created_at": 1700000000.0,
            "updated_at": 1700001000.0,
        }
    )
    feedback = row_to_feedback(row)
    assert isinstance(feedback, FeedbackRule)
    assert feedback.id == 1
    assert feedback.source_wxid == "wxid_a"
    assert feedback.text_pattern == "提交报告"
    assert feedback.action == "dismiss"
    assert feedback.count == 5
    assert feedback.created_at == 1700000000.0
    assert feedback.updated_at == 1700001000.0


@pytest.mark.unit
def test_row_to_feedback_none_fields() -> None:
    """source_wxid 为 None → "", count 为 None → 1 (默认计数)。"""
    row = _make_row(
        {
            "id": 2,
            "source_wxid": None,
            "text_pattern": "交作业",
            "action": "done",
            "count": None,
            "created_at": 1700000000.0,
            "updated_at": 1700001000.0,
        }
    )
    feedback = row_to_feedback(row)
    assert feedback.source_wxid == ""
    assert feedback.count == 1
    assert feedback.action == "done"


# ---------------------------------------------------------------------------
# row_to_run
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_row_to_run_with_run_status() -> None:
    """Row 含 run_status 列时, 直接使用该值; None 计数字段回退到 0/空串。"""
    row = _make_row(
        {
            "id": 1,
            "started_at": 1700000000.0,
            "finished_at": 1700000600.0,
            "ok": 1,
            "run_status": "skipped",
            "window_start": 1700000000.0,
            "window_end": 1700003600.0,
            "msgs_fetched": None,
            "todos_added": None,
            "files_added": None,
            "errors": None,
            "note": None,
        }
    )
    run = row_to_run(row)
    assert isinstance(run, RunRecord)
    assert run.id == 1
    assert run.started_at == 1700000000.0
    assert run.finished_at == 1700000600.0
    assert run.ok is True
    assert run.status == RunStatus.SKIPPED
    assert run.window_start == 1700000000.0
    assert run.window_end == 1700003600.0
    assert run.msgs_fetched == 0
    assert run.todos_added == 0
    assert run.files_added == 0
    assert run.errors == ""
    assert run.note == ""


@pytest.mark.unit
def test_row_to_run_without_run_status_ok() -> None:
    """老库无 run_status 列时, ok=True 派生 status="ok"。"""
    row = _make_row(
        {
            "id": 2,
            "started_at": 1700000000.0,
            "finished_at": 1700000600.0,
            "ok": 1,
            # run_status 列缺失
            "window_start": 1700000000.0,
            "window_end": 1700003600.0,
            "msgs_fetched": 10,
            "todos_added": 2,
            "files_added": 1,
            "errors": "",
            "note": "",
        }
    )
    run = row_to_run(row)
    assert run.ok is True
    assert run.status == RunStatus.OK
    assert run.msgs_fetched == 10


@pytest.mark.unit
def test_row_to_run_without_run_status_failed() -> None:
    """老库无 run_status 列时, ok=False 派生 status="failed"。"""
    row = _make_row(
        {
            "id": 3,
            "started_at": 1700000000.0,
            "finished_at": 1700000600.0,
            "ok": 0,
            # run_status 列缺失
            "window_start": None,
            "window_end": None,
            "msgs_fetched": 0,
            "todos_added": 0,
            "files_added": 0,
            "errors": "连接超时",
            "note": "重试",
        }
    )
    run = row_to_run(row)
    assert run.ok is False
    assert run.status == RunStatus.FAILED
    assert run.window_start is None
    assert run.window_end is None
    assert run.errors == "连接超时"
    assert run.note == "重试"
