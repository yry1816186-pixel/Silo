"""``silo.llm.analyzer`` 测试。"""

from __future__ import annotations

import threading
import time
from unittest.mock import MagicMock

import pytest

from silo.core.config import LLMConfig, LLMProvider
from silo.core.repository import Repository
from silo.datasources.base import ChatWindow, MessageType, RawMessage
from silo.llm.analyzer import (
    AnalysisResult,
    Analyzer,
    FileCandidate,
    TodoCandidate,
    _normalize,
    persist_analysis_result,
)
from silo.llm.provider import ChatMessage, ChatResponse, LLMProviderBase


class _MockProvider(LLMProviderBase):
    """可控的 mock provider (返回预设响应)。"""

    def __init__(self, response_content: str = '{"todos": []}', *, available: bool = True) -> None:
        self._response = response_content
        self._available = available
        self.calls: list[list[ChatMessage]] = []

    @property
    def name(self) -> str:
        return "mock"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return self._available

    def chat(self, messages: list[ChatMessage], **kwargs: object) -> ChatResponse:
        self.calls.append(messages)
        return ChatResponse(content=self._response, model="mock-model")


def _make_msg(
    mid: str, ts: int, text: str, *, sender: str = "张三", file_name: str = "", chat: str = "c1"
) -> RawMessage:
    return RawMessage(
        source_id=mid,
        fingerprint=f"f-{mid}",
        timestamp=ts,
        chat_id=chat,
        chat_display=chat,
        sender_id="s1",
        sender_display=sender,
        msg_type=MessageType.FILE if file_name else MessageType.TEXT,
        text=text,
        file_name=file_name,
        file_size=1024 if file_name else 0,
    )


# ---- 候选项 ----


@pytest.mark.unit
def test_todo_candidate_fingerprint() -> None:
    """TodoCandidate 自动生成指纹。"""
    tc = TodoCandidate(title="交报告", source_wxid="c1")
    assert tc.fingerprint
    assert len(tc.fingerprint) == 32


@pytest.mark.unit
def test_todo_candidate_fingerprint_stable() -> None:
    """相同输入产生相同指纹。"""
    tc1 = TodoCandidate(title="交报告", source_wxid="c1")
    tc2 = TodoCandidate(title="交报告", source_wxid="c1")
    assert tc1.fingerprint == tc2.fingerprint


@pytest.mark.unit
def test_file_candidate_fingerprint() -> None:
    """FileCandidate 自动生成指纹。"""
    fc = FileCandidate(file_name="doc.pdf", source_wxid="c1", source_msg_ts=1000)
    assert fc.fingerprint
    assert len(fc.fingerprint) == 32


@pytest.mark.unit
def test_normalize() -> None:
    """归一化: 去空白 + 小写 + 去标点。"""
    assert _normalize("Hello World") == "helloworld"
    assert _normalize("你好, 世界!") == "你好世界"
    assert _normalize("") == ""


# ---- Analyzer ----


@pytest.mark.unit
def test_analyzer_no_messages(repo: Repository) -> None:
    """空消息窗口不报错。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    win = ChatWindow(chat_id="c1", chat_display="x", is_group=False, messages=[])
    result = analyzer.analyze([win], repo)
    assert result.todos == []
    assert result.files == []


@pytest.mark.unit
def test_analyzer_extracts_files(repo: Repository) -> None:
    """文件消息被提取 (规则, 不需 LLM)。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        _make_msg("1", 100, "看下这个", file_name="报告.pdf"),
        _make_msg("2", 200, "收到"),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.files) == 1
    assert result.files[0].file_name == "报告.pdf"


@pytest.mark.unit
def test_analyzer_ignores_self_sent_files(repo: Repository) -> None:
    """自己发出的文件不应变成待处理文件提醒。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f-1",
            timestamp=100,
            chat_id="c1",
            chat_display="项目群",
            sender_id="self_wxid",
            sender_display="我",
            msg_type=MessageType.FILE,
            text="我发了报告",
            file_name="报告.pdf",
            file_size=1024,
        )
    ]
    win = ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)
    result = analyzer.analyze([win], repo, self_username="self_wxid")
    assert result.files == []


@pytest.mark.unit
def test_analyzer_skips_low_weight(repo: Repository) -> None:
    """低权重会话被跳过。"""
    provider = _MockProvider()
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    # 把权重降到很低
    repo.adjust_chat_weight("low_chat", -100)
    msgs = [_make_msg("1", 100, "明天交报告", chat="low_chat")]
    win = ChatWindow(chat_id="low_chat", chat_display="低权重", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert result.chats_skipped == 1
    assert result.chats_analyzed == 0


@pytest.mark.unit
def test_analyzer_llm_disabled(repo: Repository) -> None:
    """LLM 不可用时启用保守规则兜底。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert result.llm_enabled is False
    assert len(result.todos) == 1
    todo = result.todos[0]
    assert todo.title == "明天10点前把报告发我"
    assert todo.due_hint
    assert todo.extracted_from_msg_fp == "f1"
    assert 0.45 <= todo.confidence <= 0.78


@pytest.mark.unit
def test_analyzer_rule_fallback_keeps_dont_forget_tasks(repo: Repository) -> None:
    """规则兜底不应把"不要忘记/别忘了"误判成取消类否定。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="导师",
            sender_id="u1",
            sender_display="导师",
            msg_type=MessageType.TEXT,
            text="不要忘记明天10点交报告",
        ),
        RawMessage(
            source_id="2",
            fingerprint="f2",
            timestamp=110,
            chat_id="c1",
            chat_display="导师",
            sender_id="u1",
            sender_display="导师",
            msg_type=MessageType.TEXT,
            text="别忘了周五前交论文",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="导师", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)

    assert [t.extracted_from_msg_fp for t in result.todos] == ["f1", "f2"]


@pytest.mark.unit
def test_analyzer_rule_fallback_does_not_treat_bieren_as_negative(repo: Repository) -> None:
    """规则兜底不应把"别人/别的同事"里的"别"误判为取消。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="别人说明天10点前把报告发我",
        ),
        RawMessage(
            source_id="2",
            fingerprint="f2",
            timestamp=110,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="别的同事提醒周五前提交材料",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)
    result = analyzer.analyze([win], repo)

    assert [t.extracted_from_msg_fp for t in result.todos] == ["f1", "f2"]


@pytest.mark.unit
def test_analyzer_rule_fallback_filters_real_cancellations(repo: Repository) -> None:
    """规则兜底仍应过滤真实取消/无需处理语义。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="别提交报告了, 明天不用处理",
        ),
        RawMessage(
            source_id="2",
            fingerprint="f2",
            timestamp=110,
            chat_id="c1",
            chat_display="项目群",
            sender_id="u1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点的材料已经处理",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)
    result = analyzer.analyze([win], repo)

    assert result.todos == []


@pytest.mark.unit
def test_analyzer_rule_fallback_ignores_chatter(repo: Repository) -> None:
    """规则兜底不应把普通闲聊当待办。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="今天下午天气不错, 晚点一起吃饭吗?",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert result.llm_enabled is False
    assert result.todos == []


@pytest.mark.unit
def test_analyzer_rule_fallback_extracts_private_direct_request(repo: Repository) -> None:
    """私聊强请求即使没有显式截止时间, 也应作为待办兜底保留。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="客户",
            sender_id="s1",
            sender_display="客户",
            msg_type=MessageType.TEXT,
            text="麻烦把合同发给我看一下",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="客户", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert "合同" in result.todos[0].title


def _rule_analyze(
    text: str,
    *,
    is_group: bool,
    chat: str = "c1",
    repo: Repository,
    sender: str = "同事",
) -> AnalysisResult:
    """辅助: 用不可用 provider (纯规则兜底) 跑单条消息分析。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id=chat,
            chat_display=chat,
            sender_id="s1",
            sender_display=sender,
            msg_type=MessageType.TEXT,
            text=text,
        )
    ]
    win = ChatWindow(chat_id=chat, chat_display=chat, is_group=is_group, messages=msgs)
    return analyzer.analyze([win], repo)


@pytest.mark.unit
def test_rule_fallback_at_me_in_group_is_targeted(repo: Repository) -> None:
    """群聊里 @我 的强请求应被提取 (等同私聊), 即使无显式截止时间。"""
    result = _rule_analyze("@我 这版上线后写个复盘文档哈", is_group=True, repo=repo)
    assert len(result.todos) == 1
    assert "复盘" in result.todos[0].title


@pytest.mark.unit
def test_rule_fallback_group_no_at_is_conservative(repo: Repository) -> None:
    """群聊无 @ 时, 普通闲聊不应被提成待办 (保守策略)。"""
    result = _rule_analyze("大家这周末有什么安排吗", is_group=True, repo=repo)
    assert len(result.todos) == 0


@pytest.mark.unit
def test_rule_fallback_urgent_words_get_high_priority(repo: Repository) -> None:
    """含紧急词 (尽快) 的请求即使无紧迫截止时间也应高优先级。"""
    result = _rule_analyze("尽快把上周的报销单贴给我", is_group=False, repo=repo)
    assert len(result.todos) == 1
    assert "报销" in result.todos[0].title
    assert result.todos[0].priority == 1  # HIGH


@pytest.mark.unit
def test_rule_fallback_question_is_not_todo(repo: Repository) -> None:
    """疑问句 ("有人知道...吗") 即使含时间词也不应提成待办。"""
    result = _rule_analyze("有人知道下周放假安排吗", is_group=True, repo=repo)
    assert len(result.todos) == 0


@pytest.mark.unit
def test_rule_fallback_scans_all_messages_not_just_important(repo: Repository) -> None:
    """LLM 关闭时规则兜底扫描全部消息, 简短明确的请求不因重要性低被丢弃。"""
    # "记得回来吃饭" 是简短低分消息, 但 @我 + 记得 + 周末 是明确的待办
    result = _rule_analyze("@我 周末记得回来吃饭", is_group=True, repo=repo)
    assert len(result.todos) == 1


@pytest.mark.unit
def test_rule_fallback_pr_merge_request(repo: Repository) -> None:
    """英文混排 "把PR合并了" + 今晚截止 应被识别为高优待办。"""
    result = _rule_analyze("今晚之前把PR合并了, 卡release", is_group=False, repo=repo)
    assert len(result.todos) == 1
    assert result.todos[0].priority == 1  # 今晚 -> 高优


@pytest.mark.unit
def test_rule_fallback_english_review_by_eod(repo: Repository) -> None:
    """英文委婉请求 '@me can you review my PR by EOD?' 应被提取。"""
    result = _rule_analyze("@me can you review my PR by EOD?", is_group=True, repo=repo)
    assert len(result.todos) == 1
    assert result.todos[0].priority == 1


@pytest.mark.unit
def test_analyzer_rule_fallback_handles_meeting_phrase(repo: Repository) -> None:
    """规则兜底应识别"开个会"这类口语会议请求。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="项目群",
            sender_id="s1",
            sender_display="张三",
            msg_type=MessageType.TEXT,
            text="@我 下午3点开个会",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="项目群", is_group=True, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert "开会" in result.todos[0].title
    assert result.todos[0].priority == 1


@pytest.mark.unit
def test_analyzer_rule_fallback_english_tomorrow_is_high_priority(repo: Repository) -> None:
    """英文 by tomorrow 这类明确时限应标为高优先级。"""
    provider = _MockProvider(available=False)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider, language="en-US")
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="boss",
            sender_id="boss",
            sender_display="boss",
            msg_type=MessageType.TEXT,
            text="Please submit the report by tomorrow 10am",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="boss", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert "report" in result.todos[0].title
    assert result.todos[0].priority == 1


@pytest.mark.unit
def test_analyzer_llm_extracts_todos(repo: Repository) -> None:
    """LLM 提取待办。"""
    provider = _MockProvider(
        response_content='{"todos": [{"title": "交报告", "priority": 1, "due_hint": "明天10点"}]}'
    )
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert result.todos[0].title == "交报告"
    assert result.todos[0].priority == 1
    assert result.todos[0].source_wxid == "c1"


@pytest.mark.unit
def test_analyzer_todo_has_evidence_metadata(repo: Repository) -> None:
    """LLM 待办会归因到触发消息, 并保留发送人/置信度。"""
    provider = _MockProvider(
        response_content=(
            '{"todos": [{"title": "提交季度报告", "priority": 1, '
            '"due_hint": "明天10点", "confidence": 0.82}]}'
        )
    )
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="fp-chat",
            timestamp=100,
            chat_id="c1",
            chat_display="工作群",
            sender_id="u1",
            sender_display="同事甲",
            msg_type=MessageType.TEXT,
            text="大家下午茶到了",
        ),
        RawMessage(
            source_id="2",
            fingerprint="fp-report",
            timestamp=200,
            chat_id="c1",
            chat_display="工作群",
            sender_id="u2",
            sender_display="王老师",
            msg_type=MessageType.TEXT,
            text="明天10点前提交季度报告",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="工作群", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)

    assert len(result.todos) == 1
    todo = result.todos[0]
    assert todo.extracted_from_msg_fp == "fp-report"
    assert todo.source_sender == "王老师"
    assert todo.source_sender_id == "u2"
    assert todo.source_msg_ts == 200
    assert 0.0 < todo.confidence <= 1.0

    added, _ = persist_analysis_result(result, repo)
    assert added == 1
    saved = repo.list_todos(status=None)[0]
    assert saved.extracted_from_msg_fp == "fp-report"
    assert saved.source_sender == "王老师"
    assert saved.confidence == pytest.approx(todo.confidence)


@pytest.mark.unit
def test_batch_source_missing_uses_best_evidence(repo: Repository) -> None:
    """批量模式 source 缺失时, 应按证据归到正确会话而不是默认第一个。"""
    provider = _MockProvider(
        response_content='{"todos": [{"title": "提交季度报告", "priority": 1}]}'
    )
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    batch = [
        (
            ChatWindow(
                chat_id="chat_a",
                chat_display="闲聊",
                is_group=False,
                messages=[_make_msg("a", 100, "今天下午茶到了", chat="chat_a")],
            ),
            [(_make_msg("a", 100, "今天下午茶到了", chat="chat_a"), 30.0)],
        ),
        (
            ChatWindow(
                chat_id="chat_b",
                chat_display="工作群",
                is_group=False,
                messages=[_make_msg("b", 200, "明天10点前提交季度报告", chat="chat_b")],
            ),
            [(_make_msg("b", 200, "明天10点前提交季度报告", chat="chat_b"), 80.0)],
        ),
    ]

    todos = analyzer._llm_extract_todos_batch(batch)

    assert len(todos) == 1
    assert todos[0].source_wxid == "chat_b"
    assert todos[0].source_chat == "工作群"


@pytest.mark.unit
def test_analyzer_llm_failure_graceful(repo: Repository) -> None:
    """LLM 调用失败时优雅降级到保守规则兜底。"""
    provider = MagicMock(spec=LLMProviderBase)
    provider.is_available.return_value = True
    provider.is_local = True
    provider.name = "mock"
    provider.chat.side_effect = Exception("network error")

    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    msgs = [
        RawMessage(
            source_id="1",
            fingerprint="f1",
            timestamp=100,
            chat_id="c1",
            chat_display="张三",
            sender_id="s1",
            sender_display="李四",
            msg_type=MessageType.TEXT,
            text="明天10点前把报告发我",
        ),
    ]
    win = ChatWindow(chat_id="c1", chat_display="张三", is_group=False, messages=msgs)
    result = analyzer.analyze([win], repo)
    assert len(result.todos) == 1
    assert result.todos[0].title == "明天10点前把报告发我"


# ---- persist_analysis_result ----


@pytest.mark.unit
def test_persist_analysis_result(repo: Repository) -> None:
    """持久化分析结果, 去重。"""
    result = AnalysisResult(
        todos=[
            TodoCandidate(title="交报告", source_wxid="c1"),
            TodoCandidate(title="交报告", source_wxid="c1"),  # 重复指纹
        ],
        files=[
            FileCandidate(file_name="doc.pdf", source_wxid="c1", source_msg_ts=100),
        ],
    )
    added_t, added_f = persist_analysis_result(result, repo)
    assert added_t == 1  # 去重
    assert added_f == 1
    # 再次持久化, 全部去重
    added_t2, added_f2 = persist_analysis_result(result, repo)
    assert added_t2 == 0
    assert added_f2 == 0


# ---------------------------------------------------------------------------
# Task 5: due_at / title 归一化 / confidence 门禁 接线
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_todo_candidate_has_due_at_field() -> None:
    """TodoCandidate 有 due_at 字段 (None 默认)。"""
    tc = TodoCandidate(title="测试")
    assert tc.due_at is None


@pytest.mark.unit
def test_todo_candidate_fingerprint_uses_normalized_title() -> None:
    """fingerprint 基于归一化 title — 同义标题指纹相同。"""
    tc1 = TodoCandidate(title="提交月报", source_wxid="chat_A")
    tc2 = TodoCandidate(title="把月报提交了", source_wxid="chat_A")
    tc3 = TodoCandidate(title="月报提交", source_wxid="chat_A")
    # 三者归一化后关键词集相同 → 指纹相同
    assert tc1.fingerprint == tc2.fingerprint == tc3.fingerprint


@pytest.mark.unit
def test_todo_candidate_fingerprint_different_for_diff_title() -> None:
    """不同标题 → 不同指纹。"""
    tc1 = TodoCandidate(title="提交月报", source_wxid="chat_A")
    tc2 = TodoCandidate(title="回复邮件", source_wxid="chat_A")
    assert tc1.fingerprint != tc2.fingerprint


@pytest.mark.unit
def test_fallback_title_uses_canonicalize() -> None:
    """规则层 fallback_title 过 canonicalize (去客套/抽核心动作)。"""
    from silo.llm.analyzer_rules import fallback_title

    assert fallback_title("请提交月报") == "提交月报"
    assert "回复" in fallback_title("领导催你赶紧回复")


@pytest.mark.unit
def test_fallback_due_at_parses_relative() -> None:
    """fallback_due_at 解析相对时间成时间戳。"""
    from silo.llm.analyzer_rules import fallback_due_at

    due_at = fallback_due_at("", "明天")
    assert due_at is not None
    assert due_at > 0


@pytest.mark.unit
def test_fallback_due_at_returns_none_when_unparseable() -> None:
    """无法解析时返回 None。"""
    from silo.llm.analyzer_rules import fallback_due_at

    assert fallback_due_at("", "有空的时候") is None
    assert fallback_due_at("", "") is None


@pytest.mark.unit
def test_fallback_due_at_prefers_due_hint() -> None:
    """优先用 due_hint; text 里有时间词但 due_hint 空时才用 text。"""
    from silo.llm.analyzer_rules import fallback_due_at

    # due_hint 明确 → 用它
    due_at = fallback_due_at("随便文本", "周五")
    assert due_at is not None


@pytest.mark.unit
def test_low_confidence_marked_with_prefix() -> None:
    """低置信度待办 detail 加 [存疑] 前缀。"""
    detail_low = Analyzer._mark_low_confidence("原详情", 0.3)
    assert detail_low.startswith("[存疑]")
    # 高置信度不加前缀
    detail_high = Analyzer._mark_low_confidence("原详情", 0.8)
    assert "[存疑]" not in detail_high
    # 已有前缀不重复加
    detail_dup = Analyzer._mark_low_confidence("[存疑] 已标记", 0.3)
    assert detail_dup.count("[存疑]") == 1


@pytest.mark.unit
def test_llm_title_canonicalized() -> None:
    """LLM title 过归一化。"""
    assert Analyzer._canonicalize_llm_title("请提交月报") == "提交月报"
    # 空标题回退原值
    assert Analyzer._canonicalize_llm_title("") == ""


@pytest.mark.unit
def test_parse_llm_due_at_returns_timestamp() -> None:
    """LLM due_hint 解析为时间戳。"""
    due_at = Analyzer._parse_llm_due_at("明天")
    assert due_at is not None
    assert due_at > 0
    # 空字符串 → None
    assert Analyzer._parse_llm_due_at("") is None
    # 不可解析 → None
    assert Analyzer._parse_llm_due_at("有空的时候") is None


# ---- P1-4: 并发 LLM 提取 (ThreadPoolExecutor) ----


class _SlowMockProvider(LLMProviderBase):
    """带可配延迟 + 线程安全计数的 mock provider。

    多线程并发调 :meth:`chat` 时, ``calls`` 的 append 必须加锁 —— 否则 CPython
    下 GIL 切换点偶发丢失记录, 让"调用不丢失"断言 flaky。
    """

    def __init__(self, *, delay: float = 0.0) -> None:
        self._delay = delay
        self._lock = threading.Lock()
        self.calls: list[list[ChatMessage]] = []

    @property
    def name(self) -> str:
        return "slow-mock"

    @property
    def is_local(self) -> bool:
        return True

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list[ChatMessage], **kwargs: object) -> ChatResponse:
        if self._delay > 0:
            time.sleep(self._delay)
        with self._lock:
            self.calls.append(messages)
        return ChatResponse(content='{"todos": []}', model="slow-mock")


def _big_units(n: int) -> list[tuple[ChatWindow, list[tuple[RawMessage, float]], float]]:
    """造 n 个 big 单元 (每个 1 条过滤消息); 配合 monkeypatch 阈值=1 触发独立调用。"""
    return [
        (
            ChatWindow(
                chat_id=f"c{i}",
                chat_display=f"chat{i}",
                is_group=False,
                messages=[_make_msg(f"m{i}", 100, f"任务{i}", chat=f"c{i}")],
            ),
            [(_make_msg(f"m{i}", 100, f"任务{i}", chat=f"c{i}"), 50.0)],
            50.0,
        )
        for i in range(n)
    ]


@pytest.mark.unit
def test_llm_extract_all_runs_concurrently(monkeypatch, repo: Repository) -> None:
    """★ P1-4: 多 big 单元并发, 总耗时 ~= 单次延迟 (而非 N×)。

    3 单元 × 0.3s: 串行 ~0.9s, 并发 (max_workers=3) ~0.3s。断言 < 0.6s 证明并发生效。
    """
    provider = _SlowMockProvider(delay=0.3)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    monkeypatch.setattr(Analyzer, "_BIG_CHAT_FILTERED_THRESHOLD", 1)

    start = time.perf_counter()
    results = analyzer._llm_extract_all(_big_units(3), None, self_username="")
    elapsed = time.perf_counter() - start

    assert len(results) == 3
    assert len(provider.calls) == 3
    assert elapsed < 0.6, f"并发未生效: elapsed={elapsed:.2f}s (3×0.3 串行=0.9, 预期<0.6)"


@pytest.mark.unit
def test_llm_extract_all_concurrent_no_call_lost(monkeypatch, repo: Repository) -> None:
    """★ P1-4: 8 单元 (> 并发上限 4) 排队执行, lock 保护下调用全记录无丢失。"""
    provider = _SlowMockProvider(delay=0.05)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    monkeypatch.setattr(Analyzer, "_BIG_CHAT_FILTERED_THRESHOLD", 1)

    results = analyzer._llm_extract_all(_big_units(8), None, self_username="")

    assert len(results) == 8
    assert len(provider.calls) == 8  # lock 保护: 无竞态丢失


@pytest.mark.unit
def test_concurrent_progress_reports_completion(monkeypatch, repo: Repository) -> None:
    """★ P1-4: 并发下 progress(done, total) 的 done 单调递增且最终到 total。"""
    provider = _SlowMockProvider(delay=0.05)
    cfg = LLMConfig(provider=LLMProvider.OLLAMA)
    analyzer = Analyzer(cfg, provider=provider)
    monkeypatch.setattr(Analyzer, "_BIG_CHAT_FILTERED_THRESHOLD", 1)

    progress_calls: list[tuple[int, int]] = []

    def progress(done: int, total: int) -> None:
        progress_calls.append((done, total))

    analyzer._llm_extract_all(_big_units(6), progress, self_username="")

    assert len(progress_calls) == 6
    assert progress_calls[-1] == (6, 6)
    dones = [d for d, _ in progress_calls]
    assert dones == sorted(dones)  # lock 下 done 单调递增
    assert all(t == 6 for _, t in progress_calls)
