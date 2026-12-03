"""性能基准 (Track C) — "超强性能"必须有数字, 不能靠感觉。

本文件用 pytest-benchmark 测热路径延迟, 给出可回归比对的基线:
    - Repository.add_todo (轮询高频写)
    - Repository.list_todos (UI 渲染读取)
    - importance.score_message (每条消息都要打分)
    - due_date.parse_hint_to_due_at (每次 add_todo 都调)
    - quick_add.create_quick_todo (用户每次 + 号)
    - message_parser.decompress (每条微信消息都要解压)

阈值守护:
    单条操作延迟必须 < THRESHOLD, 否则 fail。阈值取"基线 × 5"留足 CI 抖动余量,
    真正的退化 (10x) 才触发, 不误报。

运行::

    # 默认 CI: 只跑阈值守护 (快)
    pytest tests/bench/ -q

    # 完整 benchmark + 对比 (开发用)
    pytest tests/bench/ --benchmark-only --benchmark-compare
"""

from __future__ import annotations

from pathlib import Path

import pytest

# 阈值: 单操作最大允许延迟 (秒)。超过 = 性能退化 fail。
# 取保守值 (基线 ~5x), 只抓真正的 10x 退化。
_ADD_TODO_MAX_S = 0.020  # 20ms (含 due_date 解析)
_LIST_TODOS_MAX_S = 0.050  # 50ms (1000 条)
_SCORE_MSG_MAX_S = 0.005  # 5ms (纯 Python 规则)
_PARSE_DUE_MAX_S = 0.010  # 10ms
_QUICK_ADD_MAX_S = 0.020  # 20ms
_DECOMPRESS_MAX_S = 0.002  # 2ms


# ---------------------------------------------------------------------------
# Repository 写入/读取
# ---------------------------------------------------------------------------


@pytest.fixture()
def repo_with_todos(tmp_path: Path):
    """预填 1000 条待办的 Repository (模拟真实规模)。"""
    from silo.core.repository import Repository

    db = tmp_path / "bench.db"
    r = Repository(db)
    for i in range(1000):
        r.add_todo(
            fingerprint=f"fp-{i}",
            title=f"待办事项 {i}",
            detail=f"详情 {i}" * 5,
            priority=(i % 3) + 1,
        )
    yield r
    r.close()


@pytest.mark.benchmark
def test_add_todo_latency(repo_with_todos) -> None:
    """单次 add_todo (含 due_hint 解析) 必须快 (轮询高频写)。"""
    import time as _time

    repo = repo_with_todos
    start = _time.perf_counter()
    repo.add_todo(
        fingerprint="bench-add-1",
        title="性能基准测试待办",
        due_hint="明天下午3点",
        priority=2,
    )
    elapsed = _time.perf_counter() - start
    assert elapsed < _ADD_TODO_MAX_S, (
        f"add_todo 延迟 {elapsed * 1000:.1f}ms > {_ADD_TODO_MAX_S * 1000:.0f}ms 阈值"
    )


@pytest.mark.benchmark
def test_list_todos_latency_on_1000_rows(repo_with_todos) -> None:
    """list_todos 在 1000 条规模下必须 < 50ms (UI 渲染不能卡)。"""
    import time as _time

    start = _time.perf_counter()
    todos = repo_with_todos.list_todos(limit=200)
    elapsed = _time.perf_counter() - start
    assert len(todos) == 200
    assert elapsed < _LIST_TODOS_MAX_S, (
        f"list_todos 延迟 {elapsed * 1000:.1f}ms > {_LIST_TODOS_MAX_S * 1000:.0f}ms"
    )


@pytest.mark.benchmark
def test_batch_add_todo_throughput(repo_with_todos) -> None:
    """批量写入 100 条 todo, 平均每条 < 5ms (刷新一批消息时不能卡 UI)。"""
    import time as _time

    repo = repo_with_todos
    start = _time.perf_counter()
    for i in range(100):
        repo.add_todo(fingerprint=f"bench-batch-{i}", title=f"批量 {i}")
    elapsed = _time.perf_counter() - start
    per_op = elapsed / 100
    assert per_op < 0.005, f"批量写入平均 {per_op * 1000:.1f}ms/条 > 5ms"


# ---------------------------------------------------------------------------
# 评分热路径 (轮询时每条消息都跑)
# ---------------------------------------------------------------------------


@pytest.mark.benchmark
def test_score_message_latency() -> None:
    """importance.score_message 单次 < 5ms (每条消息都打分)。"""
    import time as _time

    from silo.core.importance import score_message

    cases = [
        ("@我 明天上午把报告发我", "李经理", True),
        ("今天天气真好啊大家", "张三", True),
        ("保研材料下周三截止请务必提交", "李老师", False),
        ("", "x", False),
        ("a" * 500, "长消息发送者", True),
    ]
    start = _time.perf_counter()
    for _ in range(100):
        for text, sender, is_group in cases:
            score_message(text, sender, is_group, self_username="wxid_me")
    elapsed = _time.perf_counter() - start
    per_call = elapsed / 500
    assert per_call < _SCORE_MSG_MAX_S, (
        f"score_message 平均 {per_call * 1000:.2f}ms > {_SCORE_MSG_MAX_S * 1000:.0f}ms"
    )


@pytest.mark.benchmark
def test_filter_messages_throughput(repo_with_todos) -> None:
    """filter_messages 处理 500 条消息 < 200ms (一次刷新的规模)。"""
    import time as _time

    from silo.core.importance import filter_messages
    from silo.core.message_types import MessageType, RawMessage

    msgs = [
        RawMessage(
            source_id=f"src-{i}",
            fingerprint=f"fp-{i}",
            timestamp=1700000000 + i,
            chat_id="wxid_group_test",
            chat_display="测试群",
            is_group=True,
            sender_id=f"sender_{i}",
            sender_display=f"sender_{i}",
            text=f"消息内容 {i} 保研",
            msg_type=MessageType.TEXT,
        )
        for i in range(500)
    ]
    start = _time.perf_counter()
    kept = filter_messages(
        msgs,
        is_group=True,
        self_username="wxid_me",
        chat_weight=50.0,
        repo=repo_with_todos,
        source_wxid="wxid_group_test",
    )
    elapsed = _time.perf_counter() - start
    assert elapsed < 0.200, f"filter_messages 500 条 {elapsed * 1000:.0f}ms > 200ms"
    assert isinstance(kept, list)


# ---------------------------------------------------------------------------
# 日期解析 (add_todo 每次都调)
# ---------------------------------------------------------------------------


@pytest.mark.benchmark
def test_parse_due_date_latency() -> None:
    """parse_hint_to_due_at 单次 < 10ms。"""
    import time as _time

    from silo.core.due_date import parse_hint_to_due_at

    hints = [
        "明天下午3点",
        "周五前",
        "下周一上午",
        "2026-12-25",
        "三天后",
        "今晚8点",
        "",
        "随便写点没有日期的内容",
    ]
    start = _time.perf_counter()
    for _ in range(50):
        for h in hints:
            parse_hint_to_due_at(h)
    elapsed = _time.perf_counter() - start
    per_call = elapsed / (50 * len(hints))
    assert per_call < _PARSE_DUE_MAX_S, (
        f"parse_hint_to_due_at 平均 {per_call * 1000:.2f}ms > {_PARSE_DUE_MAX_S * 1000:.0f}ms"
    )


# ---------------------------------------------------------------------------
# quick_add (用户每次点 + 号)
# ---------------------------------------------------------------------------


@pytest.mark.benchmark
def test_quick_add_latency(repo_with_todos) -> None:
    """create_quick_todo 端到端 < 20ms (用户感知"秒加")。"""
    import time as _time

    from silo.core.quick_add import create_quick_todo

    start = _time.perf_counter()
    result = create_quick_todo(repo_with_todos, "明天下午3点交报告 #1")
    elapsed = _time.perf_counter() - start
    assert result.added
    assert result.title
    assert elapsed < _QUICK_ADD_MAX_S, (
        f"quick_add 延迟 {elapsed * 1000:.1f}ms > {_QUICK_ADD_MAX_S * 1000:.0f}ms"
    )


# ---------------------------------------------------------------------------
# 消息解压 (每条微信消息都要解压)
# ---------------------------------------------------------------------------


@pytest.mark.benchmark
def test_decompress_latency() -> None:
    """message_parser.decompress 明文路径 < 2ms (热路径)。"""
    import time as _time

    from silo.datasources.wechat.message_parser import decompress

    # 明文路径 (ct=0, 最常见)
    text = "这是一条普通的聊天消息,内容不算太长。" * 5
    start = _time.perf_counter()
    for _ in range(1000):
        decompress(text, 0)
    elapsed = _time.perf_counter() - start
    per_call = elapsed / 1000
    assert per_call < _DECOMPRESS_MAX_S, (
        f"decompress 平均 {per_call * 1000:.3f}ms > {_DECOMPRESS_MAX_S * 1000:.0f}ms"
    )


@pytest.mark.benchmark
def test_decompress_bytes_fallback() -> None:
    """decompress bytes (非 zstd) 路径也要快。"""
    import time as _time

    from silo.datasources.wechat.message_parser import decompress

    data = "消息内容".encode()
    start = _time.perf_counter()
    for _ in range(1000):
        decompress(data, 0)
    elapsed = _time.perf_counter() - start
    assert elapsed / 1000 < _DECOMPRESS_MAX_S


# ---------------------------------------------------------------------------
# Agent 首 token 延迟 (scripted provider, 测引擎开销, 不含网络)
# ---------------------------------------------------------------------------


class _InstantProvider:
    """立即返回最终答案的 provider (测 agent 引擎本身开销)。"""

    @property
    def name(self) -> str:
        return "instant"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list, **kwargs):
        from silo.llm.provider import ChatResponse

        return ChatResponse(content="这是即时回答。", model="instant")


@pytest.mark.benchmark
def test_agent_first_response_overhead(repo_with_todos) -> None:
    """Agent 引擎开销 (无 tool, 直答) < 50ms。

    隔离 LLM 网络延迟, 只测我们自己的编排开销。
    """
    import time as _time

    from silo.agent.engine import AgentEngine

    engine = AgentEngine(_InstantProvider(), repo=repo_with_todos)
    start = _time.perf_counter()
    result = engine.run("你好")
    elapsed = _time.perf_counter() - start
    assert result.error == ""
    assert elapsed < 0.050, f"agent 引擎开销 {elapsed * 1000:.1f}ms > 50ms (不含网络)"
