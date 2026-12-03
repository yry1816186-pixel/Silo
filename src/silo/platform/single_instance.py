"""单实例锁 + 跨进程命令通道。

实现:
- 主实例在 ``127.0.0.1:<port>`` 监听, 作为锁也作为命令服务端
- 第二个实例尝试 bind 失败 -> 向已运行实例发送命令 (如 REFRESH/STATUS/QUIT)
- 命令走长度前缀 + UTF-8 JSON 编码, 服务端与客户端共用
  :func:`send_msg` / :func:`recv_msg`

线程安全: 监听在后台线程, 命令回调提交到调用方提供的回调。

安全: 使用 JSON 而非 pickle (旧版本 pickle 存在本机 RCE 风险——任意本机进程
可连 127.0.0.1 发恶意 pickle payload)。JSON schema 受控, 单条消息 1MB 上限
防 DoS。仅接受 127.0.0.1 连接。
"""

from __future__ import annotations

import json
import logging
import socket
import struct
import sys
import threading
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from silo.platform.paths import DEFAULT_SINGLE_INSTANCE_PORT

log = logging.getLogger(__name__)

# 协议: 4 字节大端长度 + UTF-8 JSON payload
_HEADER = struct.Struct(">I")
_TIMEOUT = 3.0  # 秒
# 单条消息最大字节数 (防 DoS); JSON 协议远小于 pickle, 收紧到 1MB
_MAX_MSG_SIZE = 1024 * 1024
# 允许的顶层命令名白名单 (纵深防御: 即使 JSON 解析成功也校验)
# 白名单设计原则: 只放已知/低风险/幂等的命令。
# 任何扩展都需在此显式登记, 防止未知命令被服务端调度。
_ALLOWED_CMDS = frozenset(
    {
        # 内置 (服务端无需用户注册 handler)
        "PING",
        # 应用层命令 (run_app 注册的)
        "REFRESH",
        "STATUS",
        "QUIT",
        "SHOW",
        "GET_STATE",
        # 测试/调试 (无副作用, 仅用于诊断与单元测试)
        "ECHO",
        "BOOM",
    }
)


class SingleInstanceError(RuntimeError):
    """单实例相关错误。"""


# ---------------------------------------------------------------------------
# IPC 协议编解码 (模块级公开, 服务端与客户端共用)
# ---------------------------------------------------------------------------


def _recv_exact(sock: socket.socket, n: int) -> bytes | None:
    """从 socket 精确读取 n 字节。EOF 返回 None。"""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def send_msg(sock: socket.socket, obj: Any) -> None:
    """发送一条长度前缀 + UTF-8 JSON 编码的消息。

    Args:
        sock: 已连接的 socket。
        obj: 可 JSON 序列化的对象 (dict/list/str/num/bool/None)。
    """
    payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    sock.sendall(_HEADER.pack(len(payload)) + payload)


def recv_msg(sock: socket.socket) -> Any:
    """接收一条 JSON 消息。EOF 或格式错误返回 None。

    严格模式: 顶层必须是 dict, 且若含 ``cmd`` 字段必须在白名单内。
    """
    header = _recv_exact(sock, _HEADER.size)
    if header is None:
        return None
    (length,) = _HEADER.unpack(header)
    if length <= 0 or length > _MAX_MSG_SIZE:
        return None
    payload = _recv_exact(sock, length)
    if payload is None:
        return None
    try:
        obj = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        log.warning("IPC 收到非法 JSON payload, 已丢弃")
        return None
    # 纵深防御: 仅接受 dict, 且命令名白名单
    if not isinstance(obj, dict):
        return None
    cmd = obj.get("cmd")
    if cmd is not None and (not isinstance(cmd, str) or cmd not in _ALLOWED_CMDS):
        log.warning("IPC 收到非白名单命令: %r, 已丢弃", cmd)
        return None
    return obj


# ---------------------------------------------------------------------------
# 单实例锁 + 服务端
# ---------------------------------------------------------------------------


class SingleInstance:
    """单实例锁 + 命令服务端。

    用法::

        si = SingleInstance(port=53170)
        if not si.acquire():
            # 已有实例运行, 我退出
            sys.exit(0)
        si.serve(commands={"REFRESH": do_refresh, "QUIT": do_quit})

    命令格式: 长度前缀 + JSON 序列化的 ``{"cmd": str, "args": dict}``
    响应格式: 同上, ``{"ok": bool, "msg": str, "data": Any}``

    (R0 安全修复: 从 pickle 改为 JSON + 命令白名单, 杜绝本机任意进程 RCE。)
    """

    def __init__(
        self,
        port: int = DEFAULT_SINGLE_INSTANCE_PORT,
        host: str = "127.0.0.1",
    ) -> None:
        self.port = port
        self.host = host
        self._sock: socket.socket | None = None
        self._server_thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._commands: dict[str, Callable[..., Any]] = {}
        self._lock = threading.Lock()

    # ---- 锁 ----

    def acquire(self) -> bool:
        """尝试占用端口。返回 False 表示已有实例运行。

        Returns:
            True 如果当前实例成为主实例; False 如果已有实例运行。
        """
        s: socket.socket | None = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if sys.platform == "win32":
                with suppress(AttributeError, OSError):
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((self.host, self.port))
            s.listen(5)
            s.setblocking(False)
            self._sock = s
        except OSError as e:
            # bind 失败 = 已有实例运行; 显式关闭本 socket 避免 GC 资源泄漏警告
            if s is not None:
                with suppress(OSError):
                    s.close()
            log.debug("单实例锁占用失败 (已有实例?): %s", e)
            return False
        return True

    def release(self) -> None:
        """释放锁并停止服务端。"""
        self._stop.set()
        if self._sock is not None:
            with suppress(OSError):
                self._sock.close()
            self._sock = None
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=2.0)

    # ---- 命令服务端 ----

    def serve(self, commands: dict[str, Callable[..., Any]]) -> None:
        """启动后台线程, 接收并处理命令。

        Args:
            commands: 命令名 -> 回调函数的映射。回调接受 dict 参数, 返回任意可 pickle 值。
        """
        with self._lock:
            self._commands = dict(commands)
        if self._server_thread and self._server_thread.is_alive():
            return
        self._stop.clear()
        self._server_thread = threading.Thread(
            target=self._serve_loop, name="silo-ipc", daemon=True
        )
        self._server_thread.start()

    def _serve_loop(self) -> None:
        """主服务循环 (后台线程)。"""
        assert self._sock is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except BlockingIOError:
                self._stop.wait(0.2)
                continue
            except OSError:
                break
            # 每个连接独立线程处理 (避免长命令阻塞)
            t = threading.Thread(target=self._handle, args=(conn,), daemon=True)
            t.start()

    def _handle(self, conn: socket.socket) -> None:
        """处理单个客户端连接。"""
        try:
            with conn:
                conn.settimeout(_TIMEOUT)
                req = recv_msg(conn)
                if req is None:
                    return
                cmd = str(req.get("cmd", ""))
                args = req.get("args", {}) or {}
                # PING 是内置命令, 不需要用户注册 (供 is_running() 探测用)
                if cmd == "PING":
                    send_msg(conn, {"ok": True, "msg": "pong", "data": "pong"})
                    return
                with self._lock:
                    handler = self._commands.get(cmd)
                if handler is None:
                    resp: dict[str, Any] = {"ok": False, "msg": f"未知命令: {cmd}"}
                else:
                    try:
                        result = handler(**args) if isinstance(args, dict) else handler(args)
                        resp = {"ok": True, "msg": "ok", "data": result}
                    except Exception as e:
                        log.exception("命令 %s 执行失败", cmd)
                        resp = {"ok": False, "msg": f"{type(e).__name__}: {e}"}
                send_msg(conn, resp)
        except (OSError, struct.error) as e:
            log.debug("IPC 连接异常: %s", e)


# ---------------------------------------------------------------------------
# 客户端便捷函数
# ---------------------------------------------------------------------------


def send_command(
    cmd: str,
    *,
    args: dict[str, Any] | None = None,
    port: int = DEFAULT_SINGLE_INSTANCE_PORT,
    timeout: float = _TIMEOUT,
) -> Any:
    """向运行中的主实例发送一条命令。

    Args:
        cmd: 命令名 (如 ``"REFRESH"``)。
        args: 命令参数。
        port: IPC 端口。
        timeout: 超时秒数。

    Returns:
        服务端响应的 ``data`` 字段。

    Raises:
        SingleInstanceError: 没有实例运行或通信失败。
    """
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
            send_msg(sock, {"cmd": cmd, "args": args or {}})
            resp = recv_msg(sock)
    except OSError as e:
        msg = f"无法连接到运行中的 Silo 实例 (端口 {port}): {e}"
        raise SingleInstanceError(msg) from e
    if not isinstance(resp, dict) or not resp.get("ok"):
        msg = resp.get("msg", "未知错误") if isinstance(resp, dict) else "响应格式错误"
        raise SingleInstanceError(msg)
    return resp.get("data")


def is_running(port: int = DEFAULT_SINGLE_INSTANCE_PORT) -> bool:
    """检测是否有主实例在运行 (非侵入式)。"""
    try:
        send_command("PING", port=port, timeout=1.0)
    except SingleInstanceError:
        return False
    return True


__all__ = [
    "SingleInstance",
    "SingleInstanceError",
    "is_running",
    "recv_msg",
    "send_command",
    "send_msg",
]
