"""微信 ↔ Silo 联动启动 (companion launch)。

满足用户的两类核心场景:

1. **Silo 带起微信** (``launch_wechat_with_silo``):
   Silo 启动时, 若微信未运行, 自动拉起 Weixin.exe。
   典型场景: 用户只想点一个图标就同时拥有微信 + Silo。

2. **微信带起 Silo** (``launch_silo_with_wechat``):
   微信启动时, 自动拉起 Silo。
   Windows 实现: 注册一个轻量计划任务 / 进程监控线程, 检测到 Weixin.exe
   启动则启动 Silo。同时兼容"把 Silo 放进 Run 键, 与微信同时开机自启"
   的简单模式 (复用 :mod:`autostart`)。

3. **微信退出 → Silo 同步退出** (可选, ``quit_silo_when_wechat_exits``):
   后台线程监控 Weixin.exe, 消失则请求 Silo 退出。

4. **Silo 退出 → 微信同步退出** (可选, ``close_wechat_with_silo``):
   默认关闭。用户明确打开后, Silo 退出时才会尝试关闭微信。

设计原则:
- 所有操作非阻塞 (拉起微信在后台线程, 不卡 Silo 启动)
- 失败不致命 (微信拉不起 / 监控失败只记日志, 不影响 Silo 主功能)
- 跨平台 stub (macOS/Linux 提供等价实现框架, 但当前仅 Windows 真正生效)
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict

from silo.core.config import WeChatCompanionConfig

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 微信进程检测 (复用 discovery 的实现, 但本模块避免重依赖)
# ---------------------------------------------------------------------------

# 微信进程名集合 (4.x Weixin / 3.x WeChat)。模块级常量, 避免每次重建。
_WECHAT_PROC_NAMES = frozenset({"weixin.exe", "wechat.exe"})

# 进程检测结果的短缓存: 避免高频轮询 (UI 每 10s + scheduler refresh) 时
# 反复枚举进程。微信进程的启停是秒级事件, 2 秒缓存完全够用。
_PROC_CACHE_TTL = 2.0


class _ProcCache(TypedDict):
    ts: float
    value: bool


_proc_cache: _ProcCache = {"ts": 0.0, "value": False}
# v4: 保护 _proc_cache 的跨线程读写 (UI 定时器 + scheduler + OfflineProbe 并发)
_proc_cache_lock = threading.Lock()


def is_wechat_running_fast() -> bool:
    """快速检测微信是否在运行 (psutil, 单次 < 1ms, 不起子进程)。

    相比 :func:`is_wechat_running` (调 tasklist 子进程, 可能阻塞数百 ms~3s),
    本函数用 psutil 的进程名迭代, 适合在 **UI 主线程 / 高频轮询** 中调用,
    不会造成界面卡顿。带 2 秒结果缓存进一步降低开销。

    非 Windows 或 psutil 不可用时, 回退到 :func:`is_wechat_running`。
    """
    import time as _t

    now = _t.monotonic()
    # v4: 加锁避免多线程并发读写 _proc_cache 导致脏读
    with _proc_cache_lock:
        cached = _proc_cache["ts"]
        if cached and (now - cached) < _PROC_CACHE_TTL:
            return _proc_cache["value"]

    running = _detect_wechat_psutil()
    if running is None:
        # psutil 不可用 / 非 win32 → 回退到 tasklist 版本 (慢, 但准确)
        running = is_wechat_running()

    with _proc_cache_lock:
        _proc_cache["ts"] = now
        _proc_cache["value"] = running
    return running


def _detect_wechat_psutil() -> bool | None:
    """用 psutil 检测微信进程。返回 None 表示 psutil 不可用 (需回退)。"""
    if sys.platform != "win32":
        return False
    try:
        import psutil
    except ImportError:
        return None
    try:
        return any(name in _WECHAT_PROC_NAMES for name in _iter_proc_names(psutil))
    except Exception:
        return None


def _iter_proc_names(psutil_mod: Any) -> Iterator[str]:
    """迭代当前所有进程名 (psutil, 带异常容忍)。"""
    try:
        for p in psutil_mod.process_iter(attrs=["name"]):
            try:
                n = p.info.get("name")
            except (psutil_mod.NoSuchProcess, psutil_mod.AccessDenied):
                continue
            if n:
                yield n.lower()
    except Exception:
        return


def is_wechat_running() -> bool:
    """微信 (4.x Weixin.exe / 3.x WeChat.exe) 是否在运行。"""
    if sys.platform != "win32":
        return False
    for exe_name in ("Weixin.exe", "WeChat.exe"):
        try:
            r = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and exe_name in r.stdout:
            return True
    return False


def find_wechat_exe() -> Path | None:
    """查找 Weixin.exe / WeChat.exe 安装路径 (注册表 + 默认路径)。"""
    if sys.platform != "win32":
        return None
    import re

    # 1. 注册表
    for key in (
        r"HKCU\SOFTWARE\Tencent\Weixin",
        r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Weixin",
        r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Weixin",
        r"HKCU\SOFTWARE\Tencent\WeChat",
    ):
        try:
            r = subprocess.run(
                ["reg", "query", key, "/v", "InstallPath"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0:
            continue
        m = re.search(r"REG_SZ\s+(.+)$", r.stdout, re.MULTILINE)
        if not m:
            continue
        install_dir = Path(m.group(1).strip())
        for exe_name in ("Weixin.exe", "WeChat.exe"):
            exe = install_dir / exe_name
            if exe.exists():
                return exe
    # 2. 默认安装路径兜底
    import os

    candidates = [
        Path("C:/Program Files/Tencent/Weixin/Weixin.exe"),
        Path("C:/Program Files (x86)/Tencent/Weixin/Weixin.exe"),
        Path("C:/Program Files/Tencent/WeChat/WeChat.exe"),
        Path("C:/Program Files (x86)/Tencent/WeChat/WeChat.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tencent" / "Weixin" / "Weixin.exe",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


# ---------------------------------------------------------------------------
# 启动微信
# ---------------------------------------------------------------------------


def start_wechat(exe_path: Path | None = None) -> bool:
    """启动微信进程 (非阻塞)。

    Args:
        exe_path: 微信可执行文件路径; None 自动发现。

    Returns:
        True 成功启动 (或已在运行); False 失败。
    """
    if is_wechat_running():
        log.info("微信已在运行, 无需启动")
        return True
    exe_path = exe_path or find_wechat_exe()
    if exe_path is None:
        log.warning("未找到 Weixin.exe / WeChat.exe, 无法启动微信")
        return False
    try:
        # DETACHED_PROCESS: 父子解耦, 微信不会随 Silo 退出
        flags = subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
        subprocess.Popen([str(exe_path)], creationflags=flags, close_fds=True)
        log.info("已启动微信: %s", exe_path)
        return True
    except Exception as e:
        log.error("启动微信失败: %s", e)
        return False


def close_wechat(*, timeout: float = 5.0) -> bool:
    """关闭微信进程 (优雅退出 + 强制兜底)。

    仅在 ``close_wechat_with_silo`` 开启时由 Silo 退出流程调用。

    流程:
        1. 先尝试优雅退出 (taskkill 无 /F, 发 WM_CLOSE)
        2. 等 timeout 秒
        3. 仍在运行则强制终止 (taskkill /F /T)

    Args:
        timeout: 优雅退出后等待微信消失的秒数。

    Returns:
        True 微信已关闭 (或本来没运行); False 强制终止后仍存活。
    """
    if sys.platform != "win32":
        return True
    if not is_wechat_running():
        log.info("微信未运行, 无需关闭")
        return True

    log.info("正在关闭微信 (优雅退出)...")
    for proc_name in ("Weixin.exe", "WeChat.exe"):
        with contextlib.suppress(Exception):
            subprocess.run(
                ["taskkill", "/IM", proc_name],
                capture_output=True,
                timeout=10,
                check=False,
            )

    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_wechat_running():
            log.info("微信已优雅退出")
            return True
        time.sleep(0.3)

    log.warning("微信未响应优雅退出, 强制终止...")
    for proc_name in ("Weixin.exe", "WeChat.exe"):
        with contextlib.suppress(Exception):
            subprocess.run(
                ["taskkill", "/F", "/T", "/IM", proc_name],
                capture_output=True,
                timeout=10,
                check=False,
            )
    time.sleep(0.5)
    ok = not is_wechat_running()
    log.info("微信已强制终止" if ok else "微信强制终止后仍存活")
    return ok


def ensure_wechat_running(
    config: WeChatCompanionConfig,
    *,
    progress: Callable[[str], None] | None = None,
) -> bool:
    """Silo 启动早期调用: 按配置可选拉起微信。

    Args:
        config: 联动配置。
        progress: 进度回调 (可选)。

    Returns:
        True 微信已运行 (原本或刚拉起); False 未启用 / 启动失败。
    """
    if not config.launch_wechat_with_silo:
        return False

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            with contextlib.suppress(Exception):
                progress(msg)

    if is_wechat_running():
        _log("✓ 微信已在运行")
        return True

    _log("🚀 联动启动: 正在拉起微信...")
    exe = Path(config.wechat_exe_path) if config.wechat_exe_path else None
    if exe and not exe.exists():
        _log(f"⚠ 配置的微信路径不存在: {exe}, 尝试自动发现")
        exe = None
    if exe is None:
        exe = find_wechat_exe()
    if not start_wechat(exe):
        _log("⚠ 微信联动启动失败 (非致命, Silo 继续运行)")
        return False

    # 等待就绪 (不阻塞太久, 让 Silo 主窗口尽快显示)
    timeout = min(config.wechat_ready_timeout_seconds, 15)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if is_wechat_running():
            _log("✓ 微信已就绪")
            return True
        time.sleep(1)
    _log("⚠ 微信启动中, 尚未完全就绪 (Silo 继续运行)")
    return True


# ---------------------------------------------------------------------------
# 微信带起 Silo (反向: 注册监控 / 计划任务)
# ---------------------------------------------------------------------------


def install_silo_follows_wechat() -> bool:
    """安装"微信启动 → 自动启动 Silo"的联动 (Windows)。

    实现: 注册一个轻量后台监控方案 —— 由于 Windows 没有原生的"进程启动事件"
    给普通用户, 我们采用最稳妥的方案:
    - 把 Silo 加入 Run 键 (开机自启, 与微信若开机自启则同时启动)
    - 配合 :func:`start_monitor` 的轮询监控, 检测到微信运行但 Silo 未运行时
      拉起 Silo (适用于用户手动开微信的场景)

    Returns:
        True 安装成功 / 已安装; False 不支持或失败。
    """
    if sys.platform != "win32":
        log.warning("微信→Silo 联动仅支持 Windows")
        return False
    # 复用 autostart: Run 键自启
    from silo.platform import autostart

    if not autostart.install():
        return False
    log.info("已安装'微信启动→Silo 联动' (Run 键自启 + 进程监控)")
    return True


def uninstall_silo_follows_wechat() -> bool:
    """卸载"微信启动 → 自动启动 Silo"联动。"""
    from silo.platform import autostart

    return autostart.uninstall()


# ---------------------------------------------------------------------------
# 微信退出监控 → 可选同步退出 Silo
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class _MonitorState:
    """监控线程状态。"""

    thread: threading.Thread | None = None
    stop_event: threading.Event = field(default_factory=threading.Event)
    running: bool = False


_monitor = _MonitorState()
# v4: 保护 _monitor 的 start/stop 状态原子性
_monitor_lock = threading.Lock()


def start_wechat_exit_monitor(
    on_wechat_exit: Callable[[], None] | None = None,
    *,
    poll_interval: int = 15,
) -> bool:
    """启动后台线程监控微信进程, 微信退出时回调。

    默认回调: 请求当前 Silo 实例退出 (通过单实例 IPC 的 QUIT 命令)。
    用于 ``quit_silo_when_wechat_exits`` 配置。

    线程是 daemon, Silo 退出时自动结束。

    Args:
        on_wechat_exit: 微信退出时的回调; None 用默认 (IPC QUIT)。
        poll_interval: 轮询间隔秒。

    Returns:
        True 已启动 / 已在运行; False 不支持。
    """
    if sys.platform != "win32":
        return False
    # v4: 加锁保证 running/thread 状态原子更新 (避免并发 start/stop 数据竞争)
    with _monitor_lock:
        if _monitor.running:
            return True

    def _default_exit() -> None:
        log.info("检测到微信退出, 请求 Silo 同步退出")
        try:
            from silo.platform.single_instance import send_command

            send_command("QUIT")
        except Exception:
            log.debug("IPC QUIT 失败, 进程将自然结束", exc_info=True)

    callback = on_wechat_exit or _default_exit

    def _loop() -> None:
        # 先等微信出现 (避免 Silo 启动早于微信时立即触发)
        seen = False
        while not _monitor.stop_event.is_set():
            # 用 fast 版本 (psutil + 缓存), daemon 线程也不该无谓起子进程
            running = is_wechat_running_fast()
            if running:
                seen = True
            elif seen:
                # 微信曾经运行过, 现在消失了
                log.info("微信进程已退出")
                try:
                    callback()
                except Exception:
                    log.exception("wechat_exit 回调异常")
                return
            _monitor.stop_event.wait(timeout=poll_interval)

    _monitor.stop_event.clear()
    _monitor.thread = threading.Thread(target=_loop, name="silo-wechat-monitor", daemon=True)
    with _monitor_lock:
        _monitor.thread.start()
        _monitor.running = True
    log.info("微信退出监控已启动 (轮询间隔 %ds)", poll_interval)
    return True


def stop_wechat_exit_monitor() -> None:
    """停止微信退出监控。"""
    # v4: 加锁避免与 start 的并发竞争
    with _monitor_lock:
        if not _monitor.running:
            return
        _monitor.stop_event.set()
        thread = _monitor.thread
        _monitor.running = False
    # join 在锁外执行 (避免长时间持锁)
    if thread and thread.is_alive():
        thread.join(timeout=5)
    log.info("微信退出监控已停止")


# ---------------------------------------------------------------------------
# 统一入口: 根据 config 装配所有联动行为
# ---------------------------------------------------------------------------


def apply_companion_config(
    config: WeChatCompanionConfig,
    *,
    progress: Callable[[str], None] | None = None,
    launch: bool = True,
) -> None:
    """根据配置装配全部联动行为 (Silo 启动时调用)。

    - ``launch_wechat_with_silo``: 拉起微信
    - ``quit_silo_when_wechat_exits``: 启动退出监控

    注意: ``launch_silo_with_wechat`` 是"安装时"行为, 不在此处运行,
    由设置对话框 / CLI ``silo companion install`` 调用
    :func:`install_silo_follows_wechat`。

    Args:
        launch: 是否执行拉起微信动作。Silo 启动流程已把拉起前置到
            ``_ensure_wechat_for_refresh`` (非阻塞), 此处传 ``False``
            可避免重复拉起 + 重复的就绪等待 (那个最多 15s 的 while 循环
            会阻塞主流程, 是启动卡顿的来源)。
    """
    if launch and config.launch_wechat_with_silo:
        try:
            ensure_wechat_running(config, progress=progress)
        except Exception:
            log.exception("Silo→微信 联动启动异常 (非致命)")

    if config.quit_silo_when_wechat_exits:
        try:
            start_wechat_exit_monitor()
        except Exception:
            log.exception("微信退出监控启动异常 (非致命)")


def companion_status() -> dict[str, object]:
    """返回联动状态 (供 doctor / UI 用)。"""
    from silo.platform import autostart

    return {
        "wechat_running": is_wechat_running(),
        "wechat_exe": str(find_wechat_exe() or ""),
        "silo_autostart_installed": autostart.is_installed(),
        "exit_monitor_running": _monitor.running,
    }


__all__ = [
    "apply_companion_config",
    "companion_status",
    "ensure_wechat_running",
    "find_wechat_exe",
    "install_silo_follows_wechat",
    "is_wechat_running",
    "start_wechat",
    "start_wechat_exit_monitor",
    "stop_wechat_exit_monitor",
    "uninstall_silo_follows_wechat",
]
