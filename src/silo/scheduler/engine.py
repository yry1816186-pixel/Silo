"""调度引擎 (复用自原项目 ``scheduler.py`` 状态机, 接 Qt 信号)。

每轮 refresh() 编排:
    数据源健康检查 → 增量抓取 → importance 过滤 → LLM 分析 → 持久化 → 游标更新

所有步骤包裹在 try/except, 任何一步失败都记录日志但不崩溃, 下一轮重试。

与 UI 解耦: 通过 :class:`silo.core.events.EventBus` 通知状态变化,
不直接操作 UI。

游标策略:
    - last_refresh_ts: 上次成功刷新的时间戳
    - 首次运行回看 initial_lookback_minutes 建立基线
    - 之后每次回看 fetch_lookback_minutes (略大于刷新间隔, 容错)
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from silo.core.config import SiloSettings
from silo.core.events import EventType, get_event_bus
from silo.core.models import RunRecord, RunStatus
from silo.core.repository import Repository
from silo.datasources.base import AbstractDataSource, ChatWindow
from silo.llm.analyzer import Analyzer, persist_analysis_result

log = logging.getLogger(__name__)

# 状态键
STATE_LAST_REFRESH = "last_refresh_ts"
STATE_LAST_SUCCESS = "last_success_ts"
STATE_LAST_ERROR = "last_error"
STATE_REFRESH_COUNT = "refresh_count"


# ---------------------------------------------------------------------------
# 结果模型
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class RefreshResult:
    """单次刷新结果。"""

    started_at: float
    finished_at: float = 0.0
    ok: bool = False
    status: RunStatus = RunStatus.FAILED
    msgs: int = 0
    chats: int = 0
    todos_added: int = 0
    files_added: int = 0
    error: str = ""
    skipped: bool = False
    window_start: int = 0
    window_end: int = 0


# ---------------------------------------------------------------------------
# 调度器
# ---------------------------------------------------------------------------


def _friendly_error(exc: BaseException) -> str:
    """把底层英文异常转成中文用户友好提示 (G4)。

    覆盖最常见的 LLM/网络/认证/超时类异常, 兜底用原 message。
    """
    name = type(exc).__name__
    msg = str(exc)[:200]
    lname = name.lower()
    if "auth" in lname or "apikey" in lname or "api_key" in lname:
        return "API Key 无效或已过期, 请在设置中重新配置"
    if "ratelimit" in lname or "rate" in lname:
        return "请求过于频繁 (速率限制), 稍后将自动重试"
    if "timeout" in lname or "timed out" in msg.lower():
        return "请求超时, 请检查网络或 LLM 服务是否可达"
    if "connection" in lname or "connectionerror" in lname:
        return "网络连接失败, 请检查网络或本地 LLM 服务是否在运行"
    if "permission" in lname:
        return "权限不足 (读取微信内存需管理员权限)"
    if "json" in lname or "decode" in lname:
        return f"数据解析失败: {msg}"
    return f"{name}: {msg}"


class Scheduler:
    """管家调度核心。线程安全, 可在后台线程跑。

    用法::

        sched = Scheduler(settings, repo, data_sources, analyzer)
        sched.start(run_immediately=True)
        # ... 运行中 ...
        sched.stop()
    """

    def __init__(
        self,
        settings: SiloSettings,
        repo: Repository,
        data_sources: list[AbstractDataSource],
        analyzer: Analyzer,
        *,
        on_refreshed: Callable[[RefreshResult], None] | None = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.data_sources = data_sources
        self.analyzer = analyzer
        self.on_refreshed = on_refreshed
        self._lock = threading.RLock()
        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._next_run_ts: float = 0.0
        self._last_error: str = ""
        self._last_result: RefreshResult | None = None
        self._refresh_lock = threading.Lock()  # G1: 重叠保护

    # ---- 单次刷新 ----

    def refresh(self, *, initial: bool = False, force: bool = False) -> RefreshResult:
        """执行一次完整的刷新周期。

        Args:
            initial: 是否首次运行 (用 initial_lookback 回看)。
            force: 强制刷新 (忽略游标)。

        Returns:
            :class:`RefreshResult`。
        """
        started = time.time()
        result = RefreshResult(started_at=started)
        bus = get_event_bus()

        # G1: 重叠保护 —— 同一时刻只允许一个 refresh (手动刷新 + 调度可能并发,
        # 不加锁会导致双重 LLM 调用 + 游标 last-writer-wins 竞态)
        if not self._refresh_lock.acquire(blocking=False):
            log.info("上一次刷新仍在进行, 跳过本轮 (重叠保护)")
            result.ok = True
            result.status = RunStatus.SKIPPED
            result.error = "skipped: refresh already in progress"
            return result

        try:
            bus.publish(EventType.SCHEDULER_REFRESH_STARTED, initial=initial)

            # 计算抓取窗口
            now = int(time.time())
            last = self.repo.get_state(STATE_LAST_SUCCESS, 0) or 0
            if initial or force or not last:
                lookback = self.settings.scheduler.initial_lookback_minutes * 60
                log.info(
                    "首次/强制运行, 回看 %d 分钟", self.settings.scheduler.initial_lookback_minutes
                )
                start_ts = now - lookback
            else:
                # G1: sleep/hibernate 后的补漏 —— 用真实游标 last 作为起点, 不被
                # fetch_lookback_minutes 截断。否则睡 6h 后 lookback=70min 会覆盖掉
                # 5h 的消息, 且游标被推进到 now 后永不再抓。
                start_ts = last
                gap_min = (now - last) / 60
                if gap_min > self.settings.scheduler.fetch_lookback_minutes:
                    log.warning(
                        "检测到长时间未刷新 (距上次 %.1f 分钟, 可能从睡眠恢复), 从真实游标补漏",
                        gap_min,
                    )
            end_ts = now
            result.window_start = start_ts
            result.window_end = end_ts

            # 增量抓取所有数据源
            all_windows: list[ChatWindow] = []
            for ds in self.data_sources:
                try:
                    windows, _cursor = ds.fetch_incremental(
                        cursor=last if not force else None,
                        lookback_seconds=(now - start_ts) if not (initial or force or not last) else lookback,
                    )
                    all_windows.extend(windows)
                    result.msgs += sum(w.msg_count for w in windows)
                    result.chats += len(windows)
                except Exception as e:
                    log.exception("数据源 %s 抓取失败", ds.__class__.__name__)
                    result.error += f"{ds.__class__.__name__}: {e}; "

            if not all_windows:
                log.info("本轮无新消息")
                result.ok = True
                result.status = RunStatus.OK
            else:
                # 分析
                analysis = self.analyzer.analyze(
                    windows=all_windows,
                    repo=self.repo,
                    self_username="",  # 由数据源侧推导, 传空让 importance 用默认
                )

                # 持久化
                todos_added, files_added = persist_analysis_result(analysis, self.repo)
                result.todos_added = todos_added
                result.files_added = files_added

                # 老化过期待办
                aged = self.repo.age_stale_todos(self.settings.scheduler.todo_stale_hours)
                if aged:
                    log.info("标记 %d 条超期待办为 stale", aged)

                result.ok = True
                result.status = RunStatus.OK

            # 更新游标
            self.repo.set_state(STATE_LAST_SUCCESS, end_ts)
            self.repo.set_state(STATE_LAST_REFRESH, now)
            cnt = self.repo.get_state(STATE_REFRESH_COUNT, 0) + 1
            self.repo.set_state(STATE_REFRESH_COUNT, cnt)
            self.repo.set_state(STATE_LAST_ERROR, "")
            self._last_error = ""

            log.info(
                "刷新 #%d 成功: %d会话 %d消息 +%d待办 +%d文件",
                cnt,
                result.chats,
                result.msgs,
                result.todos_added,
                result.files_added,
            )

            # 发布事件
            if result.todos_added:
                bus.publish(EventType.TODOS_ADDED, count=result.todos_added)
            if result.files_added:
                bus.publish(EventType.FILES_ADDED, count=result.files_added)

        except Exception as e:
            self._last_error = str(e)
            # G4: 用户可见错误中文化 (底层英文 cryptic → 友好中文)
            result.error = _friendly_error(e)
            result.status = RunStatus.FAILED
            log.exception("刷新异常")
            self.repo.set_state(STATE_LAST_ERROR, result.error)
            bus.publish(EventType.SCHEDULER_REFRESH_FAILED, error=result.error)
        finally:
            # G1: 释放重叠保护锁 (无论成功失败)
            try:
                self._refresh_lock.release()
            except RuntimeError:
                pass  # 未持有 (SKIPPED 路径提前返回)
            result.finished_at = time.time()
            self._last_result = result

            # 记录运行日志
            self.repo.log_run(
                RunRecord(
                    started_at=result.started_at,
                    finished_at=result.finished_at,
                    ok=result.ok,
                    status=result.status,
                    window_start=result.window_start,
                    window_end=result.window_end,
                    msgs_fetched=result.msgs,
                    todos_added=result.todos_added,
                    files_added=result.files_added,
                    errors=result.error[:2000],
                )
            )

            # 回调 + 事件
            if self.on_refreshed:
                try:
                    self.on_refreshed(result)
                except Exception:
                    log.exception("on_refreshed 回调异常")
            bus.publish(
                EventType.SCHEDULER_REFRESH_FINISHED,
                ok=result.ok,
                todos_added=result.todos_added,
                files_added=result.files_added,
                msgs=result.msgs,
            )

        return result

    # ---- 状态查询 (UI 用) ----

    def next_run_ts(self) -> float:
        """下次刷新时间戳。"""
        return self._next_run_ts

    def last_error(self) -> str:
        """上次错误。"""
        return self._last_error

    def last_result(self) -> RefreshResult | None:
        """上次刷新结果。"""
        return self._last_result

    def is_running(self) -> bool:
        """调度器是否在运行。"""
        return self._running

    def format_countdown(self) -> str:
        """返回距下次刷新的倒计时字符串。"""
        if not self._next_run_ts:
            return "等待中…"
        remaining = self._next_run_ts - time.time()
        if remaining <= 0:
            return "刷新中…"
        m, s = divmod(int(remaining), 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h}时{m:02d}分"
        return f"{m}分{s:02d}秒"

    # ---- 后台循环 ----

    def start(self, run_immediately: bool = True) -> None:
        """启动后台调度线程。

        Args:
            run_immediately: 是否立即跑一次 (而非等到第一个间隔)。
        """
        with self._lock:
            if self._running:
                log.warning("调度器已在运行")
                return
            self._running = True
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._loop, name="silo-scheduler", daemon=True)
            self._thread.start()
            if run_immediately:
                self._next_run_ts = time.time()
            else:
                interval = self.settings.scheduler.refresh_interval_minutes * 60
                self._next_run_ts = time.time() + interval
            log.info(
                "调度器已启动, 间隔 %d 分钟",
                self.settings.scheduler.refresh_interval_minutes,
            )
            get_event_bus().publish(EventType.SCHEDULER_STATE_CHANGED, state="running")

    def stop(self, timeout: float = 10) -> None:
        """停止调度。"""
        with self._lock:
            if not self._running:
                return
            self._stop_event.set()
            self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=timeout)
        log.info("调度器已停止")
        get_event_bus().publish(EventType.SCHEDULER_STATE_CHANGED, state="stopped")

    def _loop(self) -> None:
        """主循环: 到点就 refresh, 否则 sleep (可被打断)。"""
        log.info("调度循环开始")
        while not self._stop_event.is_set():
            now = time.time()
            if now >= self._next_run_ts:
                is_initial = not self.repo.get_state(STATE_LAST_SUCCESS, 0)
                try:
                    self.refresh(initial=bool(is_initial))
                except Exception:
                    log.exception("refresh 未捕获异常 (不应发生)")
                # 安排下次
                interval = self.settings.scheduler.refresh_interval_minutes * 60
                self._next_run_ts = time.time() + interval
                log.info(
                    "下次刷新: %s",
                    time.strftime("%H:%M:%S", time.localtime(self._next_run_ts)),
                )
            # 分片 sleep 以便快速响应 stop
            self._stop_event.wait(timeout=5.0)
        log.info("调度循环退出")


__all__ = [
    "STATE_LAST_ERROR",
    "STATE_LAST_REFRESH",
    "STATE_LAST_SUCCESS",
    "STATE_REFRESH_COUNT",
    "RefreshResult",
    "Scheduler",
]
