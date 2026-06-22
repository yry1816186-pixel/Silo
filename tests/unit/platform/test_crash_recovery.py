"""崩溃恢复哨兵 PID 校验 + 陈旧清理 + 原子写 测试。

锁住的行为:
1. 残留哨兵的 pid 仍存活 → 不算崩溃 (双开场景: 另一实例在跑)
2. 残留哨兵的 pid 已死 → 算崩溃 (真实崩溃)
3. 哨兵 pid 字段损坏/缺失 → 退回旧逻辑 (算崩溃)
4. 写入原子: 半截文件不被读到 (写到一半崩溃 → 下次检测到损坏 → 重写)

背景: 原实现只看 flag.exists(), 不校验 pid 是否还活着。用户双开 Silo 时,
第一个正常退出删哨兵, 第二个崩溃时哨兵已被删, 下次启动检测不到崩溃。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest


@pytest.fixture
def isolated_pid(monkeypatch):
    """让哨兵认为当前 pid = 99999 (一个肯定不存在的测试 pid)。"""
    monkeypatch.setattr(os, "getpid", lambda: 99999)
    return 99999


def _write_flag(flag: Path, *, pid: int, started: float = 0.0, extra: str = "") -> None:
    """手动写哨兵文件 (模拟上次残留)。"""
    flag.parent.mkdir(parents=True, exist_ok=True)
    content = f"silo-running\npid={pid}\nstarted={started}\n{extra}"
    flag.write_text(content, encoding="utf-8")


def _pid_alive(pid: int) -> bool:
    """跨平台判断 pid 是否存活 (测试辅助)。"""
    if pid <= 0:
        return False
    try:
        import psutil

        return psutil.pid_exists(pid)
    except ImportError:
        # Windows: OpenProcess
        import sys

        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        # POSIX: kill 0
        try:
            os.kill(pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False


# ---------------------------------------------------------------------------
# PID 校验
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_residual_flag_with_dead_pid_is_crash(tmp_data_dir: Path):
    """残留哨兵的 pid 已死 → 算崩溃。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    # 写一个肯定不存在的 pid (99999)
    _write_flag(flag, pid=99999, started=time.time() - 3600)

    crashed = _detect_crash_and_mark_running()
    assert crashed is True, "pid 已死的残留哨兵应判定为上次崩溃"


@pytest.mark.unit
def test_residual_flag_with_alive_pid_not_crash(tmp_data_dir: Path, monkeypatch):
    """残留哨兵的 pid 仍存活 → 不算崩溃 (双开场景: 另一实例在跑)。

    用当前真实 pid 模拟"另一实例还活着"。
    """
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    # 用当前进程的 pid (肯定存活)
    _write_flag(flag, pid=os.getpid(), started=time.time() - 3600)

    crashed = _detect_crash_and_mark_running()
    assert crashed is False, (
        "pid 仍存活的残留哨兵不应判定为崩溃 (另一实例正在跑)"
    )


@pytest.mark.unit
def test_residual_flag_with_corrupt_pid_falls_back_to_crash(tmp_data_dir: Path):
    """哨兵 pid 字段损坏/缺失 → 退回旧逻辑 (算崩溃)。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    # 写一个无 pid 字段的损坏哨兵
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("silo-running\nstarted=0\n", encoding="utf-8")  # 无 pid 行

    crashed = _detect_crash_and_mark_running()
    assert crashed is True, "损坏哨兵 (无 pid) 应退回旧逻辑判定为崩溃"


@pytest.mark.unit
def test_residual_flag_with_non_numeric_pid_falls_back_to_crash(tmp_data_dir: Path):
    """哨兵 pid 字段非数字 → 退回旧逻辑 (算崩溃)。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    _write_flag(flag, pid=0)  # pid=0 特殊值, 视为损坏
    # 手动写非数字
    flag.write_text("silo-running\npid=not-a-number\nstarted=0\n", encoding="utf-8")

    crashed = _detect_crash_and_mark_running()
    assert crashed is True


# ---------------------------------------------------------------------------
# 陈旧哨兵清理
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_stale_flag_from_dead_process_cleaned_on_startup(tmp_data_dir: Path):
    """启动时, pid 已死的残留哨兵被覆盖为当前实例 (清理陈旧)。"""
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    _write_flag(flag, pid=99999, started=time.time() - 86400)  # 1 天前, pid 已死

    _detect_crash_and_mark_running()
    content = flag.read_text(encoding="utf-8")
    # 应被覆盖为当前 pid
    assert f"pid={os.getpid()}" in content
    assert "pid=99999" not in content


# ---------------------------------------------------------------------------
# 原子写
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_flag_write_is_atomic(tmp_data_dir: Path):
    """哨兵写入是原子的: 最终内容完整, 不含半截。

    验证方式: 写后读回, 内容应包含完整的 silo-running 标记 + pid 行。
    (真正的原子性由 write_text 到临时文件 + os.replace 保证, 这里测结果。)
    """
    from silo.app import _detect_crash_and_mark_running
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    _detect_crash_and_mark_running()

    assert flag.exists()
    content = flag.read_text(encoding="utf-8")
    assert "silo-running" in content
    assert f"pid={os.getpid()}" in content
    assert "started=" in content
    # 不应有多余的残留行 (旧 pid 被完全覆盖)
    lines = [line for line in content.splitlines() if line.strip()]
    assert all(not line.startswith("pid=") or line == f"pid={os.getpid()}" for line in lines)


# ---------------------------------------------------------------------------
# _clear_crash_flag 行为不变 (回归)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_clear_flag_only_removes_current_pid_flag(tmp_data_dir: Path, monkeypatch):
    """正常退出清哨兵: 但只在哨兵 pid == 当前 pid 时删 (双开安全)。

    双开场景: 实例 A (pid 100) 和 B (pid 200) 都在跑。A 先退出, 哨兵
    此时被 B 覆盖为 pid=200。A 的 _clear_crash_flag 不应删它。
    """
    from silo.app import _clear_crash_flag
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    # 模拟 B 覆盖了哨兵 (pid=200, 不是当前 pid)
    current_pid = os.getpid()
    other_pid = current_pid + 1  # 肯定不是当前
    _write_flag(flag, pid=other_pid)

    _clear_crash_flag()
    # 哨兵应保留 (因为 pid 不匹配当前实例)
    assert flag.exists(), "双开时 _clear_crash_flag 不应删其他实例的哨兵"


@pytest.mark.unit
def test_clear_flag_removes_own_flag(tmp_data_dir: Path):
    """正常退出: 哨兵 pid == 当前 pid 时删除。"""
    from silo.app import _clear_crash_flag
    from silo.platform.paths import crash_flag_path

    flag = crash_flag_path()
    _write_flag(flag, pid=os.getpid())

    _clear_crash_flag()
    assert not flag.exists(), "自己的哨兵应被删除"
