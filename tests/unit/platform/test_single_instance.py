"""``silo.platform.single_instance`` 单元测试。"""

from __future__ import annotations

import socket
import time

import pytest

from silo.platform.single_instance import (
    SingleInstance,
    SingleInstanceError,
    is_running,
    send_command,
)


def _free_port() -> int:
    """分配一个空闲端口 (bind 到 0, 让 OS 分配, 立即关闭)。"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def port() -> int:
    """每个测试用一个独立端口。"""
    return _free_port()


@pytest.mark.unit
def test_acquire_release(port: int) -> None:
    """单个实例能成功 acquire 并 release。"""
    si = SingleInstance(port=port)
    assert si.acquire() is True
    si.serve(commands={"PING": lambda: "pong"})
    try:
        # 第二次 acquire 同端口应失败
        si2 = SingleInstance(port=port)
        assert si2.acquire() is False
        si2.release()  # 清理失败的 socket, 避免 GC 警告
    finally:
        si.release()


@pytest.mark.unit
def test_send_command_roundtrip(port: int) -> None:
    """客户端能向服务端发命令并拿到响应。

    R0 安全修复后: 命令名必须在白名单内。测试用 ECHO (白名单中的测试命令)。
    """
    si = SingleInstance(port=port)
    assert si.acquire() is True
    si.serve(commands={"ECHO": lambda **kw: kw})
    try:
        time.sleep(0.1)  # 给服务线程启动时间
        # PING 是内置命令, 即便用户注册了也会被内置优先处理
        assert send_command("PING", port=port) == "pong"
        assert send_command("ECHO", args={"x": 2, "y": "hi"}, port=port) == {"x": 2, "y": "hi"}
    finally:
        si.release()


@pytest.mark.unit
def test_send_command_unknown(port: int) -> None:
    """未知命令 (非白名单) 在协议层被拒, 返回错误。

    R0 修复: 旧版返回 "未知命令"; v2 更严格, 非白名单命令直接被丢弃,
    客户端收到 "响应格式错误"。这是更强的安全保证。
    """
    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"PING": lambda: "pong"})
    try:
        # DOES_NOT_EXIST 不在白名单 -> recv_msg 返回 None -> 报响应格式错误
        with pytest.raises(SingleInstanceError):
            send_command("DOES_NOT_EXIST", port=port)
    finally:
        si.release()


@pytest.mark.unit
def test_send_command_no_instance(port: int) -> None:
    """无实例运行时发送命令抛 :class:`SingleInstanceError`。"""
    with pytest.raises(SingleInstanceError):
        send_command("PING", port=port)


@pytest.mark.unit
def test_is_running(port: int) -> None:
    """``is_running`` 正确反映实例状态。"""
    assert is_running(port=port) is False
    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"PING": lambda: "pong"})
    try:
        assert is_running(port=port) is True
    finally:
        si.release()


@pytest.mark.unit
def test_command_handler_exception(port: int) -> None:
    """handler 抛异常时返回错误响应而非崩溃服务端。"""

    def boom() -> None:
        msg = "炸了"
        raise RuntimeError(msg)

    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"BOOM": boom, "PING": lambda: "pong"})
    try:
        with pytest.raises(SingleInstanceError, match="炸了"):
            send_command("BOOM", port=port)
        # 服务端仍存活 (PING 仍能响应)
        assert send_command("PING", port=port) == "pong"
    finally:
        si.release()


@pytest.mark.unit
def test_protocol_send_recv_msg(port: int) -> None:
    """send_msg / recv_msg 协议函数能正确收发。"""
    si = SingleInstance(port=port)
    si.acquire()
    received: list[dict[str, object]] = []

    def echo(**payload: object) -> dict[str, object]:
        received.append(payload)
        return {"echoed": payload}

    si.serve(commands={"ECHO": echo})
    try:
        resp = send_command("ECHO", args={"x": 1, "y": "hi"}, port=port)
        assert resp == {"echoed": {"x": 1, "y": "hi"}}
        assert received == [{"x": 1, "y": "hi"}]
    finally:
        si.release()


@pytest.mark.unit
def test_rejects_pickle_payload(port: int) -> None:
    """R0 安全修复: 服务端必须拒绝 pickle payload (本机 RCE 防护)。

    旧版用 ``pickle.loads`` 反序列化, 任意本机进程可连 127.0.0.1 发恶意
    pickle 触发 RCE。v2 改用 JSON, 此测试用 pickle payload 验证被拒绝。
    """
    import pickle
    import struct

    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"REFRESH": lambda: "ok"})
    try:
        time.sleep(0.1)
        # 构造一个 pickle payload (模拟攻击者发的恶意包)
        evil_payload = pickle.dumps({"cmd": "REFRESH", "args": {}})
        with socket.create_connection(("127.0.0.1", port), timeout=2.0) as sock:
            sock.sendall(struct.pack(">I", len(evil_payload)) + evil_payload)
            # 服务端应识别为非法 JSON, 关闭连接 (recv 返回 b'')
            data = sock.recv(4096)
        # 连接被关闭或返回空, 服务端不崩溃
        assert data == b"" or len(data) < 8
        # 服务端仍存活: 正常 JSON 命令仍能响应
        assert send_command("PING", port=port) == "pong"
    finally:
        si.release()


@pytest.mark.unit
def test_rejects_non_whitelisted_cmd(port: int) -> None:
    """R0 安全修复: 非白名单命令在协议层被拒。"""
    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"REFRESH": lambda: "ok"})
    try:
        time.sleep(0.1)
        # 一个不在白名单的命令名
        with pytest.raises(SingleInstanceError):
            # SNEAKY 不在 _ALLOWED_CMDS, recv_msg 返回 None -> 客户端报错
            send_command("SNEAKY", port=port)
        # 服务端仍存活
        assert send_command("PING", port=port) == "pong"
    finally:
        si.release()


@pytest.mark.unit
def test_ping_works_without_handler(port: int) -> None:
    """R0 修复: PING 是内置命令, 即便用户没注册 handler 也能响应。

    这修复了 v1 的死代码: is_running() 发 PING 但没人处理 -> 永远返回 False。
    """
    si = SingleInstance(port=port)
    si.acquire()
    # 不注册任何 handler
    si.serve(commands={})
    try:
        time.sleep(0.1)
        assert is_running(port=port) is True
        assert send_command("PING", port=port) == "pong"
    finally:
        si.release()
