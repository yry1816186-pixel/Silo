"""思路 Silo 领域模型 (分析后的应用层对象)。

与 :mod:`silo.datasources.base` 的 ``RawMessage`` 区分:
- ``RawMessage`` 是数据源产出的**原始**消息 (输入)
- 本模块的 ``Todo`` / ``FileItem`` 等是**分析后**的应用层对象 (输出)

所有模型用 pydantic v2, 便于序列化与校验。
与 repository 层通过 dict 互转。
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import IntEnum, StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# 枚举
# ---------------------------------------------------------------------------


class Priority(IntEnum):
    """待办优先级 (1=最高, 3=最低, 与原项目一致)。"""

    HIGH = 1
    MEDIUM = 2
    LOW = 3

    @property
    def emoji(self) -> str:
        """UI 用的优先级 emoji。"""
        return {1: "🔴", 2: "🟡", 3: "🟢"}.get(self.value, "⚪")

    @property
    def label_zh(self) -> str:
        """中文标签。"""
        return {1: "高", 2: "中", 3: "低"}.get(self.value, "?")

    @property
    def label_en(self) -> str:
        """英文标签。"""
        return {1: "high", 2: "medium", 3: "low"}.get(self.value, "?")


class TodoStatus(StrEnum):
    """待办状态。"""

    OPEN = "open"  # 待处理
    DONE = "done"  # 已完成
    DISMISSED = "dismissed"  # 已忽略
    STALE = "stale"  # 超期老化
    ARCHIVED = "archived"  # 归档 (重新分析前清理)
    DELETED = "deleted"  # Phase 4: 软删除 (用户显式删除, list_todos 默认不返回)


class FileStatus(StrEnum):
    """待处理文件状态。"""

    PENDING = "pending"
    HANDLED = "handled"
    DISMISSED = "dismissed"


class RunStatus(StrEnum):
    """单次刷新运行的状态。"""

    OK = "ok"
    SKIPPED = "skipped"  # 跳过 (如目标未运行)
    FAILED = "failed"


# ---------------------------------------------------------------------------
# 基类
# ---------------------------------------------------------------------------


class _SiloModel(BaseModel):
    """项目模型基类 (统一配置)。"""

    model_config = ConfigDict(
        frozen=False,  # 允许状态变更
        extra="ignore",  # 忽略未知字段 (DB schema 演进容错)
        use_enum_values=False,  # 保留枚举类型
        validate_assignment=True,  # 赋值时也校验
        arbitrary_types_allowed=True,
    )


# ---------------------------------------------------------------------------
# 领域对象
# ---------------------------------------------------------------------------


class Todo(_SiloModel):
    """待办事项 (LLM 提取 + 去重 + 老化)。

    指纹字段 ``fingerprint`` 用于去重, 由 source_wxid + 归一化 title 生成。

    v2 新增字段:
        - ``due_at``: 解析后的结构化截止时间 (Unix 秒, None=无截止时间)
        - ``confidence``: 提取置信度 (0.0-1.0, 来自 LLM 或规则评分归一)
        - ``extracted_from_msg_id``: 触发该待办的具体消息指纹 (用于"查看原文")
        - ``sender_id``: 发送者 id (用于按发送人维度的反馈学习)
    """

    id: int | None = None
    fingerprint: str
    title: str = Field(..., min_length=1, max_length=200)
    detail: str = ""
    source_chat: str = ""
    source_wxid: str = ""
    source_sender: str = ""
    # v2: 发送者 id (与 source_sender 显示名区分, 反馈学习用)
    source_sender_id: str = ""
    # v2: 触发该待办的具体消息指纹 (供"查看原文"定位)
    extracted_from_msg_fp: str = ""
    source_msg_ts: int = 0  # 触发消息时间戳 (Unix 秒)
    priority: Priority = Priority.LOW
    due_hint: str = ""
    # v2: 解析后的结构化截止时间 (None=未解析出/无截止)
    due_at: float | None = None
    status: TodoStatus = TodoStatus.OPEN
    # v2: 提取置信度 (LLM 报告或规则评分归一, 0.0-1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)

    # 时间戳 (Unix 秒, float)
    created_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())
    updated_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())
    done_at: float | None = None

    @field_validator("priority", mode="before")
    @classmethod
    def _coerce_priority(cls, v: Any) -> Any:
        """允许 int / str / Priority 互转。"""
        if isinstance(v, int | str) and not isinstance(v, Priority):
            try:
                return Priority(int(v))
            except (ValueError, TypeError):
                return Priority.LOW
        return v

    @property
    def is_open(self) -> bool:
        """是否仍待处理 (open, 未完成/忽略/老化)。"""
        return self.status == TodoStatus.OPEN

    @property
    def is_terminal(self) -> bool:
        """是否处于终态 (done/dismissed/deleted)。"""
        return self.status in {TodoStatus.DONE, TodoStatus.DISMISSED, TodoStatus.DELETED}

    @property
    def is_overdue(self) -> bool:
        """是否已过期 (有 due_at 且早于现在, 且仍 open)。"""
        if self.due_at is None or not self.is_open:
            return False
        return self.due_at < datetime.now(tz=UTC).timestamp()


class FileItem(_SiloModel):
    """待处理文件 (LLM 识别出的需查看/处理的文件消息)。"""

    id: int | None = None
    fingerprint: str
    file_name: str = ""
    file_size: int = 0
    sender: str = ""
    source_chat: str = ""
    source_wxid: str = ""
    source_msg_ts: int = 0
    status: FileStatus = FileStatus.PENDING
    created_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())

    @property
    def is_pending(self) -> bool:
        return self.status == FileStatus.PENDING

    @property
    def size_human(self) -> str:
        """人类可读的文件大小 (如 "1.5MB")。"""
        return _format_size(self.file_size)


class Session(_SiloModel):
    """会话摘要 (每会话每刷新窗口一条)。"""

    id: int | None = None
    window_start: float
    window_end: float
    source_wxid: str
    source_chat: str = ""
    is_group: bool = False
    msg_count: int = 0
    sender_count: int = 0
    snippet: str = ""
    created_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())


class Contact(_SiloModel):
    """联系人/群画像 (缓存)。"""

    username: str  # wxid / 群id / 数据源内唯一 ID
    display: str = ""
    nickname: str = ""
    remark: str = ""
    is_group: bool = False
    updated_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())

    @property
    def best_display(self) -> str:
        """显示名优先级: 备注 > 昵称 > username。"""
        return self.remark or self.nickname or self.display or self.username


class ChatWeight(_SiloModel):
    """会话权重 (反馈学习调整, 0-100)。"""

    username: str
    display: str = ""
    is_group: bool = False
    weight: float = Field(50.0, ge=0.0, le=100.0)
    dismiss_count: int = 0
    done_count: int = 0
    updated_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())


class FeedbackRule(_SiloModel):
    """反馈规则 (用户忽略/完成的文本模式, 用于学习降权)。"""

    id: int | None = None
    source_wxid: str = ""  # 空表示全局
    text_pattern: str
    action: str  # "dismiss" / "done"
    count: int = 1
    created_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())
    updated_at: float = Field(default_factory=lambda: datetime.now(tz=UTC).timestamp())


class RunRecord(_SiloModel):
    """单次刷新运行的记录 (用于排查与统计)。"""

    id: int | None = None
    started_at: float
    finished_at: float | None = None
    ok: bool = False
    status: RunStatus = RunStatus.FAILED
    window_start: float | None = None
    window_end: float | None = None
    msgs_fetched: int = 0
    todos_added: int = 0
    files_added: int = 0
    errors: str = ""
    note: str = ""


# ---------------------------------------------------------------------------
# 辅助函数
# ---------------------------------------------------------------------------


def _format_size(n: int) -> str:
    """字节数转人类可读字符串。"""
    if not n:
        return ""
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}TB"


# ---------------------------------------------------------------------------
# 类型别名 (供 type hints 用)
# ---------------------------------------------------------------------------


TodoList = list[Todo]
FileItemList = list[FileItem]


__all__ = [
    "ChatWeight",
    "Contact",
    "FeedbackRule",
    "FileItem",
    "FileItemList",
    "FileStatus",
    "Priority",
    "RunRecord",
    "RunStatus",
    "Session",
    "Todo",
    "TodoList",
    "TodoStatus",
]
