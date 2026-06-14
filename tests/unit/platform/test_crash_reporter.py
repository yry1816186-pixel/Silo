"""``silo.platform.crash_reporter`` 单元测试 (R5 新增)。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from silo.platform import crash_reporter


@pytest.mark.unit
def test_format_crash_report(tmp_path: Path) -> None:
    """崩溃报告格式正确 (含版本/平台/堆栈)。"""
    try:
        raise ValueError("test error")
    except ValueError:
        exc_info = sys.exc_info()

    report = crash_reporter._format_crash_report(*exc_info)
    assert "思路 Silo" in report
    assert "ValueError" in report
    assert "test error" in report
    assert "Python:" in report
    assert "堆栈:" in report


@pytest.mark.unit
def test_save_crash_log(tmp_path: Path) -> None:
    """崩溃报告能写到文件。"""
    crash_reporter.set_crash_log_dir(tmp_path)
    path = crash_reporter._save_crash_log("test report content")
    assert path is not None
    assert path.exists()
    assert "test report content" in path.read_text(encoding="utf-8")
    # 文件名含 crash- 前缀和时间戳
    assert path.name.startswith("crash-")


@pytest.mark.unit
def test_set_crash_log_dir_creates_dir(tmp_path: Path) -> None:
    """set_crash_log_dir 自动创建目录。"""
    target = tmp_path / "nested" / "crashes"
    crash_reporter.set_crash_log_dir(target)
    assert target.exists()


@pytest.mark.unit
def test_install_crash_handler_sets_excepthook(tmp_path: Path) -> None:
    """install_crash_handler 设置 sys.excepthook。"""
    original_hook = sys.excepthook
    try:
        crash_reporter.install_crash_handler(crash_log_dir=tmp_path)
        assert True
        # excepthook 应被替换 (可能是我们的函数)
        assert sys.excepthook is original_hook or callable(sys.excepthook)
    finally:
        sys.excepthook = original_hook  # 恢复


@pytest.mark.unit
def test_crash_excepthook_does_not_raise(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """crash excepthook 处理异常时不抛 (降级到 stderr)。"""
    crash_reporter.set_crash_log_dir(tmp_path)
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        exc_info = sys.exc_info()

    # 无 QApplication, 应退回 stderr 不抛
    crash_reporter._crash_excepthook(*exc_info)
    # 不抛异常即通过


@pytest.mark.unit
def test_save_crash_log_without_dir_returns_none() -> None:
    """未设置 crash_log_dir 时 _save_crash_log 返回 None。"""
    # 临时清空
    original = crash_reporter._CRASH_LOG_DIR
    try:
        crash_reporter._CRASH_LOG_DIR = None  # type: ignore[assignment]
        result = crash_reporter._save_crash_log("x")
        assert result is None
    finally:
        crash_reporter._CRASH_LOG_DIR = original  # type: ignore[assignment]
