"""开发辅助 CLI: ``silo test`` / ``silo eval``。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from typing import Any

from silo.ui.i18n import tr


def cmd_test(args: argparse.Namespace) -> int:
    """``silo test`` — 运行测试套件 (开发用)。"""
    import subprocess

    cmd_list = [sys.executable, "-m", "pytest"]
    marker_parts: list[str] = []
    if getattr(args, "quick", False):
        marker_parts.append("not slow")
    if not getattr(args, "llm", False):
        marker_parts.append("not llm")
    if marker_parts:
        cmd_list.extend(["-m", " and ".join(marker_parts)])
    print(tr("运行: {cmd}").format(cmd=' '.join(cmd_list)))
    return subprocess.call(cmd_list)


def cmd_eval(args: argparse.Namespace) -> int:
    """``silo eval`` — 运行待办提取 golden set 评测。"""
    from silo.llm.eval import DEFAULT_DATASET, evaluate_all, format_report

    dataset = Path(args.dataset) if getattr(args, "dataset", None) else DEFAULT_DATASET
    fail_under = float(getattr(args, "fail_under", 0.0) or 0.0)

    if getattr(args, "real", False):
        extract_fn = _real_llm_extract
        mode = tr("真实 LLM")
    else:
        extract_fn = _rule_baseline_extract
        mode = tr("规则兜底基线")

    print(tr("评测模式: {mode}").format(mode=mode))
    print(tr("数据集:   {dataset}").format(dataset=dataset))
    if not dataset.is_file():
        print(tr("评测数据集不存在: {dataset}").format(dataset=dataset), file=sys.stderr)
        return 2

    report = evaluate_all(extract_fn, dataset=dataset)
    print(format_report(report))

    if report.total_cases == 0:
        print(tr("\n评测数据集为空"), file=sys.stderr)
        return 2

    if fail_under and report.f1 < fail_under:
        print(tr("\nF1 {f1} 低于门槛 {threshold}").format(f1=f"{report.f1:.1%}", threshold=f"{fail_under:.1%}"))
        return 1
    return 0


def _case_to_window(case: Any) -> Any:
    """把 EvalCase 转为 Analyzer 可消费的 ChatWindow。"""
    from silo.datasources.base import ChatWindow, MessageType, RawMessage

    chat_id = f"eval:{case.id}"
    messages = []
    for idx, item in enumerate(case.messages):
        text = str(item.get("text", ""))
        sender = str(item.get("sender", ""))
        ts = int(item.get("ts", 0) or idx)
        messages.append(
            RawMessage(
                source_id=f"{case.id}:{idx}",
                fingerprint=f"{case.id}:{idx}:{hashlib.sha1(text.encode('utf-8')).hexdigest()}",
                timestamp=ts,
                chat_id=chat_id,
                chat_display=case.chat_display,
                sender_id=sender,
                sender_display=sender,
                msg_type=MessageType.TEXT,
                text=text,
                raw_content=text,
            )
        )
    return ChatWindow(
        chat_id=chat_id,
        chat_display=case.chat_display,
        is_group=case.is_group,
        messages=messages,
    )


def _extract_case(case: Any, *, real: bool) -> list[dict[str, Any]]:
    """用 Analyzer 跑单条 eval case, 返回可评测的 dict 列表。"""
    import tempfile

    from silo.core.config import LLMConfig, LLMProvider, load_settings
    from silo.core.repository import Repository
    from silo.llm.analyzer import Analyzer
    from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase, create_provider

    class _UnavailableProvider(LLMProviderBase):
        @property
        def name(self) -> str:
            return "rules"

        @property
        def is_local(self) -> bool:
            return True

        def is_available(self) -> bool:
            return False

        def chat(self, messages: list[ChatMessage], **kwargs: object) -> ChatResponse:
            raise RuntimeError("rule baseline mode")

    settings = load_settings()
    cfg = settings.llm if real else LLMConfig(provider=LLMProvider.NONE)
    provider = create_provider(cfg) if real else _UnavailableProvider()
    analyzer = Analyzer(cfg, provider=provider, language=case.language)
    win = _case_to_window(case)

    with tempfile.TemporaryDirectory(prefix="silo-eval-") as tmp:
        repo = Repository(Path(tmp) / "eval.sqlite3")
        try:
            result = analyzer.analyze([win], repo, self_username="")
        finally:
            repo.close()

    return [
        {
            "title": t.title,
            "priority": t.priority,
            "due_hint": t.due_hint,
            "confidence": t.confidence,
        }
        for t in result.todos
    ]


def _rule_baseline_extract(case: Any) -> list[dict[str, Any]]:
    """默认评测: 不消耗模型额度, 评估规则兜底底线能力。"""
    return _extract_case(case, real=False)


def _real_llm_extract(case: Any) -> list[dict[str, Any]]:
    """真实 provider 评测: 使用当前配置的 LLM。"""
    return _extract_case(case, real=True)
