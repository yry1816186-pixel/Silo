"""数据源无关的消息契约类型 (v4.0.0)。

修复分层泄漏: v3 的 ``core/importance.py`` (纯评分逻辑) 从
``datasources.base`` 导入 :class:`RawMessage`, 把整个数据源子系统
(含 sqlite3 / events) 拖进纯核心层。

本模块定义**纯 stdlib** 的契约类型 (:class:`MessageType` /
:class:`RawMessage` / :class:`ChatWindow` / :class:`Contact`),
作为 ``core`` 与 ``datasources`` 共享的唯一真相源。

- ``core`` 层从本模块 import (不依赖 datasources)
- ``datasources/base.py`` 从本模块 re-export (向后兼容所有
  ``from silo.datasources.base import RawMessage`` 的老代码)

刻意与 :mod:`silo.core.models` 分离: 后者是 pydantic **应用层**对象
(分析后的 Todo/FileItem), 本模块是 stdlib dataclass **数据源契约**对象。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

__all__ = ["ChatWindow", "Contact", "MessageType", "RawMessage"]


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


@dataclass(frozen=True, slots=True)
class Contact:
    """联系人/群画像 (规范化)。"""

    id: str  # 数据源内唯一 ID
    display: str = ""  # 显示名 (备注 > 昵称 > ID)
    nickname: str = ""
    remark: str = ""
    is_group: bool = False
