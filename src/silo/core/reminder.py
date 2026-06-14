"""提醒服务 (R4 新增) — 闭环"提取 → 提醒 → 完成"。

v1 只做到"提取待办"就停了, 即使解析出 due_at 也不会主动提醒用户,
产品核心价值 (主动提醒重要事项) 落空。

v2 的 :class:`ReminderService`:
    - 定时 (每 N 分钟) 扫描 :meth:`Repository.upcoming_due_todos` / :meth:`overdue_todos`
    - 即将到期 (默认 1 小时内) → 发"即将到期"通知
    - 已过期且 OPEN → 发"已过期"通知 (每条最多提醒一次, 避免骚扰)
    - 通过 :class:`Notifier` 发原生通知
    - 线程安全: 在 QThread/定时器里跑, 不阻塞调度器

提醒去重: 已提醒过的 todo id 记录在内存 set 里, 应用重启后重置
(避免错过提醒的策略: 宁可重启后多提醒一次, 也不要永久静音)。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from silo.core.models import Todo
from silo.core.repository import Repository

log = logging.getLogger(__name__)


@dataclass(slots=True)
class ReminderConfig:
    """提醒行为配置。"""

    #: 扫描间隔 (秒), 默认 15 分钟
    scan_interval_seconds: int = 15 * 60
    #: "即将到期" 窗口 (秒), 默认 1 小时内提醒
    upcoming_window_seconds: int = 3600
    #: 已过期提醒的最小间隔 (秒), 默认 4 小时 (避免反复提醒同一条)
    overdue_min_interval_seconds: int = 4 * 3600
    # F6: 免打扰时段 (24h 制, 本地时间)。空字符串 = 不启用。
    # 格式 "HH:MM-HH:MM", 如 "23:00-07:00" (跨午夜) 或 "12:00-14:00" (不跨)。
    quiet_hours: str = ""
    # F6: 免打扰时段内, 已过期的最高优先级是否仍提醒 (紧急穿透)。
    # 默认 False: 免打扰就是免打扰; 设 True 则 critical/紧急仍提醒。
    quiet_hours_allow_urgent: bool = False


@dataclass(slots=True)
class ReminderStats:
    """提醒统计 (调试/UI 用)。"""

    last_scan_ts: float = 0.0
    upcoming_reminded: int = 0
    overdue_reminded: int = 0
    #: 已提醒过的 todo id → 上次提醒时间戳 (去重 + 限频)
    reminded: dict[int, float] = field(default_factory=dict)


class ReminderService:
    """提醒服务 (线程安全)。

    用法::

        svc = ReminderService(repo=repo, notify_fn=notifier.notify)
        svc.scan_once()  # 立即扫一次
        # 或接入 Qt 定时器周期调用
    """

    def __init__(
        self,
        *,
        repo: Repository,
        notify_fn: Callable[[str, str], None] | None = None,
        config: ReminderConfig | None = None,
    ) -> None:
        self._repo = repo
        self._notify_fn = notify_fn or self._default_notify
        self._config = config or ReminderConfig()
        self._stats = ReminderStats()

    @property
    def stats(self) -> ReminderStats:
        """提醒统计 (供 UI 展示)。"""
        return self._stats

    def scan_once(self) -> tuple[int, int]:
        """扫一次, 发提醒。返回 (即将到期提醒数, 已过期提醒数)。"""
        now = time.time()
        self._stats.last_scan_ts = now

        # F6: 免打扰时段 — 即将到期一律静音; 已过期视 quiet_hours_allow_urgent 决定
        in_quiet = self._in_quiet_hours()

        upcoming_count = 0
        overdue_count = 0

        # 1. 即将到期 (免打扰时段跳过)
        if not in_quiet:
            try:
                upcoming = self._repo.upcoming_due_todos(
                    within_seconds=self._config.upcoming_window_seconds, limit=20
                )
                for todo in upcoming:
                    if self._should_remind(todo.id, now, is_upcoming=True):
                        self._send_upcoming(todo)
                        self._mark_reminded(todo.id, now)
                        upcoming_count += 1
            except Exception:
                log.exception("扫描即将到期待办失败")
        elif log.isEnabledFor(logging.DEBUG):
            log.debug("当前为免打扰时段, 跳过即将到期提醒")

        # 2. 已过期 (且仍 OPEN)
        try:
            overdue = self._repo.overdue_todos(limit=20)
            for todo in overdue:
                # F6: 免打扰时段内, 仅紧急穿透
                if in_quiet and not (
                    self._config.quiet_hours_allow_urgent and self._is_urgent(todo)
                ):
                    continue
                if self._should_remind(todo.id, now, is_upcoming=False):
                    self._send_overdue(todo)
                    self._mark_reminded(todo.id, now)
                    overdue_count += 1
        except Exception:
            log.exception("扫描已过期待办失败")

        self._stats.upcoming_reminded += upcoming_count
        self._stats.overdue_reminded += overdue_count

        if upcoming_count or overdue_count:
            log.info(
                "提醒扫描: +%d 即将到期, +%d 已过期",
                upcoming_count,
                overdue_count,
            )
        return upcoming_count, overdue_count

    # ---- F6: 免打扰时段 ----

    @staticmethod
    def _is_urgent(todo: Todo) -> bool:
        """是否为紧急待办 (priority 为最高两级)。"""
        try:
            return todo.priority.value <= 2  # P1/P2 视为紧急
        except Exception:  # noqa: BLE001
            return False

    def _in_quiet_hours(self) -> bool:
        """当前本地时间是否落在免打扰时段。"""
        spec = (self._config.quiet_hours or "").strip()
        if not spec or "-" not in spec:
            return False
        import datetime as _dt

        return self._in_range_with_time(spec, _dt.datetime.now().time())

    @staticmethod
    def _in_range_with_time(spec: str, now: "object") -> bool:
        """纯函数: 给定时段字符串与 time 对象, 判断是否落在范围内 (便于测试)。

        Args:
            spec: "HH:MM-HH:MM" (可跨午夜)。
            now: datetime.time 对象。
        """
        import datetime as _dt

        try:
            start_str, end_str = spec.split("-", 1)
            start_h, start_m = (int(x) for x in start_str.strip().split(":"))
            end_h, end_m = (int(x) for x in end_str.strip().split(":"))
        except (ValueError, AttributeError):
            log.warning("免打扰时段格式错误 (期望 HH:MM-HH:MM): %r", spec)
            return False
        start = _dt.time(start_h, start_m)
        end = _dt.time(end_h, end_m)
        if start == end:
            return False
        if start < end:
            # 不跨午夜: 12:00-14:00
            return start <= now < end
        # 跨午夜: 23:00-07:00
        return now >= start or now < end

    def _should_remind(self, todo_id: int | None, now: float, *, is_upcoming: bool) -> bool:
        """是否应该提醒 (去重 + 限频)。"""
        if todo_id is None:
            return False
        last = self._stats.reminded.get(todo_id)
        if last is None:
            return True
        # 即将到期: 同一条 1 小时内不重复提醒
        # 已过期: 按 overdue_min_interval_seconds 限频
        min_interval = (
            self._config.upcoming_window_seconds
            if is_upcoming
            else self._config.overdue_min_interval_seconds
        )
        return (now - last) >= min_interval

    def _mark_reminded(self, todo_id: int | None, now: float) -> None:
        if todo_id is not None:
            self._stats.reminded[todo_id] = now

    def _send_upcoming(self, todo: Todo) -> None:
        """发送即将到期通知。"""
        # 计算还剩多久
        if todo.due_at:
            remaining = todo.due_at - time.time()
            if remaining > 0:
                mins = int(remaining // 60)
                time_hint = f"还剩 {mins} 分钟" if mins > 0 else "马上到期"
            else:
                time_hint = "已到时间"
        else:
            time_hint = ""
        body = todo.title
        if time_hint:
            body = f"{body} ({time_hint})"
        if todo.source_chat:
            body = f"[{todo.source_chat}] {body}"
        try:
            self._notify_fn(f"⏰ 即将到期 · {todo.priority.label_zh}优先级", body)
        except Exception:
            log.exception("发送即将到期通知失败")

    def _send_overdue(self, todo: Todo) -> None:
        """发送已过期通知。"""
        body = todo.title
        if todo.source_chat:
            body = f"[{todo.source_chat}] {body}"
        try:
            self._notify_fn(f"🔴 已过期 · {todo.priority.label_zh}优先级", body)
        except Exception:
            log.exception("发送已过期通知失败")

    def _default_notify(self, title: str, body: str) -> None:
        """默认通知 (无 Notifier 时退回到日志)。"""
        log.info("提醒: %s | %s", title, body)

    def reset(self) -> None:
        """重置提醒历史 (重新允许提醒所有 todo)。"""
        self._stats = ReminderStats()


__all__ = [
    "ReminderConfig",
    "ReminderService",
    "ReminderStats",
]
