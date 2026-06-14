"""数据源抽象接口。

所有数据源 (聊天客户端、手动物理导入、未来的邮件/IM) 都实现这个接口,
使上层 LLM/调度/UI 与具体数据源完全解耦。

设计要点
--------

1. **只读**: 数据源绝不写回原始数据, 只增量读取。
2. **有状态**: 维护一个"游标" (cursor), 表示上次读取到哪个时间点。
   每次调用 :meth:`DataSource.fetch_incremental` 只返回新数据。
3. **失败友好**: 数据源可能临时不可用 (如目标客户端未运行),
   应返回空结果而非抛异常, 由调度器决定重试策略。
4. **配置驱动**: 每个数据源有自己的配置 schema, 通过 :meth:`config_schema`
   暴露给设置 UI。
"""

from __future__ import annotations

import abc
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

# ---------------------------------------------------------------------------
# 通用消息模型 (数据源无关)
# ---------------------------------------------------------------------------


class MessageType(StrEnum):
    """消息类型 (覆盖大多数 IM 场景)。"""

    TEXT = "text"
    IMAGE = "image"
    VOICE = "voice"
    VIDEO = "video"
    STICKER = "sticker"
    FILE = "file"
    LINK = "link"
    LOCATION = "location"
    CALL = "call"
    SYSTEM = "system"
    RECALL = "recall"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class RawMessage:
    """数据源产出的原始消息 (规范化后)。

    所有数据源必须把各自格式映射到这个统一模型。
    """

    # 标识
    source_id: str  # 数据源内部唯一 ID (如 local_id + db_path)
    fingerprint: str  # 跨数据源去重用的稳定指纹

    # 时间 (UTC 秒)
    timestamp: int

    # 会话
    chat_id: str  # 会话标识 (wxid / 邮件 thread id / ...)
    chat_display: str  # 会话显示名
    is_group: bool = False

    # 发送者
    sender_id: str = ""
    sender_display: str = ""

    # 内容
    msg_type: MessageType = MessageType.TEXT
    text: str = ""  # 渲染后的可读文本
    raw_content: str = ""  # 原始内容 (供 LLM 上下文)

    # 文件消息特有
    file_name: str = ""
    file_size: int = 0

    @property
    def base_type(self) -> str:
        """供重要度评分用的简化类型字符串。"""
        return self.msg_type.value


@dataclass(frozen=True, slots=True)
class ChatWindow:
    """一个会话在某时间窗口内的消息聚合。

    由 :meth:`DataSource.fetch_incremental` 返回。LLM 分析以窗口为单位。
    """

    chat_id: str
    chat_display: str
    is_group: bool
    messages: list[RawMessage] = field(default_factory=list)

    @property
    def msg_count(self) -> int:
        return len(self.messages)

    @property
    def sender_count(self) -> int:
        return len({m.sender_id for m in self.messages if m.sender_id})

    @property
    def latest(self) -> RawMessage | None:
        return max(self.messages, key=lambda m: m.timestamp) if self.messages else None

    @property
    def snippet(self) -> str:
        """最新一条消息的简短摘要。"""
        m = self.latest
        if not m:
            return ""
        text = m.text or ""
        if len(text) > 80:
            text = text[:80] + "…"
        return f"{m.sender_display}: {text}" if m.sender_display else text


# ---------------------------------------------------------------------------
# 联系人/会话画像
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Contact:
    """联系人/群画像 (规范化)。"""

    id: str  # 数据源内唯一 ID
    display: str = ""  # 显示名 (备注 > 昵称 > ID)
    nickname: str = ""
    remark: str = ""
    is_group: bool = False


# ---------------------------------------------------------------------------
# 配置 schema
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class FieldSpec:
    """数据源配置字段规格 (供 UI 自动渲染表单)。"""

    name: str
    label: str
    type: str  # "string" | "int" | "bool" | "password" | "path" | "choice"
    required: bool = False
    default: Any = None
    help: str = ""
    choices: list[str] | None = None  # type=choice 时
    placeholder: str = ""


@dataclass(slots=True)
class DataSourceMeta:
    """数据源元信息 (展示用)。"""

    id: str  # 唯一标识 (如 "wechat", "manual")
    name: str  # 显示名 (中文)
    description: str
    icon: str = ""  # emoji 或图标路径
    version: str = "1.0"
    author: str = ""
    homepage: str = ""
    config_fields: list[FieldSpec] = field(default_factory=list)
    # 数据源是否需要目标程序运行 (影响 UI 提示)
    requires_target_running: bool = False
    target_process_name: str = ""


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------


class HealthStatus(StrEnum):
    """数据源健康状态。"""

    OK = "ok"
    WARNING = "warning"
    ERROR = "error"
    UNAVAILABLE = "unavailable"  # 临时不可用 (如目标未运行)


@dataclass(slots=True)
class HealthReport:
    """健康检查结果。"""

    status: HealthStatus
    message: str = ""
    details: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# 抽象接口
# ---------------------------------------------------------------------------


class DataSource(Protocol):
    """数据源协议 (结构化子类型)。

    所有数据源必须实现此协议。实现类同时提供类方法 :meth:`meta` 返回元信息。
    """

    @classmethod
    def meta(cls) -> DataSourceMeta:
        """返回数据源元信息。"""
        ...

    def __init__(self, config: dict[str, Any]) -> None:
        """用配置字典初始化。"""
        ...

    def health_check(self) -> HealthReport:
        """检查数据源是否可用 (不抛异常)。

        Returns:
            :class:`HealthReport`。
        """
        ...

    def fetch_incremental(
        self,
        cursor: int | None,
        lookback_seconds: int,
    ) -> tuple[list[ChatWindow], int]:
        """增量读取新消息。

        Args:
            cursor: 上次读取到的时间戳 (Unix 秒), None 表示首次。
            lookback_seconds: 回看时长 (容错用)。

        Returns:
            (chat_windows, new_cursor)。
            即使无新消息也返回 ``([], new_cursor)``。
        """
        ...

    def fetch_context(
        self,
        chat_id: str,
        around_timestamp: int,
        count: int = 20,
    ) -> list[RawMessage]:
        """读取某会话某时间点附近的原始消息 (供"看原文"功能)。

        Args:
            chat_id: 会话 ID。
            around_timestamp: 中心时间戳。
            count: 返回条数上限。

        Returns:
            按时间正序的 :class:`RawMessage` 列表。
        """
        ...

    def list_contacts(self) -> Iterator[Contact]:
        """枚举所有联系人/群 (用于 UI 展示)。"""
        ...

    def close(self) -> None:
        """释放资源。"""
        ...


# ---------------------------------------------------------------------------
# 抽象基类 (可选, 提供默认实现)
# ---------------------------------------------------------------------------


class AbstractDataSource(abc.ABC):
    """数据源抽象基类, 提供部分默认实现。

    子类必须实现:
        - :meth:`meta` (类方法)
        - :meth:`health_check`
        - :meth:`_fetch_incremental_impl`
        - :meth:`_fetch_context_impl`
        - :meth:`_list_contacts_impl`

    基类负责: 游标管理、异常兜底、上下文管理。
    """

    def __init__(self, config: dict[str, Any]) -> None:
        self.config: dict[str, Any] = dict(config)
        self._closed = False

    @classmethod
    @abc.abstractmethod
    def meta(cls) -> DataSourceMeta:
        """子类必须提供元信息。"""

    @abc.abstractmethod
    def health_check(self) -> HealthReport:
        """子类必须实现健康检查。"""

    @abc.abstractmethod
    def _fetch_incremental_impl(
        self,
        cursor: int | None,
        lookback_seconds: int,
    ) -> tuple[list[ChatWindow], int]:
        """子类提供的增量读取实现 (基类负责异常兜底)。"""

    def fetch_incremental(
        self,
        cursor: int | None,
        lookback_seconds: int,
    ) -> tuple[list[ChatWindow], int]:
        """增量读取 (带异常兜底)。"""
        if self._closed:
            return [], cursor or 0
        try:
            windows, new_cursor = self._fetch_incremental_impl(cursor, lookback_seconds)
        except Exception:
            import logging

            logging.getLogger(__name__).exception("数据源 %s 增量读取失败", self.meta().id)
            return [], cursor or 0
        return windows, new_cursor

    def _fetch_context_impl(
        self,
        chat_id: str,
        around_timestamp: int,
        count: int = 20,
    ) -> list[RawMessage]:
        """子类可覆盖: 读取上下文。默认返回空。"""
        return []

    def fetch_context(
        self,
        chat_id: str,
        around_timestamp: int,
        count: int = 20,
    ) -> list[RawMessage]:
        """读取上下文 (带异常兜底)。"""
        if self._closed:
            return []
        try:
            return self._fetch_context_impl(chat_id, around_timestamp, count)
        except Exception:
            import logging

            logging.getLogger(__name__).exception("数据源 %s 读取上下文失败", self.meta().id)
            return []

    def _list_contacts_impl(self) -> Iterator[Contact]:
        """子类可覆盖: 枚举联系人。默认返回空迭代器。"""
        return iter(())

    def list_contacts(self) -> Iterator[Contact]:
        """枚举联系人 (带异常兜底)。"""
        if self._closed:
            return iter(())
        try:
            return self._list_contacts_impl()
        except Exception:
            import logging

            logging.getLogger(__name__).exception("数据源 %s 枚举联系人失败", self.meta().id)
            return iter(())

    def close(self) -> None:
        """标记关闭。子类可覆盖以释放资源, 但应调用 ``super().close()``。"""
        self._closed = True

    def __enter__(self) -> AbstractDataSource:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


__all__ = [
    "AbstractDataSource",
    "ChatWindow",
    "Contact",
    "DataSource",
    "DataSourceMeta",
    "FieldSpec",
    "HealthReport",
    "HealthStatus",
    "MessageType",
    "RawMessage",
]
