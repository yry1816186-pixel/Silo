"""``silo.core.reminder`` 单元测试 (R4 新增)。"""

from __future__ import annotations

import time

import pytest

from silo.core.models import Priority, TodoStatus
from silo.core.reminder import ReminderConfig, ReminderService
from silo.core.repository import Repository


@pytest.fixture()
def reminded() -> list[tuple[str, str]]:
    """记录所有通知调用。"""
    return []


@pytest.fixture()
def svc(repo: Repository, reminded: list) -> ReminderService:
    return ReminderService(
        repo=repo,
        notify_fn=lambda title, body: reminded.append((title, body)),
        config=ReminderConfig(scan_interval_seconds=1),
    )


def _add_todo_with_due(
    repo: Repository,
    *,
    title: str = "test",
    due_at: float,
    status: TodoStatus = TodoStatus.OPEN,
    priority: Priority = Priority.HIGH,
) -> int:
    """添加一个带 due_at 的待办, 返回 id。"""
    repo.add_todo(
        fingerprint=f"fp_{title}_{due_at}",
        title=title,
        source_wxid="c1",
        source_chat="工作群",
        due_hint="",
        due_at=due_at,
        priority=priority,
        status=status,
    )
    return repo.list_todos(status=None)[0].id  # type: ignore[union-attr]


@pytest.mark.unit
def test_upcoming_reminder(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """即将到期 (1小时内) 的 OPEN 待办触发提醒。"""
    now = time.time()
    _add_todo_with_due(repo, title="交报告", due_at=now + 1800)  # 30 分钟后

    upcoming, overdue = svc.scan_once()
    assert upcoming == 1
    assert overdue == 0
    assert len(reminded) == 1
    assert "即将到期" in reminded[0][0]
    assert "交报告" in reminded[0][1]


@pytest.mark.unit
def test_overdue_reminder(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """已过期但 OPEN 的待办触发提醒。"""
    now = time.time()
    _add_todo_with_due(repo, title="过期任务", due_at=now - 3600)  # 1 小时前过期

    _upcoming, overdue = svc.scan_once()
    assert overdue == 1
    assert len(reminded) == 1
    assert "已过期" in reminded[0][0]


@pytest.mark.unit
def test_done_todo_not_reminded(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """已完成的待办不提醒。"""
    now = time.time()
    _add_todo_with_due(repo, title="已完成", due_at=now - 3600, status=TodoStatus.DONE)

    _upcoming, overdue = svc.scan_once()
    assert overdue == 0
    assert len(reminded) == 0


@pytest.mark.unit
def test_no_due_at_not_reminded(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """无 due_at 的待办不提醒。"""
    repo.add_todo(fingerprint="fp1", title="无截止", source_wxid="c1")
    upcoming, overdue = svc.scan_once()
    assert upcoming == 0
    assert overdue == 0


@pytest.mark.unit
def test_dedup_within_window(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """同一待办在去重窗口内不重复提醒。"""
    now = time.time()
    _add_todo_with_due(repo, title="只提醒一次", due_at=now + 1800)

    # 第一次扫描: 提醒
    svc.scan_once()
    assert len(reminded) == 1

    # 第二次扫描: 去重, 不再提醒
    svc.scan_once()
    assert len(reminded) == 1  # 仍是 1


@pytest.mark.unit
def test_reset_clears_history(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """reset 后重新允许提醒。"""
    now = time.time()
    _add_todo_with_due(repo, title="reset测试", due_at=now + 1800)

    svc.scan_once()
    assert len(reminded) == 1

    svc.reset()
    svc.scan_once()
    assert len(reminded) == 2  # reset 后又提醒一次


@pytest.mark.unit
def test_stats_tracked(svc: ReminderService, repo: Repository) -> None:
    """stats 正确累计。"""
    now = time.time()
    _add_todo_with_due(repo, title="up1", due_at=now + 1800)
    _add_todo_with_due(repo, title="over1", due_at=now - 3600)

    svc.scan_once()
    assert svc.stats.upcoming_reminded == 1
    assert svc.stats.overdue_reminded == 1
    assert svc.stats.last_scan_ts > 0


@pytest.mark.unit
def test_upcoming_time_hint(svc: ReminderService, repo: Repository, reminded: list) -> None:
    """即将到期通知含剩余时间提示。"""
    now = time.time()
    _add_todo_with_due(repo, title="倒计时", due_at=now + 1800)  # 30 分钟

    svc.scan_once()
    assert "30 分钟" in reminded[0][1] or "29 分钟" in reminded[0][1]


@pytest.mark.unit
def test_scan_does_not_raise_on_empty_repo(repo: Repository) -> None:
    """空仓库扫描不抛。"""
    reminded: list = []
    svc = ReminderService(repo=repo, notify_fn=lambda t, b: reminded.append((t, b)))
    upcoming, overdue = svc.scan_once()
    assert upcoming == 0
    assert overdue == 0
