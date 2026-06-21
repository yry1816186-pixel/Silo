"""``silo.app_wiring`` 接线逻辑测试 (从 app.run_app 拆出)。

覆盖纯函数 handle_file_action / handle_todo_action (用临时 repo 验证落库 +
事件发布), 以及 wire_refresh 的 connect 不抛。
"""

from __future__ import annotations

import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from silo.app_wiring import (
    handle_batch_action,
    handle_file_action,
    handle_todo_action,
    setup_quit_handler,
    wire_refresh,
)
from silo.core.models import FileStatus, Priority, TodoStatus
from silo.core.repository import Repository


@pytest.fixture()
def repo(tmp_path: Path) -> Repository:
    r = Repository(tmp_path / "t.sqlite3")
    yield r
    r.close()


def _add_todo(repo: Repository, title: str = "测试待办", fingerprint: str | None = None) -> int:
    repo.add_todo(
        fingerprint=fingerprint or f"fp_{title}",
        title=title,
        priority=Priority.MEDIUM,
        source_chat="测试",
        source_msg_ts=int(time.time()),
    )
    return repo.list_todos(status=TodoStatus.OPEN)[0].id


# ---------------------------------------------------------------------------
# handle_file_action
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_handle_file_action_handled(repo: Repository) -> None:
    """handled -> 文件状态设为 HANDLED。"""
    repo.add_pending_file(
        fingerprint="fp_f1",
        file_name="报告.pdf",
        file_size=1024,
        sender="同事",
        source_chat="群",
        source_msg_ts=int(time.time()),
    )
    fid = repo.list_pending_files()[0].id or 1
    handle_file_action(repo, fid, "handled")
    # handled 的文件不再出现在 pending 列表, 出现在 HANDLED 列表
    handled = repo.list_pending_files(status=FileStatus.HANDLED)
    assert any(f.id == fid for f in handled)
    assert all(f.id != fid for f in repo.list_pending_files(status=FileStatus.PENDING))


@pytest.mark.unit
def test_handle_file_action_unknown_action_noop(repo: Repository) -> None:
    """未知 action 不抛异常也不改状态。"""
    repo.add_pending_file(
        fingerprint="fp_f2",
        file_name="x.pdf",
        file_size=1,
        sender="s",
        source_chat="c",
        source_msg_ts=int(time.time()),
    )
    fid = repo.list_pending_files()[0].id or 1
    handle_file_action(repo, fid, "bogus")  # 不抛
    files = repo.list_pending_files()
    assert any(f.id == fid for f in files)


# Phase 4 Task 19.2: open / reveal 动作
@pytest.mark.unit
def test_handle_file_action_open_missing_file_no_crash(repo: Repository) -> None:
    """open 一个未在缓存找到的文件不抛 (只记 info)。"""
    repo.add_pending_file(
        fingerprint="fp_open",
        file_name="不存在的文件.pdf",
        file_size=1,
        sender="s",
        source_chat="c",
        source_msg_ts=int(time.time()),
    )
    fid = repo.list_pending_files()[0].id or 1
    handle_file_action(repo, fid, "open")  # 不抛即通过
    handle_file_action(repo, fid, "reveal")  # 不抛即通过


@pytest.mark.unit
def test_handle_file_action_open_missing_file_id_no_crash(repo: Repository) -> None:
    """open 不存在的 file_id 不抛。"""
    handle_file_action(repo, 999999, "open")  # 不抛
    handle_file_action(repo, 999999, "reveal")  # 不抛


@pytest.mark.unit
def test_handle_file_action_open_finds_cached_file(repo: Repository, tmp_path) -> None:
    """open 在缓存目录找到文件时, 调用平台 opener (mock 避免真打开)。"""
    from unittest.mock import patch

    # 在缓存目录放一个同名文件
    repo.add_pending_file(
        fingerprint="fp_found",
        file_name="found.pdf",
        file_size=1,
        sender="s",
        source_chat="c",
        source_msg_ts=int(time.time()),
    )
    fid = repo.list_pending_files()[0].id or 1

    fake_cache = tmp_path / "wechat_decrypted"
    fake_cache.mkdir(parents=True)
    (fake_cache / "found.pdf").write_bytes(b"\x00")

    with (
        patch("silo.platform.paths.cache_dir", return_value=tmp_path),
        patch("os.startfile") as startfile,
    ):
        handle_file_action(repo, fid, "open")
    startfile.assert_called_once()


# ---------------------------------------------------------------------------
# handle_todo_action
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_handle_todo_action_done(repo: Repository) -> None:
    """done -> feedback 记录 + 事件发布, todo 状态变更。"""
    tid = _add_todo(repo, "交报告")
    handle_todo_action(repo, tid, "done", window=MagicMock(), components={"data_sources": []})
    assert repo.get_todo(tid).status == TodoStatus.DONE


@pytest.mark.unit
def test_handle_todo_action_dismiss(repo: Repository) -> None:
    tid = _add_todo(repo, "买菜")
    handle_todo_action(repo, tid, "dismiss", window=MagicMock(), components={"data_sources": []})
    assert repo.get_todo(tid).status == TodoStatus.DISMISSED


@pytest.mark.unit
def test_handle_todo_action_postpone(repo: Repository) -> None:
    """postpone:N -> due_at 推迟 N 小时。"""
    tid = _add_todo(repo, "开会")
    base_due = int(time.time()) + 3600
    repo.update_todo_due(tid, base_due)
    handle_todo_action(repo, tid, "postpone:3", window=MagicMock(), components={"data_sources": []})
    new_due = repo.get_todo(tid).due_at
    assert new_due == base_due + 3 * 3600


@pytest.mark.unit
def test_handle_todo_action_view_missing_todo_logs_not_crash(repo: Repository) -> None:
    """view 不存在的 todo_id 不抛异常 (只记 warning)。"""
    handle_todo_action(
        repo, 999999, "view", window=MagicMock(), components={"data_sources": []}
    )  # 不抛即通过


# Phase 4 Task 18: edit / delete 动作
@pytest.mark.unit
def test_handle_todo_action_delete_soft_deletes(repo: Repository) -> None:
    """delete 动作软删除待办 (status=DELETED), 并显示撤销 Toast。"""
    tid = repo.add_todo(fingerprint="fp", title="要删的")
    window = MagicMock()
    handle_todo_action(repo, tid, "delete", window=window, components={"data_sources": []})

    # 软删除: list_todos 默认不返回, get_todo 仍可取
    assert repo.list_todos() == []
    deleted = repo.get_todo(tid)
    assert deleted is not None
    assert deleted.status == TodoStatus.DELETED
    # 撤销 Toast 被调用
    window.show_undo_toast.assert_called_once()


@pytest.mark.unit
def test_handle_todo_action_delete_missing_todo_no_crash(repo: Repository) -> None:
    """delete 不存在的 todo 不抛。"""
    handle_todo_action(
        repo, 999999, "delete", window=MagicMock(), components={"data_sources": []}
    )  # 不抛即通过


@pytest.mark.unit
def test_handle_todo_action_edit_missing_todo_no_crash(repo: Repository) -> None:
    """edit 不存在的 todo 不抛。"""
    handle_todo_action(
        repo, 999999, "edit", window=MagicMock(), components={"data_sources": []}
    )  # 不抛即通过


# ---------------------------------------------------------------------------
# Phase 4 Task 18.3: 批量操作 handle_batch_action
# ---------------------------------------------------------------------------


def _add_todos(repo: Repository, n: int = 3) -> list[int]:
    """添加 n 个待办, 返回 id 列表。"""
    ids = []
    for i in range(n):
        repo.add_todo(fingerprint=f"fp_batch_{i}", title=f"批量待办{i}")
    for t in repo.list_todos():
        if t.id is not None:
            ids.append(t.id)
    return ids


@pytest.mark.unit
def test_batch_done(repo: Repository) -> None:
    """batch_done 把多个待办标记完成。"""
    ids = _add_todos(repo, 3)
    handle_batch_action(repo, ids, "batch_done", window=MagicMock())
    done = repo.list_todos(status=TodoStatus.DONE)
    done_ids = {t.id for t in done}
    assert done_ids == set(ids)


@pytest.mark.unit
def test_batch_dismiss(repo: Repository) -> None:
    """batch_dismiss 把多个待办标记忽略。"""
    ids = _add_todos(repo, 2)
    handle_batch_action(repo, ids, "batch_dismiss", window=MagicMock())
    dismissed = repo.list_todos(status=TodoStatus.DISMISSED)
    dismissed_ids = {t.id for t in dismissed}
    assert dismissed_ids == set(ids)


@pytest.mark.unit
def test_batch_postpone(repo: Repository) -> None:
    """batch_postpone 给多个待办 +1 小时 due_at。"""
    ids = _add_todos(repo, 2)
    # 先设一个初始 due_at
    repo.update_todo_due(ids[0], 1000000.0)
    handle_batch_action(repo, ids, "batch_postpone", window=MagicMock())
    t0 = repo.get_todo(ids[0])
    assert t0 is not None
    assert t0.due_at == 1000000.0 + 3600  # 推迟了 1 小时


@pytest.mark.unit
def test_batch_export_to_clipboard(repo: Repository) -> None:
    """batch_export 把选中待办 JSON 写到剪贴板。"""
    from unittest.mock import patch

    ids = _add_todos(repo, 2)
    fake_clipboard = MagicMock()
    fake_qapp = MagicMock()
    fake_qapp.clipboard.return_value = fake_clipboard
    with patch("PySide6.QtGui.QGuiApplication", fake_qapp):
        handle_batch_action(repo, ids, "batch_export", window=MagicMock())
    # 剪贴板收到 JSON 文本
    assert fake_clipboard.setText.called
    exported_text = fake_clipboard.setText.call_args[0][0]
    assert "批量待办0" in exported_text
    assert "批量待办1" in exported_text


@pytest.mark.unit
def test_batch_empty_ids_noop(repo: Repository) -> None:
    """空 id 列表不操作。"""
    handle_batch_action(repo, [], "batch_done", window=MagicMock())  # 不抛


@pytest.mark.unit
def test_batch_unknown_action_noop(repo: Repository) -> None:
    """未知 action 不改任何状态。"""
    ids = _add_todos(repo, 1)
    handle_batch_action(repo, ids, "batch_bogus", window=MagicMock())
    # 待办仍是 OPEN
    open_todos = repo.list_todos(status=TodoStatus.OPEN)
    assert len(open_todos) == 1


@pytest.mark.unit
def test_batch_clears_selection(repo: Repository) -> None:
    """批量操作后调用 window._renderer.clear_selection()。"""
    ids = _add_todos(repo, 1)
    window = MagicMock()
    handle_batch_action(repo, ids, "batch_done", window=window)
    window._renderer.clear_selection.assert_called_once()


# ---------------------------------------------------------------------------
# wire_refresh / setup_quit_handler (接线不抛)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_wire_refresh_connects_without_error(qapp) -> None:
    """wire_refresh 把信号连到槽不抛异常。"""
    window = MagicMock()
    scheduler = MagicMock()
    scheduler.on_refreshed = None
    wire_refresh(window, scheduler)
    window.refresh_requested.connect.assert_called_once()
    assert scheduler.on_refreshed is window.refresh_callback


@pytest.mark.unit
def test_setup_quit_handler_connects(qapp) -> None:
    """setup_quit_handler 连接 aboutToQuit 不抛。"""
    app = MagicMock()
    components = {"settings": MagicMock()}
    setup_quit_handler(app, components)
    app.aboutToQuit.connect.assert_called_once()
