"""AI Agent 引擎: 多轮 tool-use 循环。

用户用自然语言提问, agent 自主决定调用搜索工具, 基于检索结果用 LLM 总结回答。

针对本地小模型 (qwen2.5:7b) 的优化:
- 检测重复 tool 调用 (相同 name+args), 强制切换到"回答模式"
- 回答模式: 把所有已收集结果 + "请基于以上结果回答" 喂给 LLM, 不带 tools
- 这样即使模型 tool-use 能力弱, 也能保证产出答案
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from silo.agent.prompts import TOOLS_SCHEMA, get_agent_system_prompt
from silo.agent.tools import (
    ToolResult,
    get_message_context,
    list_todos,
    search_files,
    search_messages,
)
from silo.llm.provider import ChatMessage, LLMProviderBase

log = logging.getLogger(__name__)

MessageDict = dict[str, Any]
ToolCall = dict[str, Any]

_MAX_ROUNDS = 5
_TOOL_RESULT_TRUNCATE = 4000
_RESPONSE_MAX_TOKENS = 1000

# tool 名 -> 用户可见的进度文案 (让 "思考中" 气泡随检索动作变化)
_TOOL_PROGRESS_LABEL = {
    "search_messages": "正在搜索消息",
    "search_files": "正在查找文件",
    "list_todos": "正在查询待办",
    "get_message_context": "正在读取上下文",
}
_FORCE_ANSWER_PROMPT = (
    "你已经获取了以上搜索结果。现在请直接回答用户的问题,不要再调用工具。"
    "基于搜索结果给出准确、有条理的中文回答,引用消息来源。"
    "如果结果为空或无关,如实说明。"
)

# 统一来源卡片字段 (无论哪个工具, UI 都用这些字段渲染):
#   chat        -> 会话/群名 (来源)
#   sender      -> 发送者 (消息/文件)
#   title       -> 标题 (待办 title / 文件名)
#   time        -> 时间
#   kind        -> "message" / "file" / "todo" (UI 图标用)
#   snippet     -> 摘要正文
#   fingerprint -> 去重键


def _normalize_source(tool_name: str, item: ToolResult) -> dict[str, Any] | None:
    """把单个工具结果 dict 归一化为 {fingerprint, data}。

    返回 None 表示该 item 不应作为来源 (如纯错误/状态项)。
    """
    # 兼容各工具的历史字段名
    chat = item.get("chat") or item.get("source_chat") or ""
    sender = item.get("sender") or ""
    title = item.get("title") or item.get("name") or ""
    t = item.get("time") or ""
    snippet = (item.get("text") or item.get("detail") or "").strip()

    if tool_name == "list_todos":
        kind = "todo"
        label = title or "待办"
        fp = f"todo:{title}:{t}:{chat}"
    elif tool_name == "search_files":
        kind = "file"
        label = title or chat or "文件"
        fp = f"file:{title}:{chat}:{sender}:{t}"
    else:  # search_messages / get_message_context
        kind = "message"
        label = chat or sender or "消息"
        # 来源卡片按会话聚合: 同一 chat 只算一个来源 (避免某群 50 条消息
        # 全进 sources, UI 刷出一长串重复群名)。保留最近一条的 snippet/t 供查看。
        fp = f"msg:{chat}"

    if not (label or snippet):
        return None

    data = {
        "chat": chat,  # UI 向后兼容
        "source_chat": chat,
        "sender": sender,
        "title": title,
        "time": t,
        "kind": kind,
        "snippet": snippet[:200],
        "label": label,
    }
    return {"fingerprint": fp, "data": data}


def _coerce_tool_arguments(value: object) -> dict[str, Any]:
    """把 provider/mock 返回的 tool arguments 统一成 dict。"""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return {}
        return parsed if isinstance(parsed, dict) else {}
    return {}


@dataclass(slots=True)
class AgentResponse:
    """Agent 运行结果。"""

    answer: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    tool_calls_made: int = 0
    rounds: int = 0
    error: str = ""


class AgentEngine:
    """多轮 tool-use agent 引擎。"""

    def __init__(
        self,
        provider: LLMProviderBase,
        *,
        repo: Any = None,
        data_sources: list[Any] | None = None,
        language: str = "zh-CN",
    ) -> None:
        self.provider = provider
        self.repo = repo
        self.data_sources = data_sources or []
        self.language = language

        self._tools: dict[str, Callable[..., list[ToolResult]]] = {
            "search_messages": self._exec_search_messages,
            "search_files": self._exec_search_files,
            "list_todos": self._exec_list_todos,
            "get_message_context": self._exec_get_context,
        }

    def run(
        self,
        question: str,
        history: list[MessageDict] | None = None,
        *,
        progress: Callable[[str], None] | None = None,
        on_chunk: Callable[[str], None] | None = None,
        on_tool_call: Callable[[str, dict[str, Any], list[dict[str, Any]]], None] | None = None,
    ) -> AgentResponse:
        """执行 agent 循环。

        Args:
            question: 用户问题。
            history: 多轮对话历史。
            progress: 可选进度回调, 接收阶段描述字符串 (如 "正在搜索消息…")。
                UI 可据此实时更新"思考中"气泡, 避免用户干等无反馈。
            on_chunk: Phase 4 Task 20: 最终答案文本的流式回调。
                agent 在产出最终回答时分块调用 (模拟流式输出, 让 UI 实时追加)。
            on_tool_call: Phase 4 Task 20: 工具调用步骤回调 (tool_name, args, result)。
                UI 据此渲染可展开的工具调用卡片。
        """
        if not question.strip():
            return AgentResponse(answer="问题不能为空", error="empty_question")

        if self._provider_unavailable():
            local = self._local_answer(question, error="provider_unavailable")
            if local is not None:
                return local

        def _notify(msg: str) -> None:
            if progress:
                try:
                    progress(msg)
                except Exception:
                    log.debug("agent progress 回调异常", exc_info=True)

        def _emit_tool_call(name: str, args: dict[str, Any], result: list[dict[str, Any]]) -> None:
            if on_tool_call is not None:
                try:
                    on_tool_call(name, args, result)
                except Exception:
                    log.debug("on_tool_call 回调异常", exc_info=True)

        def _emit_chunks(text: str) -> None:
            """Phase 4 Task 20: 把最终答案分块发出 (模拟流式)。"""
            if on_chunk is None or not text:
                return
            try:
                # 按句号/换行分块 (中文句号、英文句号、换行)
                import re

                parts = re.split(r"(?<=[。\n!?])|(?<=\.\s)", text)
                for part in parts:
                    if part.strip():
                        on_chunk(part)
            except Exception:
                log.debug("on_chunk 回调异常", exc_info=True)

        messages: list[MessageDict] = [
            {"role": "system", "content": get_agent_system_prompt(self.language)},
        ]
        if history:
            messages.extend(history)
        messages.append({"role": "user", "content": question})

        all_sources: list[dict[str, Any]] = []
        seen_fingerprints: set[str] = set()
        tool_calls_made = 0
        seen_tool_calls: set[str] = set()  # (name + args_hash) 防重复
        collected_results: list[str] = []  # 所有 tool 结果 (给 force_answer 用)

        for round_num in range(1, _MAX_ROUNDS + 1):
            log.info("agent 第 %d 轮, 消息数=%d", round_num, len(messages))
            _notify(f"正在分析 {round_num}/{_MAX_ROUNDS}")

            try:
                response = self.provider.chat(
                    [
                        ChatMessage(role=m["role"], content=m.get("content", ""))
                        for m in messages
                        if m.get("content")
                    ],
                    tools=TOOLS_SCHEMA,
                    tool_choice="auto",
                    max_tokens=_RESPONSE_MAX_TOKENS,
                    timeout=120,
                )
            except Exception as e:
                log.warning("agent LLM 调用失败: %s", e)
                if not collected_results:
                    local = self._local_answer(question, error=str(e))
                    if local is not None:
                        # 本地兜底也要流式输出 (UI 不能因为 LLM 挂了就空白)
                        _emit_chunks(local.answer)
                        return local
                answer = self._force_answer(question, collected_results)
                _emit_chunks(answer)
                return AgentResponse(
                    answer=answer,
                    sources=all_sources,
                    tool_calls_made=tool_calls_made,
                    rounds=round_num,
                    error=str(e),
                )

            # 没有 tool_call → 最终回答
            if not response.tool_calls:
                log.info("agent 完成 (%d 轮, %d tool_calls)", round_num, tool_calls_made)
                final_answer = response.content or self._force_answer(question, collected_results)
                # Phase 4 Task 20: 流式输出最终答案
                _emit_chunks(final_answer)
                return AgentResponse(
                    answer=final_answer,
                    sources=all_sources,
                    tool_calls_made=tool_calls_made,
                    rounds=round_num,
                )

            # 检测重复 tool 调用 (弱模型卡在循环里的典型症状)
            new_calls: list[ToolCall] = []
            has_new = False
            for tc in response.tool_calls:
                tool_name = str(tc.get("name", "")).strip()
                if not tool_name:
                    continue
                tool_args = _coerce_tool_arguments(tc.get("arguments", {}))
                normalized_call = {
                    "id": str(tc.get("id") or f"call_{round_num}_{len(new_calls) + 1}"),
                    "name": tool_name,
                    "arguments": tool_args,
                }
                call_key = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"
                if call_key in seen_tool_calls:
                    log.info("检测到重复 tool 调用 %s, 跳过", tool_name)
                    continue
                seen_tool_calls.add(call_key)
                new_calls.append(normalized_call)
                has_new = True

            # 如果所有调用都是重复的 → 强制回答模式
            if not has_new and collected_results:
                log.info("所有 tool 调用重复, 切换到强制回答模式")
                answer = self._force_answer(question, collected_results)
                # 弱模型卡循环的兜底路径也要流式输出 (这是本地模型最常见的出口)
                _emit_chunks(answer)
                return AgentResponse(
                    answer=answer,
                    sources=all_sources,
                    tool_calls_made=tool_calls_made,
                    rounds=round_num,
                )

            # 执行新的 tool 调用
            assistant_msg: MessageDict = {"role": "assistant", "content": response.content or ""}
            if new_calls:
                assistant_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["arguments"], ensure_ascii=False),
                        },
                    }
                    for tc in new_calls
                ]
            messages.append(assistant_msg)

            for tc in new_calls:
                tool_calls_made += 1
                tool_name = tc["name"]
                tool_args = tc["arguments"]
                tool_id = tc["id"]

                log.info("agent 调用 tool: %s(%s)", tool_name, tool_args)
                _notify(_TOOL_PROGRESS_LABEL.get(tool_name, "正在检索"))
                result = self._execute_tool(tool_name, tool_args)
                # Phase 4 Task 20: 通知 UI 渲染工具调用卡片
                _emit_tool_call(tool_name, tool_args, result)

                # 收集来源 (所有工具, 去重)
                # 每个工具返回的 dict 字段不同, 这里统一归一化出可展示的来源卡片信息。
                for item in result:
                    # 跳过纯状态/错误项, 它们不是"来源"
                    if any(k in item for k in ("error", "info")) and len(item) <= 1:
                        continue
                    normalized = _normalize_source(tool_name, item)
                    if normalized is None:
                        continue
                    fp = normalized["fingerprint"]
                    if fp in seen_fingerprints:
                        continue
                    seen_fingerprints.add(fp)
                    all_sources.append(normalized["data"])

                result_str = json.dumps(result, ensure_ascii=False)
                if len(result_str) > _TOOL_RESULT_TRUNCATE:
                    result_str = result_str[:_TOOL_RESULT_TRUNCATE] + "...(已截断)"
                collected_results.append(result_str)

                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_id,
                        "content": result_str,
                    }
                )

        # 达到最大轮数 → 强制回答
        log.warning("agent 达到最大轮数 %d, 强制回答", _MAX_ROUNDS)
        answer = self._force_answer(question, collected_results)
        _emit_chunks(answer)
        return AgentResponse(
            answer=answer,
            sources=all_sources,
            tool_calls_made=tool_calls_made,
            rounds=_MAX_ROUNDS,
        )

    def _force_answer(self, question: str, collected_results: list[str]) -> str:
        """强制回答模式: 把所有已收集的 tool 结果喂给 LLM, 不带 tools。"""
        if not collected_results:
            local = self._local_answer(question, error="")
            if local is not None:
                return local.answer
            return "未找到相关信息。请先新增待办或配置数据源后刷新。"

        context = "\n\n---\n\n".join(collected_results[-3:])  # 最近 3 个结果
        prompt = (
            f"用户问题: {question}\n\n以下是搜索到的相关信息:\n{context}\n\n{_FORCE_ANSWER_PROMPT}"
        )
        try:
            response = self.provider.chat(
                [ChatMessage(role="user", content=prompt)],
                max_tokens=_RESPONSE_MAX_TOKENS,
                timeout=120,
            )
            return response.content or "无法生成回答。"
        except Exception as e:
            log.warning("强制回答失败: %s", e)
            return f"搜索完成但生成回答失败: {e}"

    def _provider_unavailable(self) -> bool:
        checker = getattr(self.provider, "is_available", None)
        if checker is None:
            return False
        try:
            return not bool(checker())
        except Exception:
            log.debug("agent provider 可用性检测失败", exc_info=True)
            return True

    def _local_answer(self, question: str, *, error: str) -> AgentResponse | None:
        """LLM 不可用时的本地答案: 仍能基于现有待办/文件给出可用反馈。"""
        if self.repo is None:
            return None
        try:
            from silo.core.models import TodoStatus

            todos = self.repo.list_todos(status=(TodoStatus.OPEN,), limit=12)
            files = self.repo.list_pending_files(limit=8)
        except Exception:
            log.debug("agent 本地兜底查询失败", exc_info=True)
            return None

        q = question.lower()
        wants_files = any(k in q for k in ("文件", "附件", "file", "document"))
        lines: list[str] = []
        sources: list[dict[str, Any]] = []
        if error:
            lines.append("当前 AI 模型不可用, 我先用本地数据给你一个可操作的结果。")
        if wants_files and files:
            lines.append(f"待处理文件 {len(files)} 个:")
            for idx, item in enumerate(files[:6], 1):
                name = item.file_name or "(未命名文件)"
                meta = " · ".join(p for p in (item.sender, item.source_chat) if p)
                lines.append(f"{idx}. {name}" + (f" ({meta})" if meta else ""))
                sources.append(
                    {
                        "kind": "file",
                        "title": name,
                        "sender": item.sender,
                        "source_chat": item.source_chat,
                        "chat": item.source_chat,
                    }
                )
        elif todos:
            high = [t for t in todos if int(t.priority) == 1]
            lines.append(f"当前打开待办 {len(todos)} 个, 其中高优先级 {len(high)} 个。")
            for idx, todo in enumerate(todos[:8], 1):
                due = f" · {todo.due_hint}" if todo.due_hint else ""
                source = f" · {todo.source_chat}" if todo.source_chat else ""
                lines.append(f"{idx}. {todo.title}{due}{source}")
                sources.append(
                    {
                        "kind": "todo",
                        "title": todo.title,
                        "source_chat": todo.source_chat,
                        "chat": todo.source_chat,
                        "sender": todo.source_sender,
                    }
                )
        elif files:
            lines.append(f"当前没有打开的待办, 但有 {len(files)} 个待处理文件。")
            for idx, item in enumerate(files[:6], 1):
                lines.append(f"{idx}. {item.file_name or '(未命名文件)'}")
        else:
            lines.append(
                "我现在还没有可分析的数据。可以先用顶部加号或 `silo add` 新增待办, "
                "也可以在设置里配置微信/手动导入后点击刷新。"
            )
        return AgentResponse(
            answer="\n".join(lines),
            sources=sources,
            tool_calls_made=0,
            rounds=0,
            error=error,
        )

    def _execute_tool(self, name: str, args: dict[str, Any]) -> list[ToolResult]:
        handler = self._tools.get(name)
        if handler is None:
            return [{"error": f"未知工具: {name}"}]
        try:
            return handler(**args)
        except TypeError as e:
            return [{"error": f"参数错误: {e}"}]
        except Exception as e:
            log.exception("tool %s 执行异常", name)
            return [{"error": f"{name} 执行失败: {e}"}]

    def _exec_search_messages(self, **kwargs: Any) -> list[ToolResult]:
        kwargs.pop("self", None)
        return search_messages(**kwargs)

    def _exec_search_files(self, **kwargs: Any) -> list[ToolResult]:
        kwargs.pop("self", None)
        return search_files(repo=self.repo, **kwargs)

    def _exec_list_todos(self, **kwargs: Any) -> list[ToolResult]:
        kwargs.pop("self", None)
        return list_todos(repo=self.repo, **kwargs)

    def _exec_get_context(self, **kwargs: Any) -> list[ToolResult]:
        kwargs.pop("self", None)
        return get_message_context(data_sources=self.data_sources, **kwargs)


__all__ = ["AgentEngine", "AgentResponse"]
