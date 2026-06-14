"""``silo.datasources.base`` 抽象接口测试。"""

from __future__ import annotations

import pytest

from silo.datasources.base import (
    AbstractDataSource,
    ChatWindow,
    DataSourceMeta,
    FieldSpec,
    HealthReport,
    HealthStatus,
    MessageType,
    RawMessage,
)


@pytest.mark.unit
def test_message_type_enum() -> None:
    """MessageType 枚举值符合预期。"""
    assert MessageType.TEXT.value == "text"
    assert MessageType.FILE.value == "file"
    assert MessageType.IMAGE.value == "image"


@pytest.mark.unit
def test_raw_message_basic() -> None:
    """RawMessage 基本 dataclass 行为。"""
    m = RawMessage(
        source_id="m1",
        fingerprint="fp1",
        timestamp=1_700_000_000,
        chat_id="c1",
        chat_display="张三",
        sender_id="s1",
        sender_display="李四",
        text="你好",
    )
    assert m.msg_type == MessageType.TEXT
    assert m.base_type == "text"
    assert m.file_size == 0


def _msg(
    mid: str,
    ts: int,
    sender_id: str,
    sender_display: str,
    *,
    text: str,
) -> RawMessage:
    """测试辅助: 用关键字构造 RawMessage, 避免位置参数错位。"""
    return RawMessage(
        source_id=mid,
        fingerprint=f"f-{mid}",
        timestamp=ts,
        chat_id="c1",
        chat_display="群A",
        is_group=True,
        sender_id=sender_id,
        sender_display=sender_display,
        text=text,
    )


@pytest.mark.unit
def test_chat_window_aggregations() -> None:
    """ChatWindow 的 msg_count/sender_count/latest 正确。"""
    msgs = [
        _msg("1", 100, "a", "A", text="hi"),
        _msg("2", 200, "b", "B", text="yo"),
        _msg("3", 150, "a", "A", text="again"),
    ]
    win = ChatWindow(chat_id="c1", chat_display="群A", is_group=True, messages=msgs)
    assert win.msg_count == 3
    assert win.sender_count == 2  # a, b
    assert win.latest is not None
    assert win.latest.source_id == "2"  # timestamp=200 最大
    assert win.snippet.startswith("B: yo")


@pytest.mark.unit
def test_chat_window_empty() -> None:
    """空 ChatWindow 边界情况。"""
    win = ChatWindow(chat_id="c", chat_display="x", is_group=False)
    assert win.msg_count == 0
    assert win.sender_count == 0
    assert win.latest is None
    assert win.snippet == ""


@pytest.mark.unit
def test_chat_window_snippet_truncation() -> None:
    """snippet 超长时被截断。"""
    long_text = "x" * 200
    m = RawMessage(
        source_id="1",
        fingerprint="f1",
        timestamp=100,
        chat_id="c1",
        chat_display="x",
        is_group=False,
        sender_id="s",
        sender_display="S",
        text=long_text,
    )
    win = ChatWindow(chat_id="c1", chat_display="x", is_group=False, messages=[m])
    assert len(win.snippet) <= 86  # "S: " + 80 + "…"
    assert win.snippet.endswith("…")


@pytest.mark.unit
def test_field_spec_defaults() -> None:
    """FieldSpec 默认值合理。"""
    f = FieldSpec(name="path", label="路径", type="path")
    assert f.required is False
    assert f.default is None
    assert f.choices is None


@pytest.mark.unit
def test_data_source_meta() -> None:
    """DataSourceMeta 能正确构造。"""
    meta = DataSourceMeta(
        id="manual",
        name="手动导入",
        description="从 JSON/CSV 文件导入",
        icon="📁",
    )
    assert meta.id == "manual"
    assert meta.requires_target_running is False


@pytest.mark.unit
def test_health_status_values() -> None:
    """HealthStatus 枚举值齐全。"""
    assert {s.value for s in HealthStatus} == {"ok", "warning", "error", "unavailable"}


# ---------------------------------------------------------------------------
# AbstractDataSource 子类测试用例
# ---------------------------------------------------------------------------


class _FakeDataSource(AbstractDataSource):
    """用于测试 AbstractDataSource 的默认行为。"""

    fail = False  # 类级开关

    @classmethod
    def meta(cls) -> DataSourceMeta:
        return DataSourceMeta(id="fake", name="Fake", description="测试用")

    def health_check(self) -> HealthReport:
        return HealthReport(status=HealthStatus.OK, message="all good")

    def _fetch_incremental_impl(
        self, cursor: int | None, lookback_seconds: int
    ) -> tuple[list[ChatWindow], int]:
        if self.fail:
            msg = "boom"
            raise RuntimeError(msg)
        now = 1_700_000_000
        m = RawMessage(
            source_id="m1",
            fingerprint="fp1",
            timestamp=now,
            chat_id="c1",
            chat_display="测试",
            sender_id="s1",
            sender_display="用户",
            text="你好",
        )
        win = ChatWindow(chat_id="c1", chat_display="测试", is_group=False, messages=[m])
        return [win], now


@pytest.mark.unit
def test_abstract_data_source_normal() -> None:
    """正常调用走实现类, 返回结果。"""
    ds = _FakeDataSource({})
    windows, cursor = ds.fetch_incremental(cursor=None, lookback_seconds=60)
    assert cursor == 1_700_000_000
    assert len(windows) == 1
    assert windows[0].msg_count == 1


@pytest.mark.unit
def test_abstract_data_source_exception_swallowed() -> None:
    """实现类抛异常时, fetch_incremental 兜底返回空 + 旧游标。"""
    _FakeDataSource.fail = True
    try:
        ds = _FakeDataSource({})
        windows, cursor = ds.fetch_incremental(cursor=12345, lookback_seconds=60)
        assert windows == []
        assert cursor == 12345
    finally:
        _FakeDataSource.fail = False


@pytest.mark.unit
def test_abstract_data_source_context_manager() -> None:
    """AbstractDataSource 支持 with 语法。"""
    with _FakeDataSource({}) as ds:
        assert ds._closed is False
    assert ds._closed is True


@pytest.mark.unit
def test_abstract_data_source_close_blocks_fetch() -> None:
    """close 后 fetch_incremental 返回空。"""
    ds = _FakeDataSource({})
    ds.close()
    windows, cursor = ds.fetch_incremental(cursor=None, lookback_seconds=60)
    assert windows == []
    assert cursor == 0


@pytest.mark.unit
def test_abstract_data_source_default_context_contacts() -> None:
    """未覆盖 _fetch_context_impl / _list_contacts_impl 时返回空。"""
    ds = _FakeDataSource({})
    assert ds.fetch_context("c1", 1000) == []
    assert list(ds.list_contacts()) == []
