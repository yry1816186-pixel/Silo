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

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from silo.core.config import SiloSettings
from silo.core.events import EventBus, EventType, get_event_bus
from silo.core.models import RunRecord, RunStatus
from silo.core.repository import Repository
from silo.datasources.base import AbstractDataSource, ChatWindow
from silo.llm.analyzer import Analyzer, persist_analysis_result

log = logging.getLogger(__name__)

# 状态键
STATE_LAST_REFRESH = "last_refresh_ts"
STATE_LAST_SUCCESS = "last_success_ts"
STATE_LAST_ERROR = "last_error"
STATE_LAST_WARNING = "last_warning"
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
    sessions_added: int = 0
    error: str = ""
    warning: str = ""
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
            result.skipped = True
            result.error = "skipped: refresh already in progress"
            self._finalize_result(result, bus)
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
                # Bug 修复 (核心): 对 requires_target_running 的数据源 (如微信),
                # 微信没跑时严禁抓取 —— 否则只会读硬盘上的历史 db 快照, 把旧消息
                # 当新消息灌进 analyzer, 生成毫无意义的待办。这里在 scheduler 层
                # 做第二道守门 (数据源内部已自检, 此处兜底防止子类漏写)。
                if not self._is_source_available(ds):
                    log.info(
                        "数据源 %s 目标进程未运行, 跳过本轮抓取",
                        ds.__class__.__name__,
                    )
                    # 数据源临时不可用不是故障: 保留游标, 但不写 last_error。
                    result.skipped = True
                    result.warning += f"{ds.__class__.__name__}: 目标进程未运行, 跳过; "
                    continue
                try:
                    windows, _cursor = ds.fetch_incremental(
                        cursor=last if not force else None,
                        lookback_seconds=(now - start_ts)
                        if not (initial or force or not last)
                        else lookback,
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
                result.status = RunStatus.SKIPPED if result.skipped else RunStatus.OK
            else:
                result.sessions_added = self._persist_sessions(all_windows, start_ts, end_ts)

                # 分析
                def _on_progress(done: int, total: int) -> None:
                    """分析进度 -> 事件总线 (UI 可显示 "分析中 done/total")。"""
                    try:
                        bus.publish(
                            EventType.LLM_ANALYSIS_PROGRESS,
                            done=done,
                            total=total,
                        )
                    except Exception:
                        log.debug("发布分析进度事件失败", exc_info=True)

                analysis = self.analyzer.analyze(
                    windows=all_windows,
                    repo=self.repo,
                    self_username="",  # 由数据源侧推导, 传空让 importance 用默认
                    progress=_on_progress,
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

            # 更新游标: 只有完整成功才推进 last_success。
            # 如果数据源不可用/抓取异常仍推进, 下一轮会从 now 开始, 直接漏掉失败期间的消息。
            if result.error:
                log.warning("本轮存在数据源错误, 保留上次成功游标以便下轮补漏: %s", result.error)
            elif result.skipped:
                log.info("本轮刷新被跳过, 保留上次成功游标以便下轮补漏: %s", result.warning)
            else:
                self.repo.set_state(STATE_LAST_SUCCESS, end_ts)
            self.repo.set_state(STATE_LAST_REFRESH, now)
            cnt = self.repo.get_state(STATE_REFRESH_COUNT, 0) + 1
            self.repo.set_state(STATE_REFRESH_COUNT, cnt)
            if result.error:
                self.repo.set_state(STATE_LAST_ERROR, result.error[:2000])
                self._last_error = result.error
            else:
                self.repo.set_state(STATE_LAST_ERROR, "")
                self._last_error = ""
            self.repo.set_state(STATE_LAST_WARNING, result.warning[:2000] if result.warning else "")

            log.info(
                "刷新 #%d 完成: %d会话 %d消息 +%d待办 +%d文件",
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
            if result.sessions_added:
                bus.publish(EventType.SESSIONS_ADDED, count=result.sessions_added)

        except Exception as e:
            self._last_error = str(e)
            # G4: 用户可见错误中文化 (底层英文 cryptic → 友好中文)
            result.error = _friendly_error(e)
            result.status = RunStatus.FAILED
            log.exception("刷新异常")
            self.repo.set_state(STATE_LAST_ERROR, result.error)
            bus.publish(EventType.SCHEDULER_REFRESH_FAILED, error=result.error)
        finally:
            # G1: 释放重叠保护锁 (无论成功失败); 未持有则忽略 (SKIPPED 路径)
            with contextlib.suppress(RuntimeError):
                self._refresh_lock.release()
            self._finalize_result(result, bus)

        return result

    def _finalize_result(self, result: RefreshResult, bus: EventBus) -> None:
        """统一收尾: 记录日志、回调 UI、发布完成事件。"""
        result.finished_at = result.finished_at or time.time()
        self._last_result = result

        try:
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
        except Exception:
            log.debug("记录运行日志失败 (非致命)", exc_info=True)

        if self.on_refreshed:
            try:
                self.on_refreshed(result)
            except Exception:
                log.exception("on_refreshed 回调异常")

        try:
            bus.publish(
                EventType.SCHEDULER_REFRESH_FINISHED,
                ok=result.ok,
                todos_added=result.todos_added,
                files_added=result.files_added,
                msgs=result.msgs,
                sessions_added=result.sessions_added,
            )
        except Exception:
            log.debug("发布 SCHEDULER_REFRESH_FINISHED 失败", exc_info=True)

    def _persist_sessions(
        self,
        windows: list[ChatWindow],
        window_start: int,
        window_end: int,
    ) -> int:
        """持久化本轮会话摘要, 供主窗口"会话"页和 AI 检索使用。"""
        added = 0
        for win in windows:
            if not win.messages:
                continue
            try:
                if self.repo.add_session(
                    window_start=window_start,
                    window_end=window_end,
                    source_wxid=win.chat_id,
                    source_chat=win.chat_display,
                    is_group=win.is_group,
                    msg_count=win.msg_count,
                    sender_count=win.sender_count,
                    snippet=win.snippet,
                ):
                    added += 1
            except Exception:
                log.debug("会话摘要写入失败: %s", win.chat_display, exc_info=True)
        if added:
            log.info("已写入 %d 条会话摘要", added)
        return added

    # ---- 数据源可用性守门 (Bug 修复) ----

    @staticmethod
    def _is_source_available(ds: AbstractDataSource) -> bool:
        """判断数据源本轮是否可抓取。

        对声明 ``requires_target_running=True`` 的数据源 (微信等), 额外校验
        其目标进程是否在运行。这是防止"微信没启动却用历史快照装作在工作"
        的第二道防线 (数据源内部已自检, scheduler 这里兜底)。

        不依赖目标进程的数据源 (manual 等) 永远返回 True。
        """
        try:
            meta = ds.meta()
        except Exception:
            return True  # 拿不到 meta 不阻断 (让 fetch_incremental 自己出错)
        if not meta.requires_target_running:
            return True
        proc = (meta.target_process_name or "").strip()
        if not proc:
            return True
        # Windows 进程检测; 非目标平台视为未运行 (fail-safe)
        try:
            # 用 fast 版本 (psutil + 缓存, <1ms), 避免 tasklist 子进程开销
            from silo.platform.companion import is_wechat_running_fast

            return is_wechat_running_fast()
        except Exception:
            # v4: 之前 log.debug 静默吞掉 → 用户看到"永远没新待办"无任何提示。
            # 现提升到 WARNING, 并 fail-safe 视为可用 (让 fetch_incremental 出更具体错)。
            # 区分: 检测代码崩 (这里) vs 源真不在 (上面正常返回 False)。
            log.warning(
                "目标进程检测代码异常 (非源不可用), 视为可用继续; 原始异常见 debug",
                exc_info=True,
            )
            return True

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
    "STATE_LAST_WARNING",
    "STATE_REFRESH_COUNT",
    "RefreshResult",
    "Scheduler",
]

# <<PATCH-SCHED-FAST-MARKER>>
