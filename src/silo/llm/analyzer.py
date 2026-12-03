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
import re
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field

from silo.core.config import LLMConfig
from silo.core.importance import filter_messages, should_analyze_chat
from silo.core.repository import Repository
from silo.core.scoring_config import ScoringConfig
from silo.datasources.base import ChatWindow, RawMessage

# 规则兜底层 (纯正则 + 纯函数) 已拆到 analyzer_rules.py, 这里保留私有别名
# 保证 analyzer 内部引用 (_FALLBACK_* 等) 不变, 零行为改动。
from silo.llm.analyzer_rules import (  # noqa: F401 (re-export for backward compat)
    AT_ME_RE as _AT_ME_RE,
)
from silo.llm.prompts import (
    build_batch_user_prompt,
    build_user_prompt,
    extract_todo_candidates,
    get_system_prompt,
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
    source_sender: str = ""
    source_sender_id: str = ""
    extracted_from_msg_fp: str = ""
    source_msg_ts: int = 0
    priority: int = 3  # 1 高 / 2 中 / 3 低
    due_hint: str = ""
    due_at: float | None = None  # 解析后的截止时间戳 (None=无法解析)
    confidence: float = 1.0
    fingerprint: str = ""

    def __post_init__(self) -> None:
        try:
            self.confidence = max(0.0, min(1.0, float(self.confidence)))
        except (TypeError, ValueError):
            self.confidence = 1.0
        if not self.fingerprint:
            # v4: fingerprint 基于归一化 title (同义标题去重生效)
            from silo.llm.title_norm import title_fingerprint

            canon_title = title_fingerprint(self.title)
            self.fingerprint = _make_fingerprint(self.source_wxid, canon_title, self.due_hint)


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

    text = re.sub(r"\s+", "", text.lower().strip())
    punct = "，。！？、；：''（）()【】[]{}.,!?;:'\"`~@#"
    return "".join(c for c in text if c not in punct)


def _tokenize_for_match(text: str) -> set[str]:
    """中英文混合粗分词, 用于把待办候选归因到原消息。"""

    normalized = _normalize(text)
    if not normalized:
        return set()
    english = set(re.findall(r"[a-z0-9]{2,}", normalized))
    chinese_chars = re.findall(r"[\u4e00-\u9fff]", normalized)
    chinese: set[str] = set()
    for n in (2, 3, 4):
        for i in range(len(chinese_chars) - n + 1):
            chinese.add("".join(chinese_chars[i : i + n]))
    return english | chinese


def _is_self_sender(msg: RawMessage, self_username: str = "") -> bool:
    """判断消息是否由当前用户发送。"""
    sender_id = (msg.sender_id or "").strip().lower()
    sender_display = (msg.sender_display or "").strip().lower()
    if self_username and sender_id == self_username.strip().lower():
        return True
    return sender_id in {"me", "self"} or sender_display in {"me", "self", "我", "自己"}


def _candidate_str(candidate: dict[str, object], key: str) -> str:
    """安全读取 LLM 候选字段为字符串。"""
    return str(candidate.get(key, "") or "")


def _candidate_int(candidate: dict[str, object], key: str, default: int) -> int:
    """安全读取 LLM 候选字段为整数。"""
    raw = candidate.get(key, default)
    try:
        return int(raw) if isinstance(raw, int | float | str) else default
    except (TypeError, ValueError):
        return default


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
        # P1-4: 并发 LLM 调用时保护 _consecutive_failures 的读-改-写竞态。
        self._failure_lock = threading.Lock()

    def is_llm_enabled(self) -> bool:
        """LLM 是否可用 (provider 配置且可达)。"""
        with self._failure_lock:
            failures = self._consecutive_failures
        if failures >= self._FAILURE_THRESHOLD:
            return False
        return self.provider.is_available()

    def analyze(
        self,
        windows: Sequence[ChatWindow],
        repo: Repository,
        self_username: str = "",
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> AnalysisResult:
        """分析一批会话窗口, 提取待办与文件。

        Args:
            windows: 会话窗口列表。
            repo: 持久层 (用于查反馈规则/会话权重)。
            self_username: 当前用户 wxid (用于 @我 判断)。
            progress: 可选进度回调 ``(done, total)``，total 为本次需要做
                的 LLM 批次数。UI 可据此显示"分析中 3/5"。

        Returns:
            :class:`AnalysisResult`。
        """
        result = AnalysisResult()
        llm_enabled = self.is_llm_enabled()
        result.llm_enabled = llm_enabled

        # 第一遍: 过滤 + 文件提取, 收集需要 LLM 分析的会话
        # (win, filtered_pairs, chat_weight)
        to_analyze: list[tuple[ChatWindow, list[tuple[RawMessage, float]], float]] = []
        for win in windows:
            if not win.messages:
                continue

            should, chat_weight = should_analyze_chat(
                win.chat_id, win.is_group, repo, self.chat_threshold
            )
            if not should:
                result.chats_skipped += 1
                log.debug("跳过低权重会话 %s (权重=%.0f)", win.chat_display[:12], chat_weight)
                continue

            result.chats_analyzed += 1

            filtered = filter_messages(
                messages=win.messages,
                is_group=win.is_group,
                self_username=self_username,
                chat_weight=chat_weight,
                repo=repo,
                source_wxid=win.chat_id,
                msg_threshold=self.msg_threshold,
                config=self._scoring_config(),
            )

            for fc in self._extract_files(win, self_username=self_username):
                result.files.append(fc)

            if not filtered:
                continue

            # 跳过已分析过的消息 (避免全量回看时重复 LLM 调用)。
            # filter_unseen 返回"未分析过"的指纹, 只保留这些消息。
            all_fps = [m.fingerprint for m, _ in filtered if m.fingerprint]
            if all_fps:
                try:
                    unseen = set(repo.filter_unseen(all_fps))
                except Exception:
                    log.debug("filter_unseen 失败, 当作全未分析", exc_info=True)
                    unseen = set(all_fps)
                filtered = [
                    (m, s) for (m, s) in filtered if not m.fingerprint or m.fingerprint in unseen
                ]

            if not filtered:
                log.debug("会话 %s 过滤后消息均已分析过, 跳过 LLM", win.chat_display[:16])
                continue

            log.info(
                "会话 %s: %d 待分析消息 (权重=%.0f)",
                win.chat_display[:16],
                len(filtered),
                chat_weight,
            )
            to_analyze.append((win, filtered, chat_weight))

        # 第二遍: LLM 提取待办 (批量合并, 减调用次数)
        if llm_enabled and to_analyze:
            for todos in self._llm_extract_all(to_analyze, progress, self_username=self_username):
                result.todos.extend(todos)

            # 标记本轮所有喂给 LLM 的消息为已分析 (下次不再重复分析)
            seen_fps: list[str] = []
            for _win, filtered_pairs, _w in to_analyze:
                for m, _ in filtered_pairs:
                    if m.fingerprint:
                        seen_fps.append(m.fingerprint)
            if seen_fps:
                try:
                    repo.mark_seen(seen_fps)
                except Exception:
                    log.debug("mark_seen 失败 (非致命)", exc_info=True)
        elif to_analyze:
            for win, filtered_pairs, _weight in to_analyze:
                result.todos.extend(
                    self._rule_extract_todos(
                        win,
                        filtered_pairs,
                        self_username=self_username,
                    )
                )
        elif not llm_enabled:
            # LLM 关闭且无"高重要性"会话通过过滤时, 规则兜底仍要扫描所有窗口的
            # 全部消息 — 否则简短但明确的请求 (如 "@我 周末记得回来吃饭") 会因
            # 重要性评分不足被丢弃, 导致漏提。规则评估很轻量, 不需要重要性预过滤。
            for win in windows:
                if not win.messages:
                    continue
                all_pairs = [(m, 50.0) for m in win.messages]
                result.todos.extend(
                    self._rule_extract_todos(win, all_pairs, self_username=self_username)
                )

        log.info(
            "分析完成: %d会话分析, %d跳过, +%d待办 +%d文件 (LLM=%s)",
            result.chats_analyzed,
            result.chats_skipped,
            len(result.todos),
            len(result.files),
            "on" if llm_enabled else "off",
        )
        return result

    def _scoring_config(self) -> ScoringConfig:
        """按当前语言构造评分配置。"""
        return ScoringConfig.for_language(self.language)

    def _extract_files(self, win: ChatWindow, *, self_username: str = "") -> list[FileCandidate]:
        """提取文件消息 (规则, 发送者非自己)。"""
        files: list[FileCandidate] = []
        for m in win.messages:
            if m.file_name and not _is_self_sender(m, self_username):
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

    def _rule_extract_todos(
        self,
        win: ChatWindow,
        filtered: list[tuple[RawMessage, float]],
        *,
        self_username: str = "",
    ) -> list[TodoCandidate]:
        """LLM 不可用时的保守待办兜底。

        只有同时出现动作词与时间/截止信号时才生成候选, 避免把闲聊当待办。
        """
        out: list[TodoCandidate] = []
        seen_titles: set[str] = set()
        for msg, score in filtered:
            if _is_self_sender(msg, self_username):
                continue
            text = (msg.text or msg.raw_content or "").strip()
            if not self._looks_like_rule_todo(text, is_group=win.is_group):
                continue
            title = self._fallback_title(text)
            if not title or title in seen_titles:
                continue
            due_hint = self._fallback_due_hint(text)
            seen_titles.add(title)
            out.append(
                TodoCandidate(
                    title=title,
                    detail=text if text != title else "",
                    source_chat=win.chat_display,
                    source_wxid=win.chat_id,
                    source_sender=msg.sender_display,
                    source_sender_id=msg.sender_id,
                    extracted_from_msg_fp=msg.fingerprint,
                    source_msg_ts=msg.timestamp,
                    priority=self._fallback_priority(score, due_hint, text=text),
                    due_hint=due_hint,
                    due_at=self._fallback_due_at(text, due_hint),
                    confidence=max(0.45, min(0.78, score / 100.0 * 0.8)),
                )
            )
        return out

    @staticmethod
    def _looks_like_rule_todo(text: str, *, is_group: bool = False) -> bool:
        # 委托到 analyzer_rules (逻辑唯一真相源, 便于单独测试)
        from silo.llm.analyzer_rules import looks_like_rule_todo

        return looks_like_rule_todo(text, is_group=is_group)

    @staticmethod
    def _fallback_priority(score: float, due_hint: str, *, text: str = "") -> int:
        from silo.llm.analyzer_rules import fallback_priority

        return fallback_priority(score, due_hint, text=text)

    @staticmethod
    def _fallback_due_hint(text: str) -> str:
        from silo.llm.analyzer_rules import fallback_due_hint

        return fallback_due_hint(text)

    @staticmethod
    def _fallback_due_at(text: str, due_hint: str = "") -> float | None:
        """解析 due_hint/text 为 due_at 时间戳 (规则层用)。"""
        from silo.llm.analyzer_rules import fallback_due_at

        return fallback_due_at(text, due_hint)

    # ---- v4: LLM 层归一化/解析/门禁 ----

    @staticmethod
    def _canonicalize_llm_title(raw: str) -> str:
        """LLM title 过归一化 (去客套 + 抽核心动作 + 截断)。

        归一化后更短、更聚焦, 也让 fingerprint 跨同义标题稳定。
        """
        from silo.llm.title_norm import canonicalize_title

        canon = canonicalize_title(raw)
        return canon or raw

    @staticmethod
    def _parse_llm_due_at(due_hint: str) -> float | None:
        """把 LLM 输出的 due_hint 字符串解析为 due_at 时间戳。

        解析失败返回 None, 调用方/UI 回退显示原始 due_hint 字符串。
        """
        from silo.llm.due_parser import parse_due_hint

        if not due_hint:
            return None
        due_at, _ = parse_due_hint(due_hint)
        return due_at

    @staticmethod
    def _mark_low_confidence(detail: str, confidence: float) -> str:
        """低置信度 (< 0.5) 待办在 detail 加 [存疑] 前缀, UI 可识别并折叠。

        不改 title (保持可读); 用 detail 前缀作门禁信号, 让 UI 层决定
        是否折叠到 "存疑" 区, 而非在 analyzer 层删除 (用户可能想看到)。
        """
        if confidence < 0.5 and "[存疑]" not in detail:
            return f"[存疑] {detail}" if detail else "[存疑]"
        return detail

    @staticmethod
    def _fallback_title(text: str) -> str:
        from silo.llm.analyzer_rules import fallback_title

        return fallback_title(text)

    # 提取任务用低温: 待办提取是结构化判断, 不是创作, 低温提升一致性与准确度
    # (实测 config 默认 0.3 下两次同样输入提取数量/内容差异很大)。
    EXTRACT_TEMPERATURE = 0.1

    # 批量 LLM 调用的参数: 大群单独跑, 小会话合并。
    # 实测本地 ollama qwen2.5:7b 单次调用 ~12s, 减调用次数是降延迟的关键。
    # 但批次过大会让 7b 模型注意力分散、漏提待办, 因此在速度与准确度间取平衡。
    _BIG_CHAT_FILTERED_THRESHOLD = 50  # 过滤后消息数超过此值才单独一次调用
    _BATCH_MSG_BUDGET = 70  # 一个合并批次最多塞多少条过滤消息
    _BATCH_MAX_CHATS = 6  # 一个合并批次最多合并几个会话
    # P1-4: 大群/批次 LLM 调用并发上限。本地 ollama 单机推理串行, 过高并发只增
    # 内存不增速; 云端 API 可真并发。4 兼顾两者。
    _LLM_MAX_CONCURRENCY = 4

    def _llm_extract_all(
        self,
        to_analyze: list[tuple[ChatWindow, list[tuple[RawMessage, float]], float]],
        progress: Callable[[int, int], None] | None,
        *,
        self_username: str = "",
    ) -> list[list[TodoCandidate]]:
        """把待分析会话分批, 减少总 LLM 调用次数。

        - 过滤消息多的"大群"单独一次调用 (内容长, 合并易超 token)。
        - 其余小会话按消息预算打包成批次合并调用。

        Yields:
            每批/每次调用产出的 ``list[TodoCandidate]``。
        """
        # 按过滤后消息数降序
        ordered = sorted(to_analyze, key=lambda x: -len(x[1]))

        # 1. 大群: 单独调用
        big: list[tuple[ChatWindow, list[tuple[RawMessage, float]], float]] = []
        small: list[tuple[ChatWindow, list[tuple[RawMessage, float]], float]] = []
        for win, filtered, weight in ordered:
            if len(filtered) >= self._BIG_CHAT_FILTERED_THRESHOLD:
                big.append((win, filtered, weight))
            else:
                small.append((win, filtered, weight))

        # 2. 小会话打包成批次
        batches: list[list[tuple[ChatWindow, list[tuple[RawMessage, float]]]]] = []
        cur_batch: list[tuple[ChatWindow, list[tuple[RawMessage, float]]]] = []
        cur_msgs = 0
        for win, filtered, _weight in small:
            n = len(filtered)
            # 当前批次已满: 收尾开新批
            if cur_batch and (
                cur_msgs + n > self._BATCH_MSG_BUDGET or len(cur_batch) >= self._BATCH_MAX_CHATS
            ):
                batches.append(cur_batch)
                cur_batch = []
                cur_msgs = 0
            cur_batch.append((win, filtered))
            cur_msgs += n
        if cur_batch:
            batches.append(cur_batch)

        total_calls = len(big) + len(batches)
        log.info(
            "LLM 调用计划: %d 大群(单独) + %d 批次(合并 %d 小会话) = %d 次调用",
            len(big),
            len(batches),
            len(small),
            total_calls,
        )

        # P1-4: 大群单独调用 + 批次合并调用都是独立 LLM 请求 (I/O bound),
        # 用线程池并发执行把 N 次串行调用 (N×单次延迟) 压到 ~单次延迟。
        # 失败计数 (_consecutive_failures) 由 _failure_lock 保护; 熔断 (is_llm_enabled)
        # 在每个单元内重新评估; CloudNotConfirmedError (配置错误) 向上传播终止整批。

        def _big_unit(
            win: ChatWindow, filtered: list[tuple[RawMessage, float]]
        ) -> Callable[[], list[TodoCandidate]]:
            def _run() -> list[TodoCandidate]:
                if not self.is_llm_enabled():
                    return self._rule_extract_todos(win, filtered, self_username=self_username)
                return self._llm_extract_todos(win, filtered, self_username=self_username)

            return _run

        def _batch_unit(
            batch: list[tuple[ChatWindow, list[tuple[RawMessage, float]]]],
        ) -> Callable[[], list[TodoCandidate]]:
            def _run() -> list[TodoCandidate]:
                if not self.is_llm_enabled():
                    return [
                        todo
                        for win, filtered in batch
                        for todo in self._rule_extract_todos(win, filtered, self_username=self_username)
                    ]
                return self._llm_extract_todos_batch(batch, self_username=self_username)

            return _run

        units: list[Callable[[], list[TodoCandidate]]] = [
            _big_unit(win, filtered) for win, filtered, _weight in big
        ]
        units.extend(_batch_unit(b) for b in batches)

        all_results: list[list[TodoCandidate]] = []
        progress_lock = threading.Lock()
        done_counter = 0

        # 单元无需线程池开销, 也便于测试确定性
        if total_calls <= 1:
            for thunk in units:
                todos = thunk()
                all_results.append(todos)
                with progress_lock:
                    done_counter += 1
                    cur_done = done_counter
                if progress:
                    self._safe_progress(progress, cur_done, total_calls)
            return all_results

        max_workers = min(self._LLM_MAX_CONCURRENCY, total_calls)
        with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="silo-llm") as pool:
            future_list = [pool.submit(thunk) for thunk in units]
            for fut in as_completed(future_list):
                # CloudNotConfirmedError 在此抛出 → 终止整批并向上传播 (保持原语义)。
                todos = fut.result()
                all_results.append(todos)
                with progress_lock:
                    done_counter += 1
                    cur_done = done_counter
                if progress:
                    self._safe_progress(progress, cur_done, total_calls)
        return all_results

    @staticmethod
    def _safe_progress(
        progress: Callable[[int, int], None],
        done: int,
        total: int,
    ) -> None:
        """安全调用进度回调, 不让回调异常拖垮分析。"""
        try:
            progress(done, total)
        except Exception:
            log.debug("进度回调异常 (忽略)", exc_info=True)

    def _llm_extract_todos_batch(
        self,
        batch: list[tuple[ChatWindow, list[tuple[RawMessage, float]]]],
        *,
        self_username: str = "",
    ) -> list[TodoCandidate]:
        """用一次 LLM 调用分析多个小会话 (合并 prompt)。

        Args:
            batch: ``[(win, filtered_pairs), ...]``, 顺序即批次内编号。
        """
        temp_wins = [
            ChatWindow(
                chat_id=win.chat_id,
                chat_display=win.chat_display,
                is_group=win.is_group,
                messages=[m for m, _ in filtered],
            )
            for win, filtered in batch
        ]
        user_prompt = build_batch_user_prompt(temp_wins, language=self.language)

        try:
            response = self.provider.chat(
                messages=[
                    ChatMessage(role="system", content=get_system_prompt(self.language)),
                    ChatMessage(role="user", content=user_prompt),
                ],
                temperature=self.EXTRACT_TEMPERATURE,
                max_tokens=800,
                timeout=self.llm_config.timeout_seconds,
            )
            with self._failure_lock:
                self._consecutive_failures = 0
        except CloudNotConfirmedError:
            raise
        except Exception as e:
            from silo.llm.errors import classify_exception

            classified = (
                e
                if isinstance(e, LLMError)
                else classify_exception(e, provider=self.llm_config.provider.value)
            )
            chats = "/".join(w.chat_display[:12] for w, _ in batch)
            log.warning("LLM 批量分析 [%s] 失败 (%s): %s", chats, type(classified).__name__, e)
            with self._failure_lock:
                self._consecutive_failures += 1
            return [
                todo
                for win, filtered in batch
                for todo in self._rule_extract_todos(
                    win,
                    filtered,
                    self_username=self_username,
                )
            ]

        llm_result = parse_llm_json(response.content)
        candidates_raw = extract_todo_candidates(llm_result)

        # 用 source 编号把 todo 归属回原会话; 缺失/非法则按最佳匹配兜底
        out: list[TodoCandidate] = []
        for c in candidates_raw:
            src = c.get("source")
            win, filtered = self._resolve_source(src, batch, candidate=c)
            if win is None:
                continue
            trigger_msg, trigger_score = self._pick_trigger_message(c, filtered)
            latest_ts = (
                trigger_msg.timestamp
                if trigger_msg
                else max((m.timestamp for m, _ in filtered), default=0)
            )
            # v4: LLM title 过归一化 (去客套 + 抽核心动作)
            raw_title = _candidate_str(c, "title")
            canon_title = self._canonicalize_llm_title(raw_title)
            # v4: due_hint 解析为 due_at
            raw_due_hint = _candidate_str(c, "due_hint")
            due_at = self._parse_llm_due_at(raw_due_hint)
            # v4: confidence 门禁 — 低置信度在 detail 加 [存疑] 前缀
            conf = self._candidate_confidence(c, trigger_score)
            detail = self._mark_low_confidence(_candidate_str(c, "detail"), conf)
            out.append(
                TodoCandidate(
                    title=canon_title,
                    detail=detail,
                    source_chat=win.chat_display,
                    source_wxid=win.chat_id,
                    source_sender=trigger_msg.sender_display if trigger_msg else "",
                    source_sender_id=trigger_msg.sender_id if trigger_msg else "",
                    extracted_from_msg_fp=trigger_msg.fingerprint if trigger_msg else "",
                    source_msg_ts=latest_ts,
                    priority=_candidate_int(c, "priority", 3),
                    due_hint=raw_due_hint,
                    due_at=due_at,
                    confidence=conf,
                )
            )
        return out

    @staticmethod
    def _resolve_source(
        src: object,
        batch: list[tuple[ChatWindow, list[tuple[RawMessage, float]]]],
        *,
        candidate: dict[str, object] | None = None,
    ) -> tuple[ChatWindow | None, list[tuple[RawMessage, float]]]:
        """把 LLM 输出的 source 编号解析回批次里的会话。

        缺失或越界时用候选标题/细节在所有批次消息里找最佳证据, 避免
        批量模式下把待办错误归到第一个会话。
        """
        try:
            idx = int(src) - 1 if isinstance(src, int | float | str) and src != "" else -1
        except (TypeError, ValueError):
            idx = -1
        if 0 <= idx < len(batch):
            win, filtered = batch[idx]
            return win, filtered
        if candidate:
            best_win: ChatWindow | None = None
            best_filtered: list[tuple[RawMessage, float]] = []
            best_rank = (-1.0, -1.0, -1)
            query = " ".join(
                str(candidate.get(k, "") or "") for k in ("title", "detail", "due_hint")
            )
            query_tokens = _tokenize_for_match(query)
            for win, filtered in batch:
                for msg, score in filtered:
                    text = " ".join(p for p in (msg.text, msg.raw_content, msg.file_name) if p)
                    msg_tokens = _tokenize_for_match(text)
                    overlap = (
                        len(query_tokens & msg_tokens) / max(1, len(query_tokens))
                        if query_tokens
                        else 0.0
                    )
                    rank = (overlap, score, msg.timestamp)
                    if rank > best_rank:
                        best_win = win
                        best_filtered = filtered
                        best_rank = rank
            if best_win is not None and best_rank[0] > 0:
                return best_win, best_filtered
        if batch:
            win, filtered = batch[0]
            return win, filtered
        return None, []

    def _llm_extract_todos(
        self,
        win: ChatWindow,
        filtered: list[tuple[RawMessage, float]],
        *,
        self_username: str = "",
    ) -> list[TodoCandidate]:
        """用 LLM 从过滤后的消息提取待办。"""
        # 构造仅含过滤后消息的临时窗口
        temp_win = ChatWindow(
            chat_id=win.chat_id,
            chat_display=win.chat_display,
            is_group=win.is_group,
            messages=[m for m, _ in filtered],
        )
        user_prompt = build_user_prompt(temp_win, language=self.language)

        try:
            response = self.provider.chat(
                messages=[
                    ChatMessage(role="system", content=get_system_prompt(self.language)),
                    ChatMessage(role="user", content=user_prompt),
                ],
                temperature=self.EXTRACT_TEMPERATURE,
                max_tokens=600,
                timeout=self.llm_config.timeout_seconds,
            )
            with self._failure_lock:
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
            with self._failure_lock:
                self._consecutive_failures += 1
            return self._rule_extract_todos(
                win,
                filtered,
                self_username=self_username,
            )

        # 解析 JSON
        llm_result = parse_llm_json(response.content)
        candidates_raw = extract_todo_candidates(llm_result)

        # 转为 TodoCandidate
        out: list[TodoCandidate] = []
        for c in candidates_raw:
            trigger_msg, trigger_score = self._pick_trigger_message(c, filtered)
            latest_ts = (
                trigger_msg.timestamp
                if trigger_msg
                else max((m.timestamp for m, _ in filtered), default=0)
            )
            out.append(
                TodoCandidate(
                    title=_candidate_str(c, "title"),
                    detail=_candidate_str(c, "detail"),
                    source_chat=win.chat_display,
                    source_wxid=win.chat_id,
                    source_sender=trigger_msg.sender_display if trigger_msg else "",
                    source_sender_id=trigger_msg.sender_id if trigger_msg else "",
                    extracted_from_msg_fp=trigger_msg.fingerprint if trigger_msg else "",
                    source_msg_ts=latest_ts,
                    priority=_candidate_int(c, "priority", 3),
                    due_hint=_candidate_str(c, "due_hint"),
                    confidence=self._candidate_confidence(c, trigger_score),
                )
            )
        return out

    @staticmethod
    def _pick_trigger_message(
        candidate: dict[str, object],
        filtered: list[tuple[RawMessage, float]],
    ) -> tuple[RawMessage | None, float]:
        """把 LLM 待办候选归因到最可能触发它的原消息。"""
        if not filtered:
            return None, 0.0

        query = " ".join(str(candidate.get(k, "") or "") for k in ("title", "detail", "due_hint"))
        query_tokens = _tokenize_for_match(query)

        best_msg, best_score = filtered[0]
        best_rank = (-1.0, best_score, best_msg.timestamp)
        for msg, score in filtered:
            text = " ".join(p for p in (msg.text, msg.raw_content, msg.file_name) if p)
            msg_tokens = _tokenize_for_match(text)
            overlap = (
                len(query_tokens & msg_tokens) / max(1, len(query_tokens)) if query_tokens else 0.0
            )
            rank = (overlap, score, msg.timestamp)
            if rank > best_rank:
                best_msg = msg
                best_score = score
                best_rank = rank
        return best_msg, best_score

    @staticmethod
    def _candidate_confidence(candidate: dict[str, object], trigger_score: float) -> float:
        """融合 LLM 自报置信度与规则评分, 生成 0-1 置信度。"""
        raw = candidate.get("confidence")
        try:
            llm_conf = float(raw) if isinstance(raw, int | float | str) else 0.0
        except (TypeError, ValueError):
            llm_conf = 0.0
        if llm_conf > 1:
            llm_conf /= 100.0
        rule_conf = max(0.0, min(1.0, trigger_score / 100.0))
        if llm_conf <= 0:
            return max(0.45, min(0.95, rule_conf))
        return max(0.0, min(1.0, llm_conf * 0.65 + rule_conf * 0.35))

    def reset_failure_counter(self) -> None:
        """重置连续失败计数 (健康恢复后调用)。"""
        with self._failure_lock:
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
            source_sender=tc.source_sender,
            source_sender_id=tc.source_sender_id,
            extracted_from_msg_fp=tc.extracted_from_msg_fp,
            source_msg_ts=tc.source_msg_ts,
            priority=Priority(tc.priority),
            due_hint=tc.due_hint,
            confidence=tc.confidence,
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
