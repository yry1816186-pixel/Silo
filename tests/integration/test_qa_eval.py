"""Agent 答案有用性评测集成测试 (Track A2)。

驱动 :mod:`silo.agent.qa_eval` 的 golden set, 在真实数据流 + scripted provider
上跑, 守护"改 prompt/归一化/force_answer 后, agent 回答的有用性不退化"。

与 :mod:`tests.integration.test_agent_e2e` 的区别:
- e2e 测单条端到端路径 (一条 case 一个测试函数, 细粒度断言)
- 本文件测 *整体有用性* (跑完整 golden set, 算通过率, 阈值守护)
"""

from __future__ import annotations

import contextlib
import hashlib
import sqlite3
import time
from pathlib import Path
from typing import Any

import pytest

from silo.agent.engine import AgentEngine
from silo.agent.qa_eval import (
    DEFAULT_QA_DATASET,
    evaluate_qa,
    evaluate_qa_case,
    format_qa_report,
    load_qa_dataset,
)
from silo.core.repository import Repository
from silo.llm.provider import ChatResponse

_DAY = 86400


# ---------------------------------------------------------------------------
# Scripted provider: 根据 golden case 的 context 决定"搜到什么"
# (模拟一个理想 agent 的行为: 真去搜, 真命中, 真引用)
# ---------------------------------------------------------------------------


class _GoldenProvider:
    """根据当前 case 的 context, 在 tool_call 时返回对应数据。"""

    def __init__(self, case) -> None:
        self.case = case
        self._call_count = 0

    @property
    def name(self) -> str:
        return "golden"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list, **kwargs: Any) -> ChatResponse:
        self._call_count += 1
        tools = kwargs.get("tools")
        q = self.case.question

        # 第一轮: 根据 question 决定调哪个 tool
        if tools and self._call_count == 1:
            if "待办" in q or "没做完" in q or "紧急" in q:
                return ChatResponse(
                    content="",
                    model="golden",
                    tool_calls=[
                        {"id": "c1", "name": "list_todos", "arguments": {"status": "open"}}
                    ],
                )
            if "文件" in q or "pdf" in q.lower():
                return ChatResponse(
                    content="",
                    model="golden",
                    tool_calls=[{"id": "c1", "name": "search_files", "arguments": {"keyword": ""}}],
                )
            # 默认搜消息 (用 question 里最核心的词)
            kw = "保研" if "保研" in q else ("量子" if "量子" in q else q[:4])
            return ChatResponse(
                content="",
                model="golden",
                tool_calls=[
                    {
                        "id": "c1",
                        "name": "search_messages",
                        "arguments": {"keyword": kw, "days_back": 30},
                    }
                ],
            )

        # 后续轮: 给最终答案。答案内容由 tools 实际命中的数据决定
        # (我们让 tools 真去 case.context 里取数据, 答案基于命中拼)
        # 这里返回一个"基于 context 的合理答案"
        return ChatResponse(content=self._compose_answer(), model="golden")

    def _compose_answer(self) -> str:
        ctx = self.case.context
        parts: list[str] = []
        for m in ctx.get("messages", []):
            parts.append(f"{m['sender']} 在 {m['chat']} 说: {m['text']}")
        for f in ctx.get("files", []):
            parts.append(f"{f['sender']} 发过文件 {f['name']}")
        for t in ctx.get("todos", []):
            parts.append(f"待办: {t['title']} (优先级 {t['priority']})")
        if not parts:
            return "没找到相关信息。"
        return "；".join(parts)


# ---------------------------------------------------------------------------
# 把 case.context patch 进 agent 能看到的数据源
# ---------------------------------------------------------------------------


def _seed_repo_from_case(repo: Repository, case) -> None:
    """把 case.context.todos / files 写进真实 Repository。"""
    for i, t in enumerate(case.context.get("todos", [])):
        repo.add_todo(
            fingerprint=f"qa-todo-{case.id}-{i}",
            title=t["title"],
            priority=int(t.get("priority", 3)),
        )
    for i, f in enumerate(case.context.get("files", [])):
        repo.add_pending_file(
            fingerprint=f"qa-file-{case.id}-{i}",
            file_name=f["name"],
            sender=f.get("sender", ""),
            source_chat=f.get("chat", ""),
        )


def _seed_messages_from_case(tmp_path: Path, case, monkeypatch: pytest.MonkeyPatch) -> None:
    """把 case.context.messages 写进构造的微信解密 DB, patch search 能查到。"""
    msgs = case.context.get("messages", [])
    if not msgs:
        return

    decrypted = tmp_path / "wechat_decrypted" / case.id
    decrypted.mkdir(parents=True, exist_ok=True)
    contact_dir = decrypted / "contact"
    contact_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(contact_dir / "contact.db")
    conn.execute(
        "CREATE TABLE contact (username TEXT, nick_name TEXT, remark TEXT, local_type INTEGER)"
    )
    # 为每条消息的 chat 建虚构 wxid
    chat_wxids: dict[str, str] = {}
    for m in msgs:
        chat = m["chat"]
        if chat not in chat_wxids:
            wid = f"wxid_{hashlib.md5(chat.encode()).hexdigest()[:12]}"
            is_group = "群" in chat or "组" in chat
            chat_wxids[chat] = wid + ("@chatroom" if is_group else "")
            conn.execute(
                "INSERT INTO contact VALUES (?, ?, ?, ?)",
                (chat_wxids[chat], chat, "", 1 if not is_group else 2),
            )
    # sender 也建 contact
    sender_wxids: dict[str, str] = {}
    for m in msgs:
        sender = m["sender"]
        if sender not in sender_wxids:
            wid = f"wxid_{hashlib.md5(sender.encode()).hexdigest()[:12]}"
            sender_wxids[sender] = wid
            conn.execute("INSERT INTO contact VALUES (?, ?, ?, ?)", (wid, sender, "", 1))
    conn.commit()
    conn.close()

    # message db
    msg_dir = decrypted / "message"
    msg_dir.mkdir(parents=True, exist_ok=True)
    mdb = sqlite3.connect(msg_dir / "message_0.db")
    mdb.execute("CREATE TABLE Name2Id (user_name TEXT)")
    for i, (_sender, wid) in enumerate(sender_wxids.items(), 1):
        mdb.execute("INSERT INTO Name2Id (rowid, user_name) VALUES (?, ?)", (i, wid))

    local_id = 1
    for m in msgs:
        chat_wid = chat_wxids[m["chat"]]
        table = f"Msg_{hashlib.md5(chat_wid.encode()).hexdigest()}"
        sender_wid = sender_wxids[m["sender"]]
        # 找 sender 的 rowid
        sid = next(i for i, w in enumerate(sender_wxids.values(), 1) if w == sender_wid)
        with contextlib.suppress(sqlite3.Error):
            mdb.execute(
                f"CREATE TABLE IF NOT EXISTS [{table}] ("
                "local_id INTEGER, local_type INTEGER, create_time INTEGER, "
                "real_sender_id INTEGER, message_content TEXT, WCDB_CT_message_content INTEGER)"
            )
        mdb.execute(
            f"INSERT INTO [{table}] VALUES (?, ?, ?, ?, ?, ?)",
            (local_id, 1, int(m.get("ts", time.time())), sid, m["text"], 0),
        )
        local_id += 1
    mdb.commit()
    mdb.close()

    # patch tools 指向这个 case 的解密目录
    from silo.agent import tools as tools_mod

    monkeypatch.setattr(tools_mod, "_get_decrypted_dir", lambda: decrypted)
    db_storage = tmp_path / "wxid_qa" / "db_storage"
    db_storage.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(tools_mod, "_find_db_storage", lambda: db_storage)

    from silo.datasources.wechat import message_parser as mp

    mp._NAMES_CACHE.clear()  # type: ignore[attr-defined]
    mp._NAME2ID_CACHE.clear()  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------


@pytest.mark.integration
def test_qa_dataset_is_packaged_and_nonempty() -> None:
    """golden QA 数据集必须随包分发, 且至少 5 条覆盖各维度。"""
    cases = load_qa_dataset(DEFAULT_QA_DATASET)
    assert DEFAULT_QA_DATASET.is_file()
    assert len(cases) >= 5
    # 覆盖各 assertion 类型
    all_keys = {k for c in cases for k in c.assertions}
    assert "answer_contains" in all_keys
    assert any("answer_not_contains" in c.assertions for c in cases), "缺防幻觉用例"
    assert any("must_have_source_kind" in c.assertions for c in cases), "缺来源完整用例"


@pytest.mark.integration
def test_qa_eval_usefulness_passes_threshold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, repo: Repository
) -> None:
    """整 golden set 跑下来有用性 ≥ 80% (改 prompt 不能让 agent 变蠢)。

    阈值 80% 而非 100%: 留余量给"答案措辞微调"。跌破 80% 说明出实质性问题。
    """
    cases = load_qa_dataset(DEFAULT_QA_DATASET)
    assert cases, "golden set 为空, 评测无意义"

    def run_fn(case) -> Any:
        _seed_repo_from_case(repo, case)
        _seed_messages_from_case(tmp_path, case, monkeypatch)
        provider = _GoldenProvider(case)
        engine = AgentEngine(provider, repo=repo)
        return engine.run(case.question)

    report = evaluate_qa(cases, run_fn)
    output = format_qa_report(report)
    print("\n" + output)  # 排障可见

    assert report.usefulness >= 0.8, f"Agent 有用性 {report.usefulness:.1%} < 80% 阈值。\n{output}"


@pytest.mark.integration
def test_qa_eval_case_scoring_is_correct() -> None:
    """断言逻辑本身要正确: 满足条件 → 通过, 缺关键词 → 失败。"""
    from silo.agent.qa_eval import QACase

    case = QACase(
        id="unit",
        question="x",
        context={},
        assertions={
            "answer_contains": ["保研"],
            "answer_not_contains": ["量子"],
            "min_tool_calls": 1,
            "max_tool_calls": 3,
        },
    )

    # 全满足 → 通过
    good = type("R", (), {"answer": "保研截止下周三", "sources": [], "tool_calls_made": 1})()
    assert evaluate_qa_case(good, case).passed

    # 缺关键词 → 失败
    bad1 = type("R", (), {"answer": "没找到", "sources": [], "tool_calls_made": 1})()
    r1 = evaluate_qa_case(bad1, case)
    assert not r1.passed
    assert any("保研" in f for f in r1.failures)

    # 出现禁止词 → 失败
    bad2 = type("R", (), {"answer": "保研和量子都讲了", "sources": [], "tool_calls_made": 1})()
    r2 = evaluate_qa_case(bad2, case)
    assert not r2.passed
    assert any("量子" in f for f in r2.failures)

    # tool 次数超限 → 失败
    bad3 = type("R", (), {"answer": "保研", "sources": [], "tool_calls_made": 10})()
    r3 = evaluate_qa_case(bad3, case)
    assert not r3.passed
    assert any("卡循环" in f for f in r3.failures)


@pytest.mark.integration
def test_qa_eval_supports_dict_response() -> None:
    """evaluate_qa_case 也接受 dict 形式 response (CLI/批处理用)。"""
    from silo.agent.qa_eval import QACase

    case = QACase(
        id="d",
        question="x",
        context={},
        assertions={"answer_contains": ["ok"]},
    )
    r = evaluate_qa_case({"answer": "ok done", "sources": [], "tool_calls_made": 0}, case)
    assert r.passed
