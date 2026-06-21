"""``silo.core.repository`` 测试。"""

from __future__ import annotations

import time

import pytest

from silo.core.events import EventType, reset_event_bus
from silo.core.models import (
    ChatWeight,
    FileStatus,
    Priority,
    RunRecord,
    RunStatus,
    TodoStatus,
)
from silo.core.repository import Repository


@pytest.mark.unit
def test_state_kv(repo: Repository) -> None:
    """state 表 kv 读写。"""
    assert repo.get_state("missing", "default") == "default"
    repo.set_state("k1", {"a": 1})
    assert repo.get_state("k1") == {"a": 1}
    repo.set_state("k1", "overwrite")
    assert repo.get_state("k1") == "overwrite"
    repo.delete_state("k1")
    assert repo.get_state("k1") is None


@pytest.mark.unit
def test_add_todo_dedup(repo: Repository) -> None:
    """相同 fingerprint 的待办只插入一次。"""
    assert repo.add_todo(fingerprint="fp1", title="t1") is True
    assert repo.add_todo(fingerprint="fp1", title="t1") is False  # 重复


@pytest.mark.unit
def test_list_todos(repo: Repository) -> None:
    """list_todos 按 priority + ts 排序。"""
    repo.add_todo(fingerprint="fp1", title="低优", priority=Priority.LOW, source_msg_ts=100)
    repo.add_todo(fingerprint="fp2", title="高优", priority=Priority.HIGH, source_msg_ts=50)
    repo.add_todo(fingerprint="fp3", title="已完成", priority=Priority.LOW, status=TodoStatus.DONE)

    # 默认只看 open
    open_todos = repo.list_todos(status=TodoStatus.OPEN)
    assert len(open_todos) == 2
    # 高优在前
    assert open_todos[0].priority == Priority.HIGH
    assert open_todos[1].priority == Priority.LOW

    # 全部
    all_todos = repo.list_todos(status=None)
    assert len(all_todos) == 3


@pytest.mark.unit
def test_set_todo_status(repo: Repository) -> None:
    """状态变更后 done_at 被设置。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    assert todo.id is not None
    repo.set_todo_status(todo.id, TodoStatus.DONE)
    updated = repo.get_todo(todo.id)
    assert updated is not None
    assert updated.status == TodoStatus.DONE
    assert updated.done_at is not None
    assert updated.is_terminal


@pytest.mark.unit
def test_age_stale_todos(repo: Repository) -> None:
    """超期 open 待办被标记 stale。"""
    old_ts = int(time.time()) - 100 * 3600  # 100 小时前
    repo.add_todo(fingerprint="old", title="旧", source_msg_ts=old_ts)
    repo.add_todo(fingerprint="new", title="新", source_msg_ts=int(time.time()))

    aged = repo.age_stale_todos(stale_hours=72)
    assert aged == 1

    todos = {t.fingerprint: t for t in repo.list_todos(status=None)}
    assert todos["old"].status == TodoStatus.STALE
    assert todos["new"].status == TodoStatus.OPEN


@pytest.mark.unit
def test_due_todo_counts(repo: Repository) -> None:
    """逾期/即将到期计数应精确且只统计 open。"""
    now = time.time()
    repo.add_todo(fingerprint="overdue", title="逾期", due_at=now - 3600)
    repo.add_todo(fingerprint="today", title="今日", due_at=now + 3600)
    repo.add_todo(fingerprint="later", title="稍后", due_at=now + 3 * 86400)
    repo.add_todo(
        fingerprint="done-overdue",
        title="已完成逾期",
        due_at=now - 3600,
        status=TodoStatus.DONE,
    )

    assert repo.count_overdue_todos() == 1
    assert repo.count_upcoming_due_todos(within_seconds=86400) == 1


@pytest.mark.unit
def test_contacts_upsert(repo: Repository) -> None:
    """联系人 upsert 与查询。"""
    repo.upsert_contact(username="u1", display="张三", nickname="三三", remark="备注")
    c = repo.get_contact("u1")
    assert c is not None
    assert c.display == "张三"
    assert c.remark == "备注"

    # 更新
    repo.upsert_contact(username="u1", display="新名")
    c2 = repo.get_contact("u1")
    assert c2 is not None
    assert c2.display == "新名"

    assert repo.get_contact("missing") is None
    assert len(repo.all_contacts()) == 1


@pytest.mark.unit
def test_sessions(repo: Repository) -> None:
    """会话摘要的添加与按时间查询。"""
    repo.add_session(
        window_start=100,
        window_end=200,
        source_wxid="c1",
        source_chat="张三",
        is_group=False,
        msg_count=5,
        sender_count=1,
        snippet="hi",
    )
    sessions = repo.sessions_since(150)
    assert len(sessions) == 1
    assert sessions[0].source_wxid == "c1"
    assert sessions[0].msg_count == 5

    # 时间窗口外
    assert repo.sessions_since(250) == []


@pytest.mark.unit
def test_pending_files(repo: Repository) -> None:
    """待处理文件添加与状态变更。"""
    assert repo.add_pending_file(fingerprint="f1", file_name="doc.pdf", file_size=1024) is True
    assert repo.add_pending_file(fingerprint="f1", file_name="doc.pdf") is False  # 重复

    files = repo.list_pending_files()
    assert len(files) == 1
    assert repo.count_pending_files() == 1
    assert repo.count_pending_files(status=None) == 1
    assert files[0].file_name == "doc.pdf"
    assert files[0].is_pending

    fid = files[0].id
    assert fid is not None
    bus = reset_event_bus()
    seen: list[dict] = []
    bus.subscribe(EventType.FILES_UPDATED, lambda **payload: seen.append(payload))
    repo.set_file_status(fid, FileStatus.HANDLED)
    assert repo.list_pending_files() == []
    assert repo.count_pending_files() == 0
    assert repo.count_pending_files(status=None) == 1
    handled = repo.list_pending_files(status=FileStatus.HANDLED)
    assert len(handled) == 1
    assert seen == [{"file_id": fid, "status": "handled"}]


@pytest.mark.unit
def test_count_pending_files_large(repo: Repository) -> None:
    """文件精确计数不受 list_pending_files 默认 limit 影响。"""
    total = 125
    for i in range(total):
        repo.add_pending_file(fingerprint=f"file-{i}", file_name=f"{i}.pdf")

    assert len(repo.list_pending_files()) == 100
    assert repo.count_pending_files() == total


@pytest.mark.unit
def test_messages_seen(repo: Repository) -> None:
    """消息去重指纹管理。"""
    fps = ["a", "b", "c"]
    assert repo.mark_seen(fps) == 3
    assert repo.mark_seen(fps) == 0  # 全部已 seen
    assert repo.filter_unseen(["a", "d", "e"]) == ["d", "e"]


@pytest.mark.unit
def test_run_log(repo: Repository) -> None:
    """运行日志记录与查询。"""
    repo.log_run(
        RunRecord(
            started_at=1000.0,
            finished_at=1005.0,
            ok=True,
            status=RunStatus.OK,
            msgs_fetched=10,
            todos_added=2,
            files_added=1,
        )
    )
    runs = repo.recent_runs(5)
    assert len(runs) == 1
    assert runs[0].ok is True
    assert runs[0].status == RunStatus.OK
    assert runs[0].todos_added == 2


@pytest.mark.unit
def test_chat_weight_default(repo: Repository) -> None:
    """不存在的会话权重按默认值返回。"""
    assert repo.get_chat_weight("wxid_normal") == 60.0
    assert repo.get_chat_weight("12345@chatroom") == 20.0  # 群默认低


@pytest.mark.unit
def test_chat_weight_adjust(repo: Repository) -> None:
    """权重调整 + 边界裁剪。"""
    # 不存在时创建
    w = repo.adjust_chat_weight("wxid_x", delta=10.0, done=True)
    assert w == 70.0  # 默认 60 + 10

    weights = repo.get_all_chat_weights()
    assert "wxid_x" in weights
    assert weights["wxid_x"].done_count == 1

    # 负向调整
    w2 = repo.adjust_chat_weight("wxid_x", delta=-200.0, dismiss=True)
    assert w2 == 0.0  # 裁剪到下界

    # 正向溢出
    w3 = repo.adjust_chat_weight("wxid_x", delta=500.0)
    assert w3 == 100.0


@pytest.mark.unit
def test_feedback_rules(repo: Repository) -> None:
    """反馈规则的记录与查询。"""
    repo.add_feedback(source_wxid="c1", text_pattern="提交报告", action="dismiss")
    repo.add_feedback(source_wxid="c1", text_pattern="提交报告", action="dismiss")  # count++
    repo.add_feedback(source_wxid="c1", text_pattern="交作业", action="done")

    rules = repo.get_feedback_rules("c1")
    assert len(rules) == 2
    by_action = {r.action: r for r in rules}
    assert by_action["dismiss"].count == 2
    assert by_action["done"].count == 1

    # dismiss patterns 集合
    patterns = repo.get_dismiss_patterns("c1")
    assert "提交报告" in patterns
    assert "交作业" not in patterns


@pytest.mark.unit
def test_archive_all_open(repo: Repository) -> None:
    """归档所有 open 待办。"""
    repo.add_todo(fingerprint="fp1", title="t1", status=TodoStatus.OPEN)
    repo.add_todo(fingerprint="fp2", title="t2", status=TodoStatus.DONE)
    n = repo.archive_all_open_todos()
    assert n == 1
    assert repo.list_todos(status=TodoStatus.OPEN) == []
    assert len(repo.list_todos(status=TodoStatus.ARCHIVED)) == 1


@pytest.mark.unit
def test_upsert_chat_weight_model(repo: Repository) -> None:
    """upsert_chat_weight 接受 ChatWeight 模型。"""
    repo.upsert_chat_weight(
        ChatWeight(username="u1", display="张三", weight=80.0, dismiss_count=2, done_count=5)
    )
    assert repo.get_chat_weight("u1") == 80.0


@pytest.mark.unit
def test_close_idempotent(repo: Repository) -> None:
    """close 多次调用不报错。"""
    repo.close()
    repo.close()  # 幂等


# ---------------------------------------------------------------------------
# Phase 4: 软删除 + 字段更新 (TodoEditDialog 支持)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_soft_delete_todo_marks_deleted(repo: Repository) -> None:
    """soft_delete_todo 把 status 改为 DELETED, 数据保留。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    assert repo.soft_delete_todo(todo.id) is True

    # list_todos 默认不返回 DELETED
    assert repo.list_todos() == []
    # 但 get_todo 仍可取到 (供撤销)
    deleted = repo.get_todo(todo.id)
    assert deleted is not None
    assert deleted.status == TodoStatus.DELETED
    assert deleted.is_terminal


@pytest.mark.unit
def test_soft_delete_nonexistent_returns_false(repo: Repository) -> None:
    assert repo.soft_delete_todo(99999) is False


@pytest.mark.unit
def test_soft_delete_already_deleted_returns_false(repo: Repository) -> None:
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    assert repo.soft_delete_todo(todo.id) is True
    # 二次删除返回 False (已是 DELETED)
    assert repo.soft_delete_todo(todo.id) is False


@pytest.mark.unit
def test_restore_todo(repo: Repository) -> None:
    """restore_todo 把 DELETED 恢复为 OPEN。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    repo.soft_delete_todo(todo.id)
    assert repo.list_todos() == []

    assert repo.restore_todo(todo.id) is True
    restored = repo.get_todo(todo.id)
    assert restored is not None
    assert restored.status == TodoStatus.OPEN
    # 恢复后 list_todos 能看到
    assert len(repo.list_todos()) == 1


@pytest.mark.unit
def test_restore_non_deleted_returns_false(repo: Repository) -> None:
    """restore 一个 OPEN 待办返回 False。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    assert repo.restore_todo(todo.id) is False


@pytest.mark.unit
def test_restore_nonexistent_returns_false(repo: Repository) -> None:
    assert repo.restore_todo(99999) is False


@pytest.mark.unit
def test_list_todos_include_deleted(repo: Repository) -> None:
    """include_deleted=True 时 list_todos 返回 DELETED 项。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    repo.soft_delete_todo(todo.id)

    assert repo.list_todos() == []
    all_incl = repo.list_todos(include_deleted=True)
    assert len(all_incl) == 1
    assert all_incl[0].status == TodoStatus.DELETED


@pytest.mark.unit
def test_list_todos_explicit_deleted_status(repo: Repository) -> None:
    """显式查 DELETED status 仍可取到。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    repo.soft_delete_todo(todo.id)

    deleted_only = repo.list_todos(status=TodoStatus.DELETED)
    assert len(deleted_only) == 1


@pytest.mark.unit
def test_update_todo_fields_all(repo: Repository) -> None:
    """update_todo_fields 更新所有可编辑字段。"""
    repo.add_todo(fingerprint="fp", title="原标题", detail="原详情", priority=Priority.LOW)
    todo = repo.list_todos()[0]

    assert (
        repo.update_todo_fields(
            todo.id,
            title="新标题",
            detail="新详情",
            priority=Priority.HIGH,
            due_hint="明天下午",
            due_at=2000000000.0,
        )
        is True
    )

    updated = repo.get_todo(todo.id)
    assert updated is not None
    assert updated.title == "新标题"
    assert updated.detail == "新详情"
    assert updated.priority == Priority.HIGH
    assert updated.due_hint == "明天下午"
    assert updated.due_at == 2000000000.0


@pytest.mark.unit
def test_update_todo_fields_partial(repo: Repository) -> None:
    """只传部分字段, 其它不变。"""
    repo.add_todo(fingerprint="fp", title="原标题", detail="原详情", priority=Priority.LOW)
    todo = repo.list_todos()[0]

    repo.update_todo_fields(todo.id, title="改标题")

    updated = repo.get_todo(todo.id)
    assert updated is not None
    assert updated.title == "改标题"
    assert updated.detail == "原详情"  # 未改
    assert updated.priority == Priority.LOW  # 未改


@pytest.mark.unit
def test_update_todo_fields_no_args_returns_existence(repo: Repository) -> None:
    """无字段更新时返回 todo 是否存在。"""
    repo.add_todo(fingerprint="fp", title="t")
    todo = repo.list_todos()[0]
    assert repo.update_todo_fields(todo.id) is True
    assert repo.update_todo_fields(99999) is False


@pytest.mark.unit
def test_update_todo_fields_nonexistent_returns_false(repo: Repository) -> None:
    assert repo.update_todo_fields(99999, title="x") is False
