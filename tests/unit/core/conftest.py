"""core 测试共享 fixtures。"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from silo.core.repository import Repository


@pytest.fixture()
def repo(tmp_path: Path) -> Iterator[Repository]:
    """提供一个干净的 :class:`Repository` (临时 db)。"""
    db = tmp_path / "test.db"
    r = Repository(db)
    yield r
    r.close()
    # 清理 wal/shm
    for suffix in ("-wal", "-shm", "-journal"):
        with contextlib_suppress(FileNotFoundError):
            (db.with_suffix(db.suffix + suffix)).unlink()


def contextlib_suppress(*errs: type[BaseException]):
    """简易 suppress (避免在 fixture 顶部 import contextlib)。"""
    from contextlib import suppress

    return suppress(*errs)
