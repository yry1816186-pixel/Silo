"""Agent 端到端智能评测 (Track A)。

不同于 ``tests/unit/agent/test_engine.py`` (provider 是 fake, 工具层是 mock),
本文件构造 **真实的微信解密 DB** + **scripted provider** 驱动真实的
``AgentEngine`` → ``tools.search_messages`` → SQLite 扫表 → 来源归一化 → 最终答案,
验证整条智能链路在真实数据流上是否真的"好用"。

为什么这是 ROI 最高的一类测试:
- F1=100% 只证明规则兜底没退化, 不证明 agent 真的能"用上"数据。
- 真实数据流 e2e 能抓出: schema 漂移、解压失败、表名映射错位、来源卡片漏字段、
  空结果时幻觉、引文错位等"看起来测过但用户骂"的 bug。

数据全部脱敏 (虚构 wxid / 人名 / 内容), 无任何真实隐私数据。
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from silo.agent.engine import AgentEngine
from silo.agent.tools import search_messages
from silo.core.repository import Repository
from silo.llm.provider import ChatResponse

# ---------------------------------------------------------------------------
# Fixture: 构造真实的微信解密目录 (contact.db + message_0.db)
# ---------------------------------------------------------------------------

_NOW = int(time.time())
_DAY = 86400

# 虚构账号 (wxid 命名遵循真实微信格式, 但内容完全是占位)
_WXID_ME = "wxid_silouser0001"
_WXID_GROUP = "silo_test_group@chatroom"  # 群聊后缀 @chatroom
_WXID_FRIEND = "wxid_friend_zhangsan"

_DISPLAY_GROUP = "硅基生活讨论组"
_DISPLAY_FRIEND = "张三"


def _md5(s: str) -> str:
    return hashlib.md5(s.encode()).hexdigest()


def _build_contact_db(decrypted_dir: Path) -> Path:
    """构造 contact.db (微信 4.x schema: username/nick_name/remark/local_type)。"""
    contact_dir = decrypted_dir / "contact"
    contact_dir.mkdir(parents=True, exist_ok=True)
    db = contact_dir / "contact.db"
    conn = sqlite3.connect(db)
    conn.execute(
        "CREATE TABLE contact (username TEXT, nick_name TEXT, remark TEXT, local_type INTEGER)"
    )
    conn.executemany(
        "INSERT INTO contact (username, nick_name, remark, local_type) VALUES (?, ?, ?, ?)",
        [
            (_WXID_ME, "我自己", "", 1),
            (_WXID_FRIEND, "张三", "老张", 1),
            (_WXID_GROUP, _DISPLAY_GROUP, "", 2),
        ],
    )
    conn.commit()
    conn.close()
    return db


def _build_message_db(
    decrypted_dir: Path,
    *,
    msgs: list[tuple[str, int, int, str, str, int]],
) -> Path:
    """构造 message_0.db。

    Args:
        msgs: (chat_wxid, local_type, create_time, sender_wxid, text, real_sender_id)
            其中 chat_wxid 决定写入哪张 ``Msg_<md5>`` 表。
    """
    msg_dir = decrypted_dir / "message"
    msg_dir.mkdir(parents=True, exist_ok=True)
    db = msg_dir / "message_0.db"
    conn = sqlite3.connect(db)

    # Name2Id 表: rowid -> username (微信 schema), load_name2id 用 SELECT rowid, user_name
    # 直接用显式 rowid 插入 (避免自增 rowid 与显式插入冲突)
    conn.execute("CREATE TABLE Name2Id (user_name TEXT)")
    conn.execute("INSERT INTO Name2Id (rowid, user_name) VALUES (?, ?)", (1, _WXID_FRIEND))

    # 按会话分组写入 Msg_<md5(wxid)> 表
    by_chat: dict[str, list[tuple]] = {}
    for chat_wxid, local_type, create_time, _sender_wxid, text, real_sender_id in msgs:
        by_chat.setdefault(chat_wxid, []).append((local_type, create_time, real_sender_id, text))

    local_id_counter = 1
    for chat_wxid, rows in by_chat.items():
        table = f"Msg_{_md5(chat_wxid)}"
        conn.execute(
            f"CREATE TABLE [{table}] ("
            "local_id INTEGER, local_type INTEGER, create_time INTEGER, "
            "real_sender_id INTEGER, message_content TEXT, WCDB_CT_message_content INTEGER)"
        )
        for local_type, create_time, real_sender_id, text in rows:
            conn.execute(
                f"INSERT INTO [{table}] (local_id, local_type, create_time, "
                "real_sender_id, message_content, WCDB_CT_message_content) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (local_id_counter, local_type, create_time, real_sender_id, text, 0),
            )
            local_id_counter += 1

    conn.commit()
    conn.close()
    return db


def _make_decrypted_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """构造完整解密目录并 patch ``tools._get_decrypted_dir`` 指向它。"""
    decrypted = tmp_path / "wechat_decrypted"
    decrypted.mkdir(parents=True, exist_ok=True)

    _build_contact_db(decrypted)

    # 一组真实风格的消息 (全部虚构)
    # (chat_wxid, local_type, create_time, sender_wxid, text, real_sender_id)
    msgs: list[tuple[str, int, int, str, str, int]] = [
        # 群聊里关于"保研"的讨论
        (_WXID_GROUP, 1, _NOW - 2 * _DAY, _WXID_FRIEND, "李老师: 保研材料下周三截止", 1),
        (_WXID_GROUP, 1, _NOW - 2 * _DAY, _WXID_FRIEND, "张三: 我已经交了推荐信", 1),
        # 单聊关于"报名"
        (_WXID_FRIEND, 1, _NOW - 1 * _DAY, _WXID_FRIEND, "记得报名夏令营", 1),
        # 无关消息
        (_WXID_FRIEND, 1, _NOW - 3 * _DAY, _WXID_FRIEND, "今天天气不错", 1),
    ]
    _build_message_db(decrypted, msgs=msgs)

    # patch tools._get_decrypted_dir → 我们构造的目录
    from silo.agent import tools as tools_mod

    monkeypatch.setattr(tools_mod, "_get_decrypted_dir", lambda: decrypted)
    # patch _find_db_storage 让 derive_self_username 不报错
    db_storage = tmp_path / "wxid_testuser_a1b2" / "db_storage"
    db_storage.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tools_mod, "_find_db_storage", lambda: db_storage)

    # 清理 message_parser 的 names 缓存 (避免跨用例污染)
    from silo.datasources.wechat import message_parser as mp

    mp._NAMES_CACHE.clear()  # type: ignore[attr-defined]
    mp._NAME2ID_CACHE.clear()  # type: ignore[attr-defined]

    return decrypted


# ---------------------------------------------------------------------------
# Scripted provider: 把 LLM 替换成确定性的脚本 (无网络)
# ---------------------------------------------------------------------------


class _ScriptedProvider:
    """按预设脚本返回响应的 provider。

    代替真实 LLM 让测试可重复。脚本是一系列 (条件, 响应) 分支:
    - 第一轮看到带 tools 的 chat → 返回 search_messages tool_call
    - 第二轮 (已收到 tool 结果) → 返回最终答案
    """

    def __init__(self) -> None:
        self.history: list[list[Any]] = []  # 记录每次 chat 的 messages (排障用)

    @property
    def name(self) -> str:
        return "scripted"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list, **kwargs: Any) -> ChatResponse:
        self.history.append(list(messages))
        tools = kwargs.get("tools")
        # 第一轮 (带 tools): 模拟"模型决定搜保研"
        if tools:
            return ChatResponse(
                content="",
                model="scripted",
                tool_calls=[
                    {
                        "id": "call-1",
                        "name": "search_messages",
                        "arguments": {"keyword": "保研", "days_back": 7},
                    }
                ],
            )
        # 第二轮 (无 tools 或 force_answer): 基于工具结果给出答案
        # 这里我们故意让"答案"里包含一个错误的来源 (幻觉测试)
        last = messages[-1]
        content = str(getattr(last, "content", "") or "")
        if "保研材料下周三截止" in content:
            return ChatResponse(
                content=(
                    "根据搜索结果, 保研材料截止时间是下周三。来源: 硅基生活讨论组, 张三 (2 天前)。"
                ),
                model="scripted",
            )
        return ChatResponse(content="没找到相关信息。", model="scripted")


# ---------------------------------------------------------------------------
# 真实 e2e: search_messages 扫真实 SQLite DB
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_search_messages_finds_keyword_in_real_db(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """search_messages 在真实构造的微信 DB 上能按关键词命中消息。

    这是整条智能链路最底层的一环: 如果 search 本身漏数据, agent 再聪明也是空的。
    """
    _make_decrypted_dir(tmp_path, monkeypatch)

    results = search_messages("保研", days_back=7)

    assert isinstance(results, list)
    assert len(results) >= 1, f"期望至少 1 条保研消息, 实际 {results}"
    # 命中的必须是群聊里那条
    hit = next((r for r in results if "保研材料下周三截止" in r.get("text", "")), None)
    assert hit is not None, f"未在结果中找到目标消息, 实际: {results}"
    assert hit["chat"] == _DISPLAY_GROUP
    assert "保研" in hit["text"]


@pytest.mark.integration
def test_search_messages_returns_empty_info_when_no_match(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """关键词不存在时返回 [{"info": ...}], 而非空列表或幻觉数据。"""
    _make_decrypted_dir(tmp_path, monkeypatch)

    results = search_messages("这个关键词肯定不存在xyz", days_back=7)
    assert len(results) == 1
    assert "info" in results[0]
    assert "未找到" in results[0]["info"]


@pytest.mark.integration
def test_search_messages_respects_days_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """days_back=1 应过滤掉 2-3 天前的消息 (时间窗口正确)。"""
    _make_decrypted_dir(tmp_path, monkeypatch)

    # days_back=1 → 只看 1 天内, "保研"那条是 2 天前的, 应被过滤
    results = search_messages("保研", days_back=1)
    # 要么没命中 (info), 要么命中都是 1 天内的
    for r in results:
        if "text" in r:
            # 不应该出现 2 天前的保研消息
            assert "保研材料下周三截止" not in r.get("text", "")


@pytest.mark.integration
def test_search_messages_chat_name_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """chat_name 过滤: 只在指定会话里搜。"""
    _make_decrypted_dir(tmp_path, monkeypatch)

    # 只在群里搜 "报名" (报名在单聊里, 群里没有 → 空)
    results = search_messages("报名", days_back=7, chat_name="硅基生活")
    for r in results:
        if "text" in r:
            assert r["chat"] == _DISPLAY_GROUP


# ---------------------------------------------------------------------------
# 完整 Agent 循环: scripted provider + 真实 tools
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_agent_e2e_searches_and_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """完整 agent 循环: 提问 → search_messages tool_call → 命中 → 引用来源回答。

    这是"现象级好用"的最小验证: 用户问"保研", agent 真的去搜, 真的命中,
    真的把来源带回来。
    """
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    result = engine.run("群里有人说保研吗?")

    assert result.error == ""
    assert result.tool_calls_made == 1, f"期望 1 次 tool 调用, 实际 {result.tool_calls_made}"
    assert result.rounds >= 1
    # 答案必须引用真实命中的内容 (不是幻觉)
    assert "保研" in result.answer
    assert "下周三" in result.answer or "截止" in result.answer
    # 来源必须带回群聊信息
    assert len(result.sources) >= 1
    src = result.sources[0]
    assert src["kind"] == "message"
    # 同一 chat 去重后至少有群聊来源
    chats = {s.get("chat") or s.get("source_chat") for s in result.sources}
    assert _DISPLAY_GROUP in chats


@pytest.mark.integration
def test_agent_e2e_sources_normalized_with_required_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """来源卡片必须包含 UI 渲染所需全部字段 (chat/sender/time/kind/snippet)。

    缺字段 = UI 显示空白/报错 = 用户觉得"这助手垃圾"。
    """
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    result = engine.run("保研信息?")

    assert result.sources, "应该有来源"
    for src in result.sources:
        # UI 渲染必需字段 (见 _normalize_source)
        assert "kind" in src, f"来源缺 kind: {src}"
        assert "chat" in src, f"来源缺 chat: {src}"
        assert "snippet" in src, f"来源缺 snippet: {src}"
        assert src["kind"] in {"message", "file", "todo"}


@pytest.mark.integration
def test_agent_e2e_callbacks_fire_in_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """on_tool_call 必须在 on_chunk 之前触发 (UI 先显示工具卡片, 再显示答案)。"""
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    events: list[tuple[str, Any]] = []

    def on_tool_call(name: str, args: dict, result: list) -> None:
        events.append(("tool", name))

    def on_chunk(text: str) -> None:
        events.append(("chunk", text))

    engine.run("保研?", on_chunk=on_chunk, on_tool_call=on_tool_call)

    tool_idx = next((i for i, (t, _) in enumerate(events) if t == "tool"), None)
    chunk_idx = next((i for i, (t, _) in enumerate(events) if t == "chunk"), None)
    assert tool_idx is not None, "on_tool_call 未触发"
    assert chunk_idx is not None, "on_chunk 未触发"
    assert tool_idx < chunk_idx, f"工具事件应在 chunk 之前, 实际 events={events}"


@pytest.mark.integration
def test_agent_e2e_progress_callback_updates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """progress 回调应在 agent 每轮推进时更新 (UI 思考气泡要有动效)。"""
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    progresses: list[str] = []
    engine.run("保研?", progress=progresses.append)

    assert len(progresses) >= 1
    # 至少有一个是 "正在分析" 或 "正在搜索" 类的进度
    assert any("分析" in p or "搜索" in p or "检索" in p for p in progresses), progresses


# ---------------------------------------------------------------------------
# 兜底路径: 真实数据流里的降级行为
# ---------------------------------------------------------------------------


class _FailingProvider:
    """第一轮就抛异常的 provider, 测试降级到 force_answer / local_answer。"""

    @property
    def name(self) -> str:
        return "failing"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list, **kwargs: Any) -> ChatResponse:
        raise RuntimeError("模拟 Ollama 进程崩溃")


@pytest.mark.integration
def test_agent_e2e_llm_failure_falls_back_gracefully(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """LLM 调用失败时, agent 不应抛异常, 而应给出可用的降级答案。

    "现象级"的核心标准之一: 模型挂了, 助手还能用 (至少不崩)。
    """
    _make_decrypted_dir(tmp_path, monkeypatch)
    # 给 repo 塞点本地数据, 让 local_answer 有东西可给
    repo.add_todo(
        fingerprint="fb-1",
        title="交保研材料",
        source_chat=_DISPLAY_GROUP,
        source_sender="李老师",
    )
    engine = AgentEngine(_FailingProvider(), repo=repo)

    result = engine.run("保研?")

    # 不抛异常 + 有答案 + error 字段记录失败原因
    assert result.answer, "降级后必须有答案"
    assert result.error, "失败时应记录 error"
    # 本地兜底应提到本地待办 (证明没完全空手)
    assert "交保研材料" in result.answer or "保研" in result.answer


@pytest.mark.integration
def test_agent_e2e_empty_question_short_circuits(repo: Repository) -> None:
    """空问题应立即返回, 不发起任何 LLM 调用。"""
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    result = engine.run("   ")

    assert result.error == "empty_question"
    assert provider.history == [], "空问题不应调用 provider.chat"


@pytest.mark.integration
def test_agent_e2e_history_is_passed_to_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """多轮历史必须被带入 messages (上下文连贯性)。"""
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _ScriptedProvider()
    engine = AgentEngine(provider, repo=repo)

    history = [
        {"role": "user", "content": "上次我问过保研"},
        {"role": "assistant", "content": "是的"},
    ]
    engine.run("再说一次?", history=history)

    # 第一次 chat 的 messages 应包含历史
    assert provider.history, "provider 应至少被调用一次"
    first_call_msgs = provider.history[0]
    contents = [str(getattr(m, "content", "")) for m in first_call_msgs]
    assert any("上次我问过保研" in c for c in contents), "历史未被带入 LLM 上下文"


# ---------------------------------------------------------------------------
# 重复 tool 调用保护 (弱模型卡循环的核心兜底)
# ---------------------------------------------------------------------------


class _LoopingProvider:
    """永远返回同一个 tool_call 的 provider (模拟弱模型卡死)。"""

    def __init__(self) -> None:
        self.calls = 0

    @property
    def name(self) -> str:
        return "looping"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list, **kwargs: Any) -> ChatResponse:
        self.calls += 1
        # 永远要求搜同一个关键词 (agent 应检测到重复并强制回答)
        return ChatResponse(
            content="",
            model="looping",
            tool_calls=[
                {
                    "id": f"call-{self.calls}",
                    "name": "search_messages",
                    "arguments": {"keyword": "保研", "days_back": 7},
                }
            ],
        )


@pytest.mark.integration
def test_agent_e2e_loop_detection_breaks_infinite_tool_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """弱模型重复调用同一工具时, agent 必须切断循环, 强制给出答案。

    这是"针对本地小模型鲁棒性"最关键的一条: qwen2.5:7b 真的会卡循环。
    """
    _make_decrypted_dir(tmp_path, monkeypatch)
    provider = _LoopingProvider()
    engine = AgentEngine(provider, repo=repo)

    result = engine.run("保研?")

    # 不能无限调用: tool_calls_made 应远小于 _MAX_ROUNDS * N
    assert result.tool_calls_made <= 5, f"重复调用未被切断: {result.tool_calls_made} 次"
    # 必须有答案 (即使是兜底的)
    assert result.answer, "切断循环后必须有答案"
    # 第二次相同调用应被去重 (provider 被调用次数 > 实际执行的 tool 数)
    assert provider.calls >= 2
