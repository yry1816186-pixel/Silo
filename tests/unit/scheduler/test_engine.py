"""``silo.scheduler.engine`` 测试。"""

from __future__ import annotations

import time
from unittest.mock import MagicMock

import pytest

from silo.core.config import LLMConfig, LLMProvider, SiloSettings
from silo.core.events import EventType, reset_event_bus
from silo.core.repository import Repository
from silo.datasources.base import (
    AbstractDataSource,
    ChatWindow,
    DataSourceMeta,
    HealthReport,
    HealthStatus,
    MessageType,
    RawMessage,
)
from silo.llm.analyzer import Analyzer
from silo.llm.provider import ChatResponse, LLMProviderBase
from silo.scheduler.engine import (
    STATE_LAST_ERROR,
    STATE_LAST_SUCCESS,
    STATE_LAST_WARNING,
    STATE_REFRESH_COUNT,
    Scheduler,
)


class _MockDataSource(AbstractDataSource):
    """可控 mock 数据源。"""

    def __init__(self, windows: list[ChatWindow] | None = None) -> None:
        super().__init__({})
        self._windows = windows or []
        self.fetch_calls = 0

    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(id="mock", name="Mock", description="测试")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(self, cursor, lookback_seconds):
        self.fetch_calls += 1
        return list(self._windows), int(time.time())


class _MockProvider(LLMProviderBase):
    def __init__(self, response: str = '{"todos": []}') -> None:
        self._response = response

    @property
    def name(self) -> str:
        return "mock"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages, **kwargs):
        return ChatResponse(content=self._response, model="mock")


def _make_scheduler(
    repo: Repository,
    *,
    windows: list[ChatWindow] | None = None,
    llm_response: str = '{"todos": []}',
    on_refreshed=None,
) -> Scheduler:
    """构造测试用 Scheduler。"""
    settings = SiloSettings()
    ds = _MockDataSource(windows=windows)
    analyzer = Analyzer(
        LLMConfig(provider=LLMProvider.OLLAMA),
        provider=_MockProvider(llm_response),
    )
    return Scheduler(settings, repo, [ds], analyzer, on_refreshed=on_refreshed)


@pytest.mark.unit
def test_refresh_empty(repo: Repository) -> None:
    """无消息时刷新成功, 游标更新。"""
    sched = _make_scheduler(repo, windows=[])
    result = sched.refresh(initial=True)
    assert result.ok is True
    assert result.msgs == 0
    assert result.chats == 0
    # 游标已更新
    assert repo.get_state(STATE_LAST_SUCCESS, 0) > 0
    assert repo.get_state(STATE_REFRESH_COUNT, 0) == 1


@pytest.mark.unit
def test_refresh_with_messages(repo: Repository) -> None:
    """有消息时刷新, 抓取 + 分析。"""
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=int(time.time()) - 10,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    windows = [ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)]
    sched = _make_scheduler(repo, windows=windows)
    result = sched.refresh(initial=True)
    assert result.ok is True
    assert result.chats == 1
    assert result.msgs == 1


@pytest.mark.unit
def test_refresh_persists_session_summary(repo: Repository) -> None:
    """刷新有消息时写入会话摘要, 供主窗口会话页使用。"""
    now = int(time.time())
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=now - 20,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
        RawMessage(
            source_id="2",
            fingerprint="f2",
            timestamp=now - 10,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u2",
            sender_display="王五",
            msg_type=MessageType.TEXT,
            text="收到",
        ),
    ]
    windows = [ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)]
    sched = _make_scheduler(repo, windows=windows)
    result = sched.refresh(initial=True)

    assert result.sessions_added == 1
    sessions = repo.sessions_since(result.window_start)
    assert len(sessions) == 1
    assert sessions[0].source_chat == "项目群"
    assert sessions[0].msg_count == 2
    assert sessions[0].sender_count == 2
    assert "王五" in sessions[0].snippet


@pytest.mark.unit
def test_refresh_publishes_sessions_added(repo: Repository) -> None:
    """写入会话摘要后发布 sessions.added 事件, 便于 UI/Agent 增量响应。"""
    bus = reset_event_bus()
    seen: list[int] = []
    bus.subscribe(EventType.SESSIONS_ADDED, lambda count, **kw: seen.append(count))
    now = int(time.time())
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=now - 10,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    windows = [ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)]
    sched = _make_scheduler(repo, windows=windows)

    result = sched.refresh(initial=True)

    assert result.sessions_added == 1
    assert seen == [1]


@pytest.mark.unit
def test_refresh_llm_extracts_todo(repo: Repository) -> None:
    """LLM 提取的待办被持久化。"""
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=int(time.time()) - 10,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天交报告",
        ),
    ]
    windows = [ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)]
    sched = _make_scheduler(
        repo,
        windows=windows,
        llm_response='{"todos": [{"title": "交报告", "priority": 1}]}',
    )
    result = sched.refresh(initial=True)
    assert result.todos_added == 1


@pytest.mark.unit
def test_refresh_file_extracted(repo: Repository) -> None:
    """文件消息被提取。"""
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=int(time.time()) - 10,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.FILE,
            text="[文件] doc.pdf",
            file_name="doc.pdf",
            file_size=1024,
        ),
    ]
    windows = [ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)]
    sched = _make_scheduler(repo, windows=windows)
    result = sched.refresh(initial=True)
    assert result.files_added == 1


@pytest.mark.unit
def test_refresh_callback_called(repo: Repository) -> None:
    """on_refreshed 回调被调用。"""
    results: list = []
    sched = _make_scheduler(repo, windows=[], on_refreshed=results.append)
    sched.refresh(initial=True)
    assert len(results) == 1
    assert results[0].ok is True


@pytest.mark.unit
def test_refresh_datasource_failure(repo: Repository) -> None:
    """数据源抛异常时 refresh 不崩溃。"""
    settings = SiloSettings()
    bad_ds = MagicMock(spec=AbstractDataSource)
    bad_ds.fetch_incremental.side_effect = RuntimeError("db locked")
    # 配置 meta() 返回一个不需要目标进程的元信息,
    # 否则 _is_source_available 会因 mock 的 truthy requires_target_running
    # 而走 "目标进程未运行" 分支, 跳过 fetch_incremental。
    from silo.datasources.base import DataSourceMeta

    bad_ds.meta.return_value = DataSourceMeta(
        id="bad",
        name="bad",
        description="bad",
        requires_target_running=False,
        target_process_name="",
    )
    analyzer = Analyzer(LLMConfig(provider=LLMProvider.NONE))
    sched = Scheduler(settings, repo, [bad_ds], analyzer)
    result = sched.refresh(initial=True)
    # 数据源失败被记录, 但 refresh 仍标记 ok (空结果)
    assert result.ok is True
    assert "db locked" in result.error
    assert repo.get_state(STATE_LAST_SUCCESS, 0) == 0


@pytest.mark.unit
def test_refresh_skipped_when_source_unavailable(
    repo: Repository,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """数据源不可用且无消息时, 运行状态应是 SKIPPED 而不是 OK。"""
    sched = _make_scheduler(repo, windows=[])
    monkeypatch.setattr(Scheduler, "_is_source_available", staticmethod(lambda ds: False))

    result = sched.refresh(initial=True)

    assert result.ok is True
    assert result.skipped is True
    assert "目标进程未运行" in result.warning
    assert result.error == ""
    assert result.status.value == "skipped"
    assert repo.get_state(STATE_LAST_SUCCESS, 0) == 0
    assert repo.get_state(STATE_LAST_ERROR, "") == ""
    assert "目标进程未运行" in repo.get_state(STATE_LAST_WARNING, "")


@pytest.mark.unit
def test_refresh_overlap_still_calls_callback(repo: Repository) -> None:
    """重叠刷新被跳过时也必须回调 UI, 避免刷新按钮永久禁用。"""
    seen: list = []
    sched = _make_scheduler(repo, windows=[], on_refreshed=seen.append)
    sched._refresh_lock.acquire()
    try:
        result = sched.refresh()
    finally:
        sched._refresh_lock.release()

    assert result.status.value == "skipped"
    assert result.skipped is True
    assert len(seen) == 1
    assert seen[0] is result


@pytest.mark.unit
def test_start_stop(repo: Repository) -> None:
    """启动/停止调度器。"""
    sched = _make_scheduler(repo, windows=[])
    assert sched.is_running() is False
    sched.start(run_immediately=False)
    assert sched.is_running() is True
    time.sleep(0.1)
    sched.stop()
    assert sched.is_running() is False


@pytest.mark.unit
def test_format_countdown(repo: Repository) -> None:
    """倒计时格式化。"""
    sched = _make_scheduler(repo, windows=[])
    # 未启动
    assert "等待" in sched.format_countdown() or sched.format_countdown() == "等待中…"
    # 启动后 (不立即跑)
    sched._next_run_ts = time.time() + 90
    cd = sched.format_countdown()
    assert "分" in cd


@pytest.mark.unit
def test_double_start_safe(repo: Repository) -> None:
    """重复 start 不创建多个线程。"""
    sched = _make_scheduler(repo, windows=[])
    sched.start(run_immediately=False)
    t1 = sched._thread
    sched.start(run_immediately=False)  # 第二次, 应被忽略
    t2 = sched._thread
    assert t1 is t2
    sched.stop()


@pytest.mark.unit
def test_stop_idempotent(repo: Repository) -> None:
    """stop 多次不报错。"""
    sched = _make_scheduler(repo, windows=[])
    sched.stop()  # 未启动就 stop
    sched.stop()
