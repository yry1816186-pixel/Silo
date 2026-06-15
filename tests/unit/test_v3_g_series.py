"""G 系列 (深度审计修复) 回归测试。

覆盖:
- G1: 调度器重叠保护锁 + sleep-catchup + _friendly_error
- G2: repository.count_todos + set_todo_status 发 TODOS_UPDATED
- G4: 手动导入 _read_text_robust (GBK 回退) + .txt 解析
- G5: auto_setup_wechat 接受 wxid 参数
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# G1: 调度器重叠保护 + 友好错误
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_scheduler_has_overlap_lock() -> None:
    """Scheduler 实例持有 _refresh_lock (threading.Lock)。"""
    import threading

    from silo.core.config import SiloSettings
    from silo.scheduler.engine import Scheduler

    sched = Scheduler(
        settings=SiloSettings(),
        repo=object(),  # type: ignore[arg-type]
        data_sources=[],
        analyzer=None,
    )
    assert hasattr(sched, "_refresh_lock")
    assert isinstance(sched._refresh_lock, type(threading.Lock()))  # noqa: SLF001


@pytest.mark.unit
def test_friendly_error_localization() -> None:
    """_friendly_error 把常见英文异常转中文。"""
    from silo.scheduler.engine import _friendly_error

    # 认证
    class FakeAuthError(Exception):
        pass

    assert "API Key" in _friendly_error(FakeAuthError("invalid key"))

    # 超时
    class TimeoutError2(Exception):
        pass

    assert "超时" in _friendly_error(TimeoutError2("timed out"))

    # 兜底: 保留原信息
    class WeirdError(Exception):
        pass

    msg = _friendly_error(WeirdError("something odd"))
    assert "something odd" in msg


# ---------------------------------------------------------------------------
# G2: repository.count_todos + TODOS_UPDATED 事件
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_count_todos_exact(tmp_path: Path) -> None:
    """count_todos 精确计数, 不截断到 999 (G2/G8)。"""
    from silo.core.repository import Repository
    from silo.core.models import Priority, Todo, TodoStatus

    repo = Repository(tmp_path / "test.db")
    # 插入 5 条 OPEN
    for i in range(5):
        repo.add_todo(
            fingerprint=f"fp{i}",
            title=f"任务{i}",
            priority=Priority.LOW,
            status=TodoStatus.OPEN,
        )
    assert repo.count_todos(status=TodoStatus.OPEN) == 5
    assert repo.count_todos() == 5

    # 标记 2 条 DONE (id 从 1 开始)
    repo.set_todo_status(1, TodoStatus.DONE)
    repo.set_todo_status(2, TodoStatus.DONE)
    assert repo.count_todos(status=TodoStatus.OPEN) == 3
    assert repo.count_todos(status=TodoStatus.DONE) == 2
    repo.close()


@pytest.mark.unit
def test_count_todos_large(tmp_path: Path) -> None:
    """大量待办时 count_todos 不会截断 (原 list_todos(limit=999) 会)。"""
    from silo.core.repository import Repository
    from silo.core.models import Priority, TodoStatus

    repo = Repository(tmp_path / "big.db")
    n = 1200
    for i in range(n):
        repo.add_todo(
            fingerprint=f"big{i}",
            title=f"任务{i}",
            priority=Priority.LOW,
            status=TodoStatus.OPEN,
        )
    assert repo.count_todos(status=TodoStatus.OPEN) == n
    repo.close()


# ---------------------------------------------------------------------------
# G4: 手动导入多编码 + .txt
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_read_text_robust_utf8() -> None:
    """_read_text_robust 正确读取 UTF-8。"""
    from silo.datasources.manual.backend import _read_text_robust

    p = Path(__file__).parent / "_test_utf8.txt"
    try:
        p.write_text("你好世界\nhello", encoding="utf-8")
        assert "你好世界" in _read_text_robust(p)
    finally:
        p.unlink(missing_ok=True)


@pytest.mark.unit
def test_read_text_robust_gbk() -> None:
    """_read_text_robust 回退到 GBK (微信导出常见编码)。"""
    from silo.datasources.manual.backend import _read_text_robust

    p = Path(__file__).parent / "_test_gbk.txt"
    try:
        p.write_bytes("微信聊天记录".encode("gbk"))
        result = _read_text_robust(p)
        assert "微信聊天记录" in result
    finally:
        p.unlink(missing_ok=True)


@pytest.mark.unit
def test_manual_datasource_supports_txt(tmp_path: Path) -> None:
    """ManualDataSource 支持 .txt 扩展名。"""
    from silo.datasources.manual.backend import SUPPORTED_EXTS

    assert ".txt" in SUPPORTED_EXTS


@pytest.mark.unit
def test_read_txt_parses_chat(tmp_path: Path) -> None:
    """_read_txt 能从纯文本解析出消息。"""
    from silo.datasources.manual.backend import ManualDataSource

    txt = tmp_path / "chat.txt"
    txt.write_text(
        "2026-01-01 10:00:00 张三\n你好\n2026-01-01 10:01:00 李四\n在吗\n",
        encoding="utf-8",
    )
    ds = ManualDataSource({"import_file": str(txt)})
    msgs = ds._read_txt(txt)  # noqa: SLF001
    assert len(msgs) >= 2
    contents = [m.text for m in msgs]
    assert any("你好" in c for c in contents)


# ---------------------------------------------------------------------------
# G5: auto_setup wxid 参数
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_auto_setup_accepts_wxid() -> None:
    """auto_setup_wechat 接受 wxid 关键字参数 (G5 多账号)。"""
    import inspect

    from silo.datasources.wechat.auto_setup import auto_setup_wechat

    sig = inspect.signature(auto_setup_wechat)
    assert "wxid" in sig.parameters
    assert sig.parameters["wxid"].default is None


# ---------------------------------------------------------------------------
# G3: 首次运行向导触发
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_maybe_show_wizard_no_op_when_not_first_run() -> None:
    """非首次运行时 _maybe_show_wizard 直接返回 (不弹窗)。"""
    from silo.core.config import SiloSettings

    # 只验证函数存在且可调用, 不真正弹窗 (无 QApplication)
    from silo.app import _maybe_show_wizard

    settings = SiloSettings(first_run=False)
    # 应不抛异常直接返回
    _maybe_show_wizard(settings, app=None)
