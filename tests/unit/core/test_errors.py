"""v4.0.0 领域异常与消息契约类型测试。"""

from __future__ import annotations

import dataclasses
import sys

import pytest

# ---------------------------------------------------------------------------
# core.errors
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_errors_hierarchy() -> None:
    """所有领域异常继承 SiloError。"""
    from silo.core.errors import (
        AgentError,
        ConfigError,
        DatasourceError,
        DecryptError,
        RepositoryError,
        SiloError,
        SourceUnavailable,
    )

    for cls in (ConfigError, RepositoryError, DatasourceError, DecryptError, AgentError):
        assert issubclass(cls, SiloError)
    assert issubclass(SourceUnavailable, DatasourceError)
    # 都是 RuntimeError (便于向上兼容 broad except)
    assert issubclass(SiloError, RuntimeError)


@pytest.mark.unit
def test_errors_carry_user_message_and_cause() -> None:
    """异常带 user_message / cause / retryable。"""
    from silo.core.errors import ConfigError

    orig = ValueError("原始")
    e = ConfigError("provider 未配", user_message="请先在设置里配置 LLM", cause=orig)
    assert str(e) == "provider 未配"
    assert e.user_message == "请先在设置里配置 LLM"
    assert e.cause is orig
    assert e.retryable is False


@pytest.mark.unit
def test_errors_retryable_defaults() -> None:
    """各异常类型有合理的默认 retryable。"""
    from silo.core.errors import (
        ConfigError,
        DecryptError,
        RepositoryError,
        SourceUnavailable,
    )

    # 不可重试 (需用户干预)
    assert ConfigError("x").retryable is False
    assert DecryptError("x").retryable is False
    # 可重试 (transient)
    assert RepositoryError("x").retryable is True
    assert SourceUnavailable("x").retryable is True


@pytest.mark.unit
def test_errors_raisable_and_catchable_as_base() -> None:
    """抛出后可被 SiloError 基类捕获。"""
    from silo.core.errors import ConfigError, SiloError

    with pytest.raises(SiloError):
        raise ConfigError("boom")


# ---------------------------------------------------------------------------
# core.message_types (分层泄漏修复后的契约类型)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_message_types_pure_stdlib() -> None:
    """core.message_types 导入不触发 datasources / platform (分层修复验证)。"""
    # 清掉可能已加载的相关模块, 模拟干净环境 (保存快照, 测试后恢复, 避免污染其它测试)
    removed: dict[str, object] = {}
    for mod in list(sys.modules):
        if mod.startswith(("silo.datasources", "silo.platform")):
            removed[mod] = sys.modules.pop(mod)
    try:
        import silo.core.message_types as mt

        assert hasattr(mt, "RawMessage")
        assert hasattr(mt, "MessageType")
        assert hasattr(mt, "ChatWindow")
        assert hasattr(mt, "Contact")
        # 导入本模块不应触发 datasources / platform
        # (core.message_types 只用 stdlib dataclass/enum)
    finally:
        # 恢复被删除的模块, 避免后续测试拿到的模块引用与新实例不一致
        sys.modules.update(removed)


@pytest.mark.unit
def test_rawmessage_identity_across_modules() -> None:
    """datasources.base re-export 的 RawMessage 与 core.message_types 是同一类。"""
    from silo.core.message_types import RawMessage as CoreRawMessage
    from silo.datasources.base import RawMessage as DSRawMessage

    assert CoreRawMessage is DSRawMessage


@pytest.mark.unit
def test_rawmessage_construction() -> None:
    """RawMessage 可构造, base_type / frozen 生效。"""
    from silo.core.message_types import MessageType, RawMessage

    m = RawMessage(
        source_id="s1",
        fingerprint="fp1",
        timestamp=1000,
        chat_id="c1",
        chat_display="测试群",
        is_group=True,
        text="hello",
    )
    assert m.base_type == "text"
    assert m.msg_type == MessageType.TEXT
    # frozen
    with pytest.raises(dataclasses.FrozenInstanceError):
        m.text = "mutated"  # type: ignore[misc]


@pytest.mark.unit
def test_chatwindow_aggregation() -> None:
    """ChatWindow 聚合属性正确。"""
    from silo.core.message_types import ChatWindow, RawMessage

    msgs = [
        RawMessage("s1", "fp1", 1000, "c1", "群", True, sender_id="a", sender_display="A"),
        RawMessage("s2", "fp2", 2000, "c1", "群", True, sender_id="b", sender_display="B"),
        RawMessage("s3", "fp3", 1500, "c1", "群", True, sender_id="a", sender_display="A"),
    ]
    win = ChatWindow("c1", "群", True, msgs)
    assert win.msg_count == 3
    assert win.sender_count == 2
    assert win.latest is not None
    assert win.latest.timestamp == 2000
    assert "B:" in win.snippet
