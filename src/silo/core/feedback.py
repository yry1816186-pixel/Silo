"""反馈学习层 (重构自原项目 ``feedback.py``)。

改进:
- **不再越权访问** ``Repository._tx()`` 私有 (原项目的设计缺陷)
- 通过 :class:`Repository` 公开 API 操作
- 权重调整幅度 (-5 dismiss / +3 done) 保持不变 (有意的非对称设计)
- 提取的归一化 pattern 算法保留
"""

from __future__ import annotations

from silo.core.models import Todo
from silo.core.repository import Repository

# 反馈权重调整幅度 (有意的不对称: 忽略的惩罚 > 完成的奖励)
DISMISS_DELTA = -5.0
DONE_DELTA = +3.0

# pattern 提取: 去标点 + 小写 + 取前 N 字符
_PATTERN_LEN = 12
_PUNCT = "，。！？、；：''（）()【】[]{}.,!?;:'\"`~@#"


def extract_pattern(text: str) -> str:
    """从待办标题提取归一化 pattern (用于学习去重)。

    去除空白与标点, 小写, 取前 :data:`_PATTERN_LEN` 字符。
    例: "明天提交季度报告!!" → "明天提交季度报告"
    """
    if not text:
        return ""
    cleaned = "".join(c for c in text if c not in _PUNCT and not c.isspace())
    cleaned = cleaned.lower()
    return cleaned[:_PATTERN_LEN]


def record_dismiss(repo: Repository, todo: Todo) -> None:
    """用户忽略了一个待办 → 记录反馈 + 降低该会话权重。

    Args:
        repo: 持久层
        todo: 被忽略的待办 (需有 source_wxid 与 title)
    """
    # 1. 更新待办状态
    from silo.core.models import TodoStatus

    if todo.id is not None:
        repo.set_todo_status(todo.id, TodoStatus.DISMISSED)

    # 2. 记录文本 pattern (下次自动降权)
    pattern = extract_pattern(todo.title)
    if pattern and todo.source_wxid:
        repo.add_feedback(source_wxid=todo.source_wxid, text_pattern=pattern, action="dismiss")

    # 3. 降低该会话权重 (反馈学习)
    if todo.source_wxid:
        repo.adjust_chat_weight(todo.source_wxid, DISMISS_DELTA, dismiss=True)


def record_done(repo: Repository, todo: Todo) -> None:
    """用户完成了一个待办 → 记录反馈 + 提升该会话权重。"""
    from silo.core.models import TodoStatus

    if todo.id is not None:
        repo.set_todo_status(todo.id, TodoStatus.DONE)

    pattern = extract_pattern(todo.title)
    if pattern and todo.source_wxid:
        repo.add_feedback(source_wxid=todo.source_wxid, text_pattern=pattern, action="done")

    if todo.source_wxid:
        repo.adjust_chat_weight(todo.source_wxid, DONE_DELTA, done=True)


def record_todo_dismiss_by_id(repo: Repository, todo_id: int) -> None:
    """通过 id 忽略待办 (UI 回调便捷用)。"""
    todo = repo.get_todo(todo_id)
    if todo is not None:
        record_dismiss(repo, todo)


def record_todo_done_by_id(repo: Repository, todo_id: int) -> None:
    """通过 id 完成待办 (UI 回调便捷用)。"""
    todo = repo.get_todo(todo_id)
    if todo is not None:
        record_done(repo, todo)


__all__ = [
    "DISMISS_DELTA",
    "DONE_DELTA",
    "extract_pattern",
    "record_dismiss",
    "record_done",
    "record_todo_dismiss_by_id",
    "record_todo_done_by_id",
]
