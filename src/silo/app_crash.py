"""崩溃恢复逻辑 (从 app.py 拆出)。

包含:
- 哨兵文件 PID 校验 (v4: 双开安全)
- 原子写 (v4: 防半截文件)
- 陈旧哨兵清理
- 崩溃恢复提示对话框
- 跨平台打开日志目录

设计: 全部纯函数 + best-effort (OSError 不致命, 启动不阻断)。
app.py 通过 re-import 暴露这些函数, 保持向后兼容。
"""
from __future__ import annotations

import contextlib
import logging
import os
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from silo.platform.paths import crash_flag_path

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)


def _pid_alive(pid: int) -> bool:
    """跨平台判断 pid 进程是否存活。

    用于崩溃恢复哨兵校验: 残留哨兵的 pid 若仍存活, 说明是双开场景
    (另一实例在跑), 不应判定为崩溃。
    """
    if pid <= 0:
        return False
    try:
        import psutil

        return bool(psutil.pid_exists(pid))
    except ImportError:
        pass
    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000  # noqa: N806
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:  # type: ignore[unreachable]  # 跨平台: win32 分支已 return, 此为 POSIX 分支
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _parse_sentinel_pid(flag: Path) -> int | None:
    """从哨兵文件解析 pid 字段。

    Returns:
        pid 整数; 损坏/缺失返回 None。
    """
    try:
        content = flag.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if line.startswith("pid="):
            raw = line[4:].strip()
            try:
                pid = int(raw)
                if pid > 0:
                    return pid
            except ValueError:
                return None
    return None


def _write_sentinel_atomic(flag: Path, content: str) -> None:
    """原子写哨兵文件: 写到临时文件 + os.replace, 避免半截文件。

    os.replace 在同文件系统上是原子的 (POSIX 保证; Windows 上也原子)。
    写到一半崩溃时, 临时文件残留但目标文件不被破坏 → 下次启动读到的是
    完整的旧内容 (或不存在), 不会误判。
    """
    import tempfile

    flag.parent.mkdir(parents=True, exist_ok=True)
    # 在同目录建临时文件 (必须同文件系统, os.replace 才原子)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(flag.parent), prefix=".running-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        Path(tmp_path).replace(flag)
    except OSError:
        # 清理临时文件
        with contextlib.suppress(OSError):
            Path(tmp_path).unlink()
        raise


def _detect_crash_and_mark_running() -> bool:
    """检测上次是否异常退出, 并写入"正在运行"哨兵文件。

    v4 PID 校验:
    - 残留哨兵存在时, 解析其 pid 字段。
    - pid 仍存活 → 双开场景 (另一实例在跑), 不算崩溃。
    - pid 已死 / 损坏 / 缺失 → 算崩溃。
    - 写入用原子 replace, 避免半截文件。

    Returns:
        ``True`` = 上次异常退出; ``False`` = 正常启动 (或双开)。
    """
    try:
        flag = crash_flag_path()
    except Exception:
        log.debug("获取 crash_flag_path 失败, 跳过崩溃检测", exc_info=True)
        return False

    crashed = False
    if flag.exists():
        residual_pid = _parse_sentinel_pid(flag)
        if residual_pid is not None and _pid_alive(residual_pid):
            # 双开: 另一实例仍在跑, 不算崩溃
            log.info(
                "检测到残留哨兵但 pid=%d 仍存活 (双开场景), 不判定为崩溃",
                residual_pid,
            )
            crashed = False
        else:
            crashed = True
            pid_msg = f" (pid={residual_pid})" if residual_pid else " (无 pid, 损坏)"
            log.warning("检测到上次运行残留的哨兵文件%s: %s (上次异常退出)",
                        pid_msg, flag)

    # 原子写入当前实例哨兵 (覆盖任何残留, 标记当前实例正在运行)
    try:
        _write_sentinel_atomic(
            flag,
            f"silo-running\npid={os.getpid()}\nstarted={time.time()}\n",
        )
    except OSError:
        log.debug("写入崩溃哨兵文件失败 (非致命)", exc_info=True)
    return crashed


def _clear_crash_flag() -> None:
    """正常退出时清除崩溃哨兵文件 (aboutToQuit 信号触发)。

    v4 双开安全: 只删 pid == 当前 pid 的哨兵。若哨兵已被另一实例覆盖
    (pid 不同), 不删它 (否则另一实例崩溃时检测不到)。
    """
    try:
        flag = crash_flag_path()
        if not flag.exists():
            return
        # 校验哨兵是否仍是自己的 (双开时另一实例可能已覆盖)
        sentinel_pid = _parse_sentinel_pid(flag)
        if sentinel_pid is not None and sentinel_pid != os.getpid():
            log.info(
                "哨兵 pid=%d 非当前进程 (%d), 不删除 (双开安全)",
                sentinel_pid, os.getpid(),
            )
            return
        flag.unlink()
    except OSError:
        log.debug("清除崩溃哨兵文件失败 (非致命)", exc_info=True)


def _show_crash_recovery_prompt(window: QWidget | None) -> None:
    """启动后弹对话框提示"上次异常退出"。

    用 QMessageBox (轻量, 不依赖 ToastHost 已就绪), 给两个按钮:
    - "查看日志": 打开 logs 目录 (Windows 用 os.startfile, 其他平台用 subprocess)
    - "忽略": 关闭对话框

    失败不致命 (无 PySide6 / 测试环境均静默)。
    """
    try:
        from PySide6.QtWidgets import QMessageBox

        from silo.platform.paths import logs_dir
        from silo.ui.i18n import tr

        # 测试 / headless 环境不弹模态框, 否则 dlg.exec() 永久阻塞
        if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("SILO_HEADLESS"):
            log.info("测试 / headless 环境, 跳过崩溃恢复对话框")
            return

        msg = QMessageBox(window)
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(tr("上次异常退出"))
        msg.setText(tr("Silo 上次运行时异常退出。你的数据是安全的。"))
        msg.setInformativeText(tr("如需排查原因, 可查看日志文件。"))
        view_btn = msg.addButton(tr("查看日志"), QMessageBox.ButtonRole.AcceptRole)
        ignore_btn = msg.addButton(tr("忽略"), QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(ignore_btn)
        msg.exec()

        if msg.clickedButton() is view_btn:
            _open_logs_dir(logs_dir())
    except Exception:
        log.debug("崩溃恢复对话框显示失败 (非致命)", exc_info=True)


def _open_logs_dir(logs_dir: Path) -> None:
    """跨平台打开日志目录 (Windows 用 explorer, macOS 用 open, Linux 用 xdg-open)。"""
    try:
        if sys.platform == "win32":
            # 优先 os.startfile (Windows 独有, 打开资源管理器)
            os.startfile(str(logs_dir))
        elif sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", str(logs_dir)])
        else:
            import subprocess

            subprocess.Popen(["xdg-open", str(logs_dir)])
    except Exception:
        log.debug("打开日志目录失败 (非致命)", exc_info=True)


__all__ = [
    "_clear_crash_flag",
    "_detect_crash_and_mark_running",
    "_open_logs_dir",
    "_parse_sentinel_pid",
    "_pid_alive",
    "_show_crash_recovery_prompt",
    "_write_sentinel_atomic",
]
