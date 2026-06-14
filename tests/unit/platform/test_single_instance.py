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
    """客户端能向服务端发命令并拿到响应。"""
    si = SingleInstance(port=port)
    assert si.acquire() is True
    si.serve(commands={"PING": lambda: "pong", "ADD": lambda a, b: a + b})
    try:
        time.sleep(0.1)  # 给服务线程启动时间
        assert send_command("PING", port=port) == "pong"
        assert send_command("ADD", args={"a": 2, "b": 3}, port=port) == 5
    finally:
        si.release()


@pytest.mark.unit
def test_send_command_unknown(port: int) -> None:
    """未知命令返回错误。"""
    si = SingleInstance(port=port)
    si.acquire()
    si.serve(commands={"PING": lambda: "pong"})
    try:
        with pytest.raises(SingleInstanceError, match="未知命令"):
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
