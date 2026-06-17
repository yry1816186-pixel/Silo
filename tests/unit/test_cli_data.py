"""CLI data import/export regression tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from silo.cli_handlers import _data_import
from silo.core.repository import Repository
from silo.platform.paths import db_path


@pytest.mark.unit
def test_data_import_preserves_todo_evidence_fields(
    tmp_path: Path,
    tmp_data_dir: Path,
) -> None:
    """JSON 导入应保留 AI 证据链字段, 备份恢复不丢上下文。"""
    payload = {
        "todos": [
            {
                "fingerprint": "fp1",
                "title": "提交报告",
                "detail": "王老师说明天交",
                "source_chat": "项目群",
                "source_wxid": "chat1",
                "source_sender": "王老师",
                "source_sender_id": "u1",
                "extracted_from_msg_fp": "msg-fp",
                "source_msg_ts": 1_700_000_000,
                "priority": 1,
                "due_hint": "明天",
                "due_at": 1_700_100_000.0,
                "confidence": 0.82,
            }
        ],
        "pending_files": [],
    }
    src = tmp_path / "import.json"
    src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    assert _data_import(str(src)) == 0

    repo = Repository(db_path())
    try:
        todo = repo.list_todos(status=None)[0]
        assert todo.source_sender_id == "u1"
        assert todo.extracted_from_msg_fp == "msg-fp"
        assert todo.due_at == 1_700_100_000.0
        assert todo.confidence == pytest.approx(0.82)
    finally:
        repo.close()
