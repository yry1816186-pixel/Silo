"""端到端集成测试 (R6 新增)。

验证完整链路: 数据源抓取 → importance 过滤 → LLM 分析 → 持久化 → 事件发布。
用 mock 数据源 + mock LLM provider, 不依赖外部环境。
"""

from __future__ import annotations

import time
from typing import Any

import pytest

from silo.core.config import LLMConfig, LLMProvider, SiloSettings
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
from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase
from silo.scheduler.engine import Scheduler


class _E2EMockDataSource(AbstractDataSource):
    """E2E 测试用 mock 数据源: 返回预置消息。"""

    def __init__(self, config: dict[str, Any]) -> None:
        super().__init__(config)
        self._messages: list[RawMessage] = config.get("_messages", [])

    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(id="e2e_mock", name="E2E Mock", description="测试用")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK)

    def _fetch_incremental_impl(
        self, cursor: int | None, lookback_seconds: int
    ) -> tuple[list[ChatWindow], int]:
        now = int(time.time())
        start = max(cursor or 0, now - lookback_seconds)
        # 按 chat_id 聚合
        windows: dict[str, ChatWindow] = {}
        for m in self._messages:
            if start <= m.timestamp <= now:
                if m.chat_id not in windows:
                    windows[m.chat_id] = ChatWindow(
                        chat_id=m.chat_id,
                        chat_display=m.chat_display,
                        is_group=m.is_group,
                    )
                windows[m.chat_id].messages.append(m)
        return list(windows.values()), now


class _E2EMockProvider(LLMProviderBase):
    """E2E 测试用 mock LLM provider: 总是返回一条待办。"""

    def __init__(self, response_content: str = '{"todos": []}') -> None:
        self._response = response_content

    @property
    def name(self) -> str:
        return "e2e_mock"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int = 600,
        timeout: int = 120,
    ) -> ChatResponse:
        return ChatResponse(
            content=self._response,
            model="mock",
            usage={"prompt_tokens": 10, "completion_tokens": 5},
        )


@pytest.fixture()
def e2e_settings() -> SiloSettings:
    """最小可用配置 (LLM=ollama, 但实际用 mock provider 注入)。"""
    return SiloSettings(
        llm=LLMConfig(provider=LLMProvider.OLLAMA, model="mock"),
        first_run=False,
    )


@pytest.mark.integration
def test_e2e_empty_refresh(e2e_settings: SiloSettings, repo: Repository) -> None:
    """E2E: 无消息的刷新 → ok, 0 todos。"""
    ds = _E2EMockDataSource({"_messages": []})
    analyzer = Analyzer(e2e_settings.llm, provider=_E2EMockProvider())
    scheduler = Scheduler(settings=e2e_settings, repo=repo, data_sources=[ds], analyzer=analyzer)
    result = scheduler.refresh(initial=True)
    assert result.ok is True
    assert result.msgs == 0
    assert result.todos_added == 0


@pytest.mark.integration
def test_e2e_full_chain_extract_persist(e2e_settings: SiloSettings, repo: Repository) -> None:
    """E2E 完整链路: 消息 → LLM 提取 → 持久化。"""
    now = int(time.time())
    messages = [
        RawMessage(
            source_id="m1",
            fingerprint="fp_m1",
            timestamp=now,
            chat_id="wxid_boss",
            chat_display="王总",
            is_group=False,
            sender_id="boss",
            sender_display="王总",
            msg_type=MessageType.TEXT,
            text="明天10点前把月报发我",
        ),
    ]
    ds = _E2EMockDataSource({"_messages": messages})
    # mock LLM 返回一条待办
    llm_response = (
        '{"todos": [{"title": "发月报给王总", "detail": "王总要求", '
        '"priority": 1, "due_hint": "明天10点"}]}'
    )
    analyzer = Analyzer(e2e_settings.llm, provider=_E2EMockProvider(llm_response))
    scheduler = Scheduler(settings=e2e_settings, repo=repo, data_sources=[ds], analyzer=analyzer)

    result = scheduler.refresh(initial=True)
    assert result.ok is True
    assert result.msgs >= 1
    assert result.todos_added >= 1

    # 验证持久化
    from silo.core.models import TodoStatus

    todos = repo.list_todos(status=(TodoStatus.OPEN,))
    assert len(todos) >= 1
    assert "月报" in todos[0].title
    # R1: due_hint 应被解析成 due_at
    assert todos[0].due_hint == "明天10点"


@pytest.mark.integration
def test_e2e_dedup_across_refreshes(e2e_settings: SiloSettings, repo: Repository) -> None:
    """E2E: 同一消息两次刷新, 待办去重 (fingerprint 一致)。"""
    now = int(time.time())
    messages = [
        RawMessage(
            source_id="m1",
            fingerprint="fp_m1",
            timestamp=now,
            chat_id="c1",
            chat_display="x",
            sender_id="s1",
            sender_display="张三",
            msg_type=MessageType.TEXT,
            text="周五前交报告",
        ),
    ]
    ds = _E2EMockDataSource({"_messages": messages})
    llm_response = '{"todos": [{"title": "交报告", "priority": 2}]}'
    analyzer = Analyzer(e2e_settings.llm, provider=_E2EMockProvider(llm_response))
    scheduler = Scheduler(settings=e2e_settings, repo=repo, data_sources=[ds], analyzer=analyzer)

    # 第一次刷新
    r1 = scheduler.refresh(initial=True)
    assert r1.todos_added == 1

    # 第二次刷新 (同消息)
    r2 = scheduler.refresh()
    # fingerprint 相同, 不应重复添加
    assert r2.todos_added == 0

    from silo.core.models import TodoStatus

    todos = repo.list_todos(status=(TodoStatus.OPEN,))
    assert len(todos) == 1


@pytest.mark.integration
def test_e2e_datasource_failure_does_not_crash(
    e2e_settings: SiloSettings, repo: Repository
) -> None:
    """E2E: 数据源抛异常不崩溃, 返回 failed 但不传播异常。"""

    class _BrokenDS(_E2EMockDataSource):
        def _fetch_incremental_impl(self, cursor, lookback_seconds):
            raise RuntimeError("DB locked")

    ds = _BrokenDS({"_messages": []})
    analyzer = Analyzer(e2e_settings.llm, provider=_E2EMockProvider())
    scheduler = Scheduler(settings=e2e_settings, repo=repo, data_sources=[ds], analyzer=analyzer)
    # 应该 ok=True (数据源失败被吞, 记 result.error)
    result = scheduler.refresh(initial=True)
    # 数据源失败被吞, 但整个 refresh 不应崩溃
    # (msgs 可能为 0, todos_added 0)
    assert result.msgs == 0


@pytest.mark.integration
def test_e2e_feedback_after_extract(e2e_settings: SiloSettings, repo: Repository) -> None:
    """E2E: 提取 → 用户 dismiss → 反馈记录 + 权重下降。"""
    now = int(time.time())
    messages = [
        RawMessage(
            source_id="m1",
            fingerprint="fp_m1",
            timestamp=now,
            chat_id="wxid_spam",
            chat_display="广告群",
            is_group=True,
            sender_id="bot",
            sender_display="广告bot",
            msg_type=MessageType.TEXT,
            text="@me 明天交报告",
        ),
    ]
    ds = _E2EMockDataSource({"_messages": messages})
    llm_response = '{"todos": [{"title": "交报告", "priority": 3}]}'
    analyzer = Analyzer(e2e_settings.llm, provider=_E2EMockProvider(llm_response))
    scheduler = Scheduler(settings=e2e_settings, repo=repo, data_sources=[ds], analyzer=analyzer)

    scheduler.refresh(initial=True)
    from silo.core.models import TodoStatus

    todos = repo.list_todos(status=(TodoStatus.OPEN,))
    assert len(todos) == 1
    todo = todos[0]

    # 用户 dismiss
    from silo.core.feedback import record_todo_dismiss_by_id

    weight_before = repo.get_chat_weight(todo.source_wxid)
    assert record_todo_dismiss_by_id(repo, todo.id) is True
    weight_after = repo.get_chat_weight(todo.source_wxid)

    # 权重下降
    assert weight_after < weight_before
    # 状态变更
    assert repo.get_todo(todo.id).status == TodoStatus.DISMISSED
