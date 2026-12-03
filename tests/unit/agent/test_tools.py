"""``silo.agent.tools`` tests."""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass
from pathlib import Path

import pytest
from tests.fixtures.mock_wechat_db import build_mock_decrypted_db

from silo.agent.tools import get_message_context, list_todos, search_files, search_messages
from silo.core.models import Priority
from silo.core.repository import Repository
from silo.datasources.base import Contact, RawMessage
from silo.datasources.wechat import message_parser as mp


@pytest.mark.unit
def test_list_todos_returns_rich_metadata(repo: Repository) -> None:
    """Agent 待办工具返回 AI 回答需要的来源、发送人和置信度。"""
    repo.add_todo(
        fingerprint="fp1",
        title="提交报告",
        detail="王老师说明天交",
        source_chat="项目群",
        source_sender="王老师",
        source_sender_id="u1",
        source_msg_ts=1_700_000_000,
        priority=Priority.HIGH,
        due_hint="明天",
        confidence=0.82,
    )

    result = list_todos(repo=repo)

    assert result[0]["title"] == "提交报告"
    assert result[0]["priority"] == 1
    assert result[0]["source_chat"] == "项目群"
    assert result[0]["sender"] == "王老师"
    assert result[0]["confidence"] == 0.82
    assert result[0]["time"]


@pytest.mark.unit
def test_list_todos_coerces_agent_arguments(repo: Repository) -> None:
    """Agent 工具能容忍模型传来的空 status 和字符串 limit。"""
    repo.add_todo(fingerprint="fp1", title="报名")

    result = list_todos(status=None, limit="5", repo=repo)  # type: ignore[arg-type]

    assert result[0]["title"] == "报名"


@dataclass
class _FakeDataSource:
    """Minimal data source for context parsing tests."""

    seen_ts: int = 0

    def list_contacts(self):
        yield Contact(id="chat1", display="项目群", is_group=True)

    def fetch_context(self, chat_id: str, around_timestamp: int, count: int = 20):
        self.seen_ts = around_timestamp
        return [
            RawMessage(
                source_id="1",
                fingerprint="f1",
                timestamp=around_timestamp,
                chat_id=chat_id,
                chat_display="项目群",
                sender_display="王老师",
                text="明天提交报告",
            )
        ]


@pytest.mark.unit
def test_get_message_context_parses_month_day() -> None:
    """Agent 上下文工具能解析 MM-DD 日期, 不再调用 struct_time.replace。"""
    ds = _FakeDataSource()
    result = get_message_context("项目群", around_date="06-15", data_sources=[ds])

    parsed = dt.datetime.fromtimestamp(ds.seen_ts)
    assert parsed.month == 6
    assert parsed.day == 15
    assert result[0]["chat"] == "项目群"


@pytest.mark.unit
def test_get_message_context_rejects_empty_chat_name() -> None:
    """空会话名不能误匹配第一条联系人。"""
    ds = _FakeDataSource()

    result = get_message_context("", data_sources=[ds])

    assert result == [{"error": "会话名不能为空"}]


# ---- search_messages / search_files (mock 解密 db) ----


@pytest.fixture()
def wechat_cache_dir(monkeypatch, tmp_path: Path):
    """把 _get_decrypted_dir 指向临时目录, 并清理解析缓存。

    不预建 db —— 各测试自行 build_mock_decrypted_db 到独立子目录, 避免
    重复 CREATE TABLE 冲突。暴露 tmp_path 供测试构造 db。
    """
    mp.clear_parser_cache()
    monkeypatch.setattr("silo.agent.tools._get_decrypted_dir", lambda: tmp_path)
    monkeypatch.setattr("silo.agent.tools._find_db_storage", lambda: None)
    yield tmp_path
    mp.clear_parser_cache()


@pytest.mark.integration
def test_search_messages_finds_keyword(wechat_cache_dir: Path) -> None:
    """search_messages 能从解密 db 搜出关键词命中。"""
    now = int(time.time())
    build_mock_decrypted_db(
        wechat_cache_dir,
        contacts={"wxid_search": {"nick_name": "搜索对象", "remark": ""}},
        messages=[
            {
                "chat_wxid": "wxid_search",
                "sender_wxid": "wxid_search",
                "type": 1,
                "text": "记得交季度报告",
                "timestamp": now - 60,
            }
        ],
    )
    mp.clear_parser_cache()  # build 改了 mtime, 清掉可能残留的空缓存

    results = search_messages("季度报告", days_back=1)
    hits = [r for r in results if "text" in r]
    assert any("季度报告" in r["text"] or r["text"].startswith("记得交") for r in hits), results


@pytest.mark.integration
def test_search_files_scans_type49_messages(wechat_cache_dir: Path) -> None:
    """search_files 从解密 db 扫 type=49 文件消息 (回归: 旧代码对 tuple 调 .get 会崩)。"""
    now = int(time.time())
    build_mock_decrypted_db(
        wechat_cache_dir,
        contacts={"wxid_file": {"nick_name": "文件发送者", "remark": ""}},
        messages=[
            {
                "chat_wxid": "wxid_file",
                "sender_wxid": "wxid_file",
                "type": 49,
                "file_name": "项目计划.docx",
                "file_size": 20480,
                "timestamp": now - 60,
            }
        ],
    )
    mp.clear_parser_cache()

    # 不传 repo -> 只扫解密 db 的 type=49 消息
    results = search_files("项目计划", repo=None, limit=10)
    found = [r for r in results if "name" in r]
    assert any(r["name"] == "项目计划.docx" for r in found), results
    # size 字段正确 (旧 bug: tuple 没有 .get, 会 AttributeError)
    plan = next(r for r in found if r["name"] == "项目计划.docx")
    assert plan["size"] == "20480"


# ---------------------------------------------------------------------------
# Phase cov: 辅助函数 + 边界分支
# ---------------------------------------------------------------------------


class TestCoerceInt:
    def test_int(self) -> None:
        from silo.agent.tools import _coerce_int

        assert _coerce_int(5, 10) == 5

    def test_string(self) -> None:
        from silo.agent.tools import _coerce_int

        assert _coerce_int("7", 10) == 7

    def test_float(self) -> None:
        from silo.agent.tools import _coerce_int

        assert _coerce_int(3.9, 10) == 3

    def test_invalid_returns_default(self) -> None:
        from silo.agent.tools import _coerce_int

        assert _coerce_int("abc", 10) == 10
        assert _coerce_int(None, 10) == 10
        assert _coerce_int([1], 10) == 10

    def test_clamped(self) -> None:
        from silo.agent.tools import _coerce_int

        assert _coerce_int(0, 10, min_value=1) == 1
        assert _coerce_int(999, 10, max_value=100) == 100
        assert _coerce_int(-5, 10, min_value=1) == 1


class TestFormatTime:
    def test_zero_returns_empty(self) -> None:
        from silo.agent.tools import _format_time

        assert _format_time(0) == ""

    def test_valid_ts(self) -> None:
        from silo.agent.tools import _format_time

        s = _format_time(1700000000)
        assert "2023" in s or "-" in s

    def test_invalid_ts(self) -> None:
        from silo.agent.tools import _format_time

        # 巨大负值不会崩 (localtime 可能抛 OSError/ValueError → 回退 str(ts))
        result = _format_time(-99999999999999999)
        assert isinstance(result, str)


class TestGetDecryptedDir:
    def test_returns_path_under_cache(self) -> None:
        from silo.agent.tools import _get_decrypted_dir

        d = _get_decrypted_dir()
        assert d.name == "wechat_decrypted"


class TestListTodosEdgeCases:
    def test_no_repo_returns_error(self) -> None:
        result = list_todos(repo=None)
        assert result == [{"error": "Repository 不可用"}]

    def test_empty_returns_info(self, repo: Repository) -> None:
        result = list_todos(repo=repo)
        assert len(result) == 1
        assert "info" in result[0]

    def test_status_all(self, repo: Repository) -> None:
        repo.add_todo(fingerprint="fp1", title="t1")
        result = list_todos(status="all", repo=repo)
        assert result[0]["title"] == "t1"

    def test_status_done(self, repo: Repository) -> None:
        from silo.core.models import TodoStatus

        repo.add_todo(fingerprint="fp1", title="done1", status=TodoStatus.DONE)
        result = list_todos(status="done", repo=repo)
        assert result[0]["title"] == "done1"

    def test_status_invalid_falls_back_open(self, repo: Repository) -> None:
        repo.add_todo(fingerprint="fp1", title="open1")
        result = list_todos(status="bogus", repo=repo)
        assert result[0]["title"] == "open1"

    def test_repo_exception_returns_error(self) -> None:
        from unittest.mock import MagicMock

        bad_repo = MagicMock()
        bad_repo.list_todos.side_effect = RuntimeError("db locked")
        result = list_todos(repo=bad_repo)
        assert result == [{"error": "查询待办失败"}]

    def test_with_due_at(self, repo: Repository) -> None:
        repo.add_todo(fingerprint="fp1", title="有截止")
        tid = repo.list_todos()[0].id
        repo.update_todo_due(tid, 1700000000.0)
        result = list_todos(repo=repo)
        assert result[0]["due_at"]


class TestSearchFilesEdgeCases:
    def test_no_match_returns_info(self, repo: Repository) -> None:
        result = search_files("不存在的文件xyz", repo=repo, limit=5)
        assert len(result) == 1
        assert "info" in result[0]

    def test_keyword_filter(self, repo: Repository) -> None:
        repo.add_pending_file(
            fingerprint="fp1", file_name="报告.pdf", sender="张三", source_chat="群"
        )
        repo.add_pending_file(
            fingerprint="fp2", file_name="照片.jpg", sender="李四", source_chat="群"
        )
        result = search_files("报告", repo=repo, limit=10)
        assert any(r["name"] == "报告.pdf" for r in result)
        assert not any(r["name"] == "照片.jpg" for r in result)

    def test_sender_keyword(self, repo: Repository) -> None:
        repo.add_pending_file(
            fingerprint="fp1", file_name="x.pdf", sender="王老师", source_chat="群"
        )
        result = search_files("王老师", repo=repo, limit=10)
        assert any(r["sender"] == "王老师" for r in result)

    def test_limit_caps_results(self, repo: Repository) -> None:
        for i in range(5):
            repo.add_pending_file(
                fingerprint=f"fp{i}", file_name=f"f{i}.pdf", sender="s", source_chat="c"
            )
        result = search_files("", repo=repo, limit=2)
        assert len(result) == 2


class TestGetMessageContextEdgeCases:
    def test_no_data_sources_falls_back_to_search(self) -> None:
        # chat_name 非空 + 无 data_sources → 调 search_messages (可能返回 info)
        result = get_message_context("测试会话", data_sources=None)
        assert isinstance(result, list)

    def test_empty_chat_name_with_data_sources(self) -> None:
        result = get_message_context("", data_sources=[object()])
        assert len(result) == 1
        assert "error" in result[0]

    def test_not_found_chat(self) -> None:
        ds = _FakeDataSource()
        result = get_message_context("不存在", data_sources=[ds])
        assert any("error" in r for r in result)

    def test_date_parsing(self) -> None:
        ds = _FakeDataSource()
        # around_date 用 "06-15" 格式; chat_name 匹配 _FakeDataSource 的 "项目群"
        result = get_message_context("项目群", around_date="06-15", data_sources=[ds])
        assert any("项目群" in r.get("chat", "") for r in result)

    def test_invalid_date_falls_back_to_now(self) -> None:
        ds = _FakeDataSource()
        result = get_message_context("项目群", around_date="notadate", data_sources=[ds])
        assert any("项目群" in r.get("chat", "") for r in result)


class TestFindDbStorage:
    def test_no_wechat_config_returns_none(self) -> None:
        from unittest.mock import patch

        from silo.agent.tools import _find_db_storage

        with patch("silo.core.config.load_settings") as ls:
            ls.return_value.datasources = []
            assert _find_db_storage() is None

    def test_wechat_config_returns_path(self, tmp_path: Path) -> None:
        from unittest.mock import patch

        from silo.agent.tools import _find_db_storage

        wx_dir = tmp_path / "wx"
        wx_dir.mkdir()

        class _Entry:
            backend = "wechat"
            db_dir = str(wx_dir)

        with patch("silo.core.config.load_settings") as ls:
            ls.return_value.datasources = [_Entry()]
            result = _find_db_storage()
        assert result is not None
        assert result == wx_dir

    def test_exception_returns_none(self) -> None:
        from unittest.mock import patch

        from silo.agent.tools import _find_db_storage

        with patch("silo.core.config.load_settings", side_effect=RuntimeError("x")):
            assert _find_db_storage() is None
