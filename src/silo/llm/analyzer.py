"""LLM 待办分析器 (整合 provider + prompts + importance 过滤)。

复用原项目 ``analyzer.py`` 的双层架构:
1. importance 评分过滤 (规则层粗筛)
2. LLM 语义判断 (精筛)

改进:
- 通过 :class:`LLMProviderBase` 抽象, 与具体 provider 解耦
- 接收 :class:`ChatWindow` (统一模型)
- 产出 :class:`TodoCandidate` (标准化)
- 失败优雅降级 (LLM 不可用时仅规则模式)
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from silo.core.config import LLMConfig
from silo.core.importance import filter_messages, should_analyze_chat
from silo.core.repository import Repository
from silo.datasources.base import ChatWindow, RawMessage
from silo.llm.prompts import (
    build_user_prompt,
    extract_todo_candidates,
    parse_llm_json,
)
from silo.llm.provider import (
    ChatMessage,
    CloudNotConfirmedError,
    LLMError,
    LLMProviderBase,
    create_provider,
)

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 候选项
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class TodoCandidate:
    """LLM 提取的待办候选项 (尚未持久化)。"""

    title: str
    detail: str = ""
    source_chat: str = ""
    source_wxid: str = ""
    source_msg_ts: int = 0
    priority: int = 3  # 1 高 / 2 中 / 3 低
    due_hint: str = ""
    fingerprint: str = ""

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = _make_fingerprint(self.source_wxid, self.title)


@dataclass(slots=True)
class FileCandidate:
    """LLM/规则提取的文件候选项。"""

    file_name: str
    file_size: int = 0
    sender: str = ""
    source_chat: str = ""
    source_wxid: str = ""
    source_msg_ts: int = 0
    fingerprint: str = ""

    def __post_init__(self) -> None:
        if not self.fingerprint:
            self.fingerprint = _make_fingerprint(
                self.source_wxid, self.file_name, str(self.source_msg_ts)
            )


@dataclass(slots=True)
class AnalysisResult:
    """单次分析结果。"""

    todos: list[TodoCandidate] = field(default_factory=list)
    files: list[FileCandidate] = field(default_factory=list)
    chats_analyzed: int = 0
    chats_skipped: int = 0
    llm_enabled: bool = False
    errors: list[str] = field(default_factory=list)


def _make_fingerprint(*parts: str) -> str:
    """生成去重指纹 (归一化后 sha1)。"""
    normalized = "|".join(_normalize(p) for p in parts)
    return hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:32]


def _normalize(text: str) -> str:
    """归一化文本用于指纹 (去空白 + 小写 + 去标点)。"""
    import re

    text = re.sub(r"\s+", "", text.lower().strip())
    punct = "，。！？、；：''（）()【】[]{}.,!?;:'\"`~@#"
    return "".join(c for c in text if c not in punct)


# ---------------------------------------------------------------------------
# 分析器
# ---------------------------------------------------------------------------


class Analyzer:
    """消息分析器 (双层: importance 过滤 + LLM 语义判断)。"""

    def __init__(
        self,
        llm_config: LLMConfig,
        *,
        provider: LLMProviderBase | None = None,
        chat_threshold: float = 10.0,
        msg_threshold: float = 25.0,
        language: str = "zh-CN",
    ) -> None:
        self.llm_config = llm_config
        self.provider = provider or create_provider(llm_config)
        self.chat_threshold = chat_threshold
        self.msg_threshold = msg_threshold
        self.language = language
        self._consecutive_failures = 0
        self._FAILURE_THRESHOLD = 3

    def is_llm_enabled(self) -> bool:
        """LLM 是否可用 (provider 配置且可达)。"""
        if self._consecutive_failures >= self._FAILURE_THRESHOLD:
            return False
        return self.provider.is_available()

    def analyze(
        self,
        windows: Sequence[ChatWindow],
        repo: Repository,
        self_username: str = "",
    ) -> AnalysisResult:
        """分析一批会话窗口, 提取待办与文件。

        Args:
            windows: 会话窗口列表。
            repo: 持久层 (用于查反馈规则/会话权重)。
            self_username: 当前用户 wxid (用于 @我 判断)。

        Returns:
            :class:`AnalysisResult`。
        """
        result = AnalysisResult()
        llm_enabled = self.is_llm_enabled()
        result.llm_enabled = llm_enabled

        for win in windows:
            if not win.messages:
                continue

            # 1. 会话权重过滤
            should, chat_weight = should_analyze_chat(
                win.chat_id, win.is_group, repo, self.chat_threshold
            )
            if not should:
                result.chats_skipped += 1
                log.debug("跳过低权重会话 %s (权重=%.0f)", win.chat_display[:12], chat_weight)
                continue

            result.chats_analyzed += 1

            # 2. importance 消息过滤
            filtered = filter_messages(
                messages=win.messages,
                is_group=win.is_group,
                self_username=self_username,
                chat_weight=chat_weight,
                repo=repo,
                source_wxid=win.chat_id,
                msg_threshold=self.msg_threshold,
            )

            # 3. 提取文件 (规则, 不需 LLM)
            for fc in self._extract_files(win):
                result.files.append(fc)

            if not filtered:
                continue

            log.info(
                "会话 %s: %d/%d 消息通过过滤 (权重=%.0f)",
                win.chat_display[:16],
                len(filtered),
                len(win.messages),
                chat_weight,
            )

            # 4. LLM 提取待办
            if llm_enabled:
                todos = self._llm_extract_todos(win, filtered)
                result.todos.extend(todos)

        log.info(
            "分析完成: %d会话分析, %d跳过, +%d待办 +%d文件 (LLM=%s)",
            result.chats_analyzed,
            result.chats_skipped,
            len(result.todos),
            len(result.files),
            "on" if llm_enabled else "off",
        )
        return result

    def _extract_files(self, win: ChatWindow) -> list[FileCandidate]:
        """提取文件消息 (规则, 发送者非自己)。"""
        files: list[FileCandidate] = []
        for m in win.messages:
            if m.file_name and m.sender_display != "me":
                files.append(
                    FileCandidate(
                        file_name=m.file_name,
                        file_size=m.file_size,
                        sender=m.sender_display,
                        source_chat=win.chat_display,
                        source_wxid=win.chat_id,
                        source_msg_ts=m.timestamp,
                    )
                )
        return files

    def _llm_extract_todos(
        self,
        win: ChatWindow,
        filtered: list[tuple[RawMessage, float]],
    ) -> list[TodoCandidate]:
        """用 LLM 从过滤后的消息提取待办。"""
        # 构造仅含过滤后消息的临时窗口
        temp_win = ChatWindow(
            chat_id=win.chat_id,
            chat_display=win.chat_display,
            is_group=win.is_group,
            messages=[m for m, _ in filtered],
        )
        user_prompt = build_user_prompt(temp_win)

        try:
            from silo.llm.prompts import get_system_prompt

            response = self.provider.chat(
                messages=[
                    ChatMessage(role="system", content=get_system_prompt(self.language)),
                    ChatMessage(role="user", content=user_prompt),
                ],
                temperature=self.llm_config.temperature,
                max_tokens=600,
                timeout=self.llm_config.timeout_seconds,
            )
            self._consecutive_failures = 0
        except CloudNotConfirmedError:
            raise
        except Exception as e:
            # R2: 不仅是 LLMError, 任何 provider 异常都降级 (mock/test/未分类的 SDK 错误)
            # 而不是让单个会话的失败拖垮整个 analyze 批次
            from silo.llm.errors import classify_exception

            classified = (
                e
                if isinstance(e, LLMError)
                else classify_exception(e, provider=self.llm_config.provider.value)
            )
            log.warning("LLM 分析 %s 失败 (%s): %s", win.chat_display, type(classified).__name__, e)
            self._consecutive_failures += 1
            return []

        # 解析 JSON
        llm_result = parse_llm_json(response.content)
        candidates_raw = extract_todo_candidates(llm_result)

        # 转为 TodoCandidate
        latest_ts = max((m.timestamp for m, _ in filtered), default=0)
        out: list[TodoCandidate] = []
        for c in candidates_raw:
            out.append(
                TodoCandidate(
                    title=c["title"],
                    detail=c["detail"],
                    source_chat=win.chat_display,
                    source_wxid=win.chat_id,
                    source_msg_ts=latest_ts,
                    priority=c["priority"],
                    due_hint=c["due_hint"],
                )
            )
        return out

    def reset_failure_counter(self) -> None:
        """重置连续失败计数 (健康恢复后调用)。"""
        self._consecutive_failures = 0


# ---------------------------------------------------------------------------
# 持久化辅助
# ---------------------------------------------------------------------------


def persist_analysis_result(result: AnalysisResult, repo: Repository) -> tuple[int, int]:
    """把分析结果写入 :class:`Repository`。

    Args:
        result: :meth:`Analyzer.analyze` 的输出。
        repo: 持久层。

    Returns:
        ``(todos_added, files_added)`` 新增数量 (去重后)。
    """
    from silo.core.models import Priority

    todos_added = 0
    for tc in result.todos:
        if repo.add_todo(
            fingerprint=tc.fingerprint,
            title=tc.title,
            detail=tc.detail,
            source_chat=tc.source_chat,
            source_wxid=tc.source_wxid,
            source_msg_ts=tc.source_msg_ts,
            priority=Priority(tc.priority),
            due_hint=tc.due_hint,
        ):
            todos_added += 1

    files_added = 0
    for fc in result.files:
        if repo.add_pending_file(
            fingerprint=fc.fingerprint,
            file_name=fc.file_name,
            file_size=fc.file_size,
            sender=fc.sender,
            source_chat=fc.source_chat,
            source_wxid=fc.source_wxid,
            source_msg_ts=fc.source_msg_ts,
        ):
            files_added += 1

    return todos_added, files_added


__all__ = [
    "AnalysisResult",
    "Analyzer",
    "FileCandidate",
    "TodoCandidate",
    "persist_analysis_result",
]
