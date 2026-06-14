"""``silo.datasources.manual.backend`` mtime 缓存测试 (R3 新增)。"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from silo.datasources.manual.backend import ManualDataSource


def _write_ndjson(path: Path, msgs: list[dict]) -> None:
    """写一个 NDJSON 文件。"""
    with path.open("w", encoding="utf-8") as f:
        for m in msgs:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")


@pytest.mark.unit
def test_mtime_cache_skips_unchanged_files(tmp_path: Path) -> None:
    """R3: 文件未变时不重解析 (用 spy 验证 _read_file 调用次数)。"""
    f = tmp_path / "data.jsonl"
    _write_ndjson(
        f,
        [
            {"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "hello"},
        ],
    )

    ds = ManualDataSource({"import_file": str(f)})
    # 第一次读取: 解析
    msgs1 = ds._read_all_messages()
    assert len(msgs1) == 1

    # 记录 _read_file 调用次数
    call_count = [0]
    original = ds._read_file

    def counting_read_file(path: Path) -> list:
        call_count[0] += 1
        return original(path)

    ds._read_file = counting_read_file  # type: ignore[method-assign]

    # 第二次读取: 文件未变, 应命中缓存 (不调 _read_file)
    msgs2 = ds._read_all_messages()
    assert call_count[0] == 0  # 缓存命中
    assert len(msgs2) == 1


@pytest.mark.unit
def test_mtime_cache_invalidates_on_change(tmp_path: Path) -> None:
    """R3: 文件修改后重新解析。"""
    f = tmp_path / "data.jsonl"
    _write_ndjson(f, [{"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "old"}])

    ds = ManualDataSource({"import_file": str(f)})
    msgs1 = ds._read_all_messages()
    assert msgs1[0].text == "old"

    # 修改文件 (确保 mtime 变化)
    time.sleep(0.05)
    _write_ndjson(f, [{"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "new"}])

    msgs2 = ds._read_all_messages()
    assert msgs2[0].text == "new"


@pytest.mark.unit
def test_mtime_cache_multiple_files(tmp_path: Path) -> None:
    """R3: 多文件场景, 只重读变化的那个。"""
    f1 = tmp_path / "a.jsonl"
    f2 = tmp_path / "b.jsonl"
    _write_ndjson(f1, [{"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "a"}])
    _write_ndjson(f2, [{"timestamp": 200, "chat_id": "c2", "chat_display": "y", "text": "b"}])

    ds = ManualDataSource({"import_dir": str(tmp_path)})
    msgs1 = ds._read_all_messages()
    assert len(msgs1) == 2

    # 只改 f1
    time.sleep(0.05)
    _write_ndjson(f1, [{"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "a2"}])

    msgs2 = ds._read_all_messages()
    texts = {m.text for m in msgs2}
    assert "a2" in texts
    assert "b" in texts  # f2 从缓存读, 仍是 b


@pytest.mark.unit
def test_cache_cleared_on_read_error(tmp_path: Path) -> None:
    """R3: 文件读取失败时清缓存 (避免脏数据)。"""
    f = tmp_path / "data.jsonl"
    _write_ndjson(f, [{"timestamp": 100, "chat_id": "c1", "chat_display": "x", "text": "hi"}])

    ds = ManualDataSource({"import_file": str(f)})
    ds._read_all_messages()
    assert str(f) in ds._file_cache

    # 删除文件, 再次读取应清缓存且不崩
    f.unlink()
    msgs = ds._read_all_messages()
    assert msgs == []
    assert str(f) not in ds._file_cache
