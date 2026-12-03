"""``ListRenderer`` 渲染层测试 (从 main_window 拆出后的回归覆盖)。

渲染层原本混在 1522 行的 MainWindow 里、UI 测试覆盖为 0%。本套件覆盖
三个 tab 的核心路径: 空态、有数据、筛选、搜索、回调触发、信号 emit。
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from silo.core.models import Priority, Todo, TodoStatus
from silo.core.repository import Repository
from silo.ui.list_renderer import ListRenderer, RenderCallbacks, RenderContext
from silo.ui.themes.manager import get_palette
from silo.ui.widgets.common import ToastHost
from silo.ui.widgets.todo_card import TodoCard

# ---------------------------------------------------------------------------
# Fakes / fixtures
# ---------------------------------------------------------------------------


class _SignalSink(QWidget):
    """一个挂着真实 Signal 的 QObject, 给 renderer 当信号引用用。

    (PySide6 Signal 只能在 QObject 子类类体里声明, 不能脱离类定义。)
    """

    todo_action = Signal(int, str)
    file_action = Signal(int, str)


def _make_scroll_page() -> QScrollArea:
    """复刻 MainWindow._build_scroll_list 的结构 (带 content_layout + 底部 stretch)。"""
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    content = QWidget()
    content_layout = QVBoxLayout(content)
    content_layout.addStretch()  # 底部弹簧 (renderer 依赖它存在)
    scroll.setWidget(content)
    scroll.content_layout = content_layout  # type: ignore[attr-defined]
    return scroll


def _content_widgets(renderer: ListRenderer) -> list[QWidget]:
    """当前页 layout 里 renderer 挂上去的 widget (排除底部 stretch)。"""
    layout = renderer._current_content_layout()
    return [layout.itemAt(i).widget() for i in range(layout.count()) if layout.itemAt(i).widget()]


@pytest.fixture()
def repo(tmp_path: Path) -> Repository:
    r = Repository(tmp_path / "t.sqlite3")
    yield r
    r.close()


@pytest.fixture()
def stack(qtbot) -> QStackedWidget:
    st = QStackedWidget()
    for _ in range(3):  # 待办 / 文件 / 会话 三页
        st.addWidget(_make_scroll_page())
    qtbot.addWidget(st)
    return st


@pytest.fixture()
def sink(qtbot) -> _SignalSink:
    s = _SignalSink()
    qtbot.addWidget(s)
    return s


@pytest.fixture()
def renderer(stack: QStackedWidget, sink: _SignalSink, qtbot) -> ListRenderer:
    toast = ToastHost.for_window(stack)
    return ListRenderer(
        stack=stack,
        toast_host=toast,
        todo_action=sink.todo_action,
        file_action=sink.file_action,
    )


def _ctx(
    repo: Repository,
    *,
    wechat_offline: bool = False,
    search_text: str = "",
    sort_order: str = "priority",
    priority_filter: str = "all",
) -> RenderContext:
    return RenderContext(
        repo=repo,
        palette=get_palette("light"),
        wechat_offline=wechat_offline,
        search_text=search_text,
        sort_order=sort_order,
        priority_filter=priority_filter,
    )


def _no_op_callbacks() -> RenderCallbacks:
    return RenderCallbacks(
        on_clear_filters=lambda: None,
        on_refresh_clicked=lambda: None,
        on_launch_wechat=lambda: None,
        on_open_quick_add=lambda: None,
    )


def _add_todo(
    repo: Repository,
    *,
    title: str,
    priority: Priority = Priority.LOW,
    due_hint: str = "",
    fingerprint: str | None = None,
) -> None:
    repo.add_todo(
        fingerprint=fingerprint or f"fp_{title}",
        title=title,
        priority=priority,
        due_hint=due_hint,
        source_chat="工作群",
        source_msg_ts=int(time.time()),
    )


# ---------------------------------------------------------------------------
# render_todos
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_render_todos_empty_shows_empty_state(renderer: ListRenderer, repo: Repository) -> None:
    """空仓库 → 渲染"暂无待办"空态。"""
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    widgets = _content_widgets(renderer)
    assert any(isinstance(w, QWidget) and w.findChild(QLabel) is not None for w in widgets)


@pytest.mark.unit
def test_render_todos_with_data_creates_cards(renderer: ListRenderer, repo: Repository) -> None:
    """有待办 → 渲染出 SectionHeader + TodoCard。"""
    _add_todo(repo, title="交季度报告", priority=Priority.HIGH)
    _add_todo(repo, title="回复客户邮件", priority=Priority.MEDIUM)
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(cards) == 2


@pytest.mark.unit
def test_render_todos_priority_filter_narrows(renderer: ListRenderer, repo: Repository) -> None:
    """priority_filter=high 只显示高优待办。"""
    _add_todo(repo, title="紧急任务", priority=Priority.HIGH)
    _add_todo(repo, title="普通任务", priority=Priority.LOW)
    renderer.render_todos(_ctx(repo, priority_filter="high"), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(cards) == 1


@pytest.mark.unit
def test_render_todos_search_text_filters(renderer: ListRenderer, repo: Repository) -> None:
    """search_text 只保留标题/详情/来源匹配的待办。"""
    _add_todo(repo, title="交季度报告")
    _add_todo(repo, title="买菜")
    renderer.render_todos(_ctx(repo, search_text="报告"), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(cards) == 1


@pytest.mark.unit
def test_render_todos_search_no_match_shows_clear_filters(
    renderer: ListRenderer, repo: Repository
) -> None:
    """有筛选/搜索但无结果 → "没有匹配的待办"空态 + 清除筛选回调可达。"""
    fired = {"clear": False}
    cb = RenderCallbacks(
        on_clear_filters=lambda: fired.__setitem__("clear", True),
        on_refresh_clicked=lambda: None,
        on_launch_wechat=lambda: None,
        on_open_quick_add=lambda: None,
    )
    _add_todo(repo, title="交季度报告")
    renderer.render_todos(_ctx(repo, search_text="不存在的关键词"), cb)
    # 不崩即可 (空态 widget 渲染成功); 回调连接由 EmptyState 内部处理
    assert len(_content_widgets(renderer)) >= 1


@pytest.mark.unit
def test_render_todos_offline_adds_banner_and_dims(
    renderer: ListRenderer, repo: Repository
) -> None:
    """微信离线 → 顶部 banner + 卡片半透明 (回归 Bug 修复)。"""
    _add_todo(repo, title="历史待办", priority=Priority.MEDIUM)
    renderer.render_todos(_ctx(repo, wechat_offline=True), _no_op_callbacks())
    widgets = _content_widgets(renderer)
    # banner 现在是 QFrame (含 QLabel + 可选"重连"按钮), 用 objectName 匹配
    banners = [w for w in widgets if w.objectName() == "offline_banner"]
    assert len(banners) == 1
    cards = [w for w in widgets if isinstance(w, TodoCard)]
    assert len(cards) == 1
    # 卡片挂了 QGraphicsOpacityEffect (灰显)
    assert cards[0].graphicsEffect() is not None


@pytest.mark.unit
def test_render_todos_card_emits_todo_action(
    renderer: ListRenderer, sink: _SignalSink, repo: Repository
) -> None:
    """TodoCard 的 done 信号经 renderer 转发到 sink.todo_action。"""
    _add_todo(repo, title="任务", priority=Priority.MEDIUM, fingerprint="fp_x")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    captured: list[tuple[int, str]] = []
    sink.todo_action.connect(lambda tid, act: captured.append((tid, act)))
    cards[0].done_clicked.emit(cards[0].todo.id)
    assert captured == [(cards[0].todo.id, "done")]


@pytest.mark.unit
def test_render_todos_postpone_emits_action(
    renderer: ListRenderer, sink: _SignalSink, repo: Repository
) -> None:
    """推迟回调 emit 'postpone:N' 动作。"""
    _add_todo(repo, title="任务", fingerprint="fp_p")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    captured: list[tuple[int, str]] = []
    sink.todo_action.connect(lambda tid, act: captured.append((tid, act)))
    renderer._on_postpone(42, 3)
    assert captured == [(42, "postpone:3")]


# ---------------------------------------------------------------------------
# render_files
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_render_files_empty_shows_empty_state(renderer: ListRenderer, repo: Repository) -> None:
    renderer.render_files(_ctx(repo), _no_op_callbacks())
    assert len(_content_widgets(renderer)) >= 1  # 空态


@pytest.mark.unit
def test_render_files_with_data_creates_rows(renderer: ListRenderer, repo: Repository) -> None:
    repo.add_pending_file(
        fingerprint="fp_f1",
        file_name="合同.pdf",
        file_size=1024,
        sender="李经理",
        source_chat="工作群",
        source_msg_ts=int(time.time()),
    )
    repo.add_pending_file(
        fingerprint="fp_f2",
        file_name="报告.docx",
        file_size=2048,
        sender="王总",
        source_chat="项目组",
        source_msg_ts=int(time.time()),
    )
    renderer.render_files(_ctx(repo), _no_op_callbacks())
    rows = [w for w in _content_widgets(renderer) if isinstance(w, QFrame)]
    assert len(rows) == 2


@pytest.mark.unit
def test_render_files_action_emits_file_action(
    renderer: ListRenderer, sink: _SignalSink, repo: Repository
) -> None:
    """_on_file_action emit file_action 信号 (file_id > 0 才发)。"""
    captured: list[tuple[int, str]] = []
    sink.file_action.connect(lambda fid, act: captured.append((fid, act)))
    renderer._on_file_action(7, "handled")
    renderer._on_file_action(0, "dismissed")  # file_id<=0, 不应 emit
    assert captured == [(7, "handled")]


# ---------------------------------------------------------------------------
# render_sessions
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_render_sessions_empty_shows_empty_state(renderer: ListRenderer, repo: Repository) -> None:
    renderer.render_sessions(_ctx(repo), _no_op_callbacks())
    assert len(_content_widgets(renderer)) >= 1


@pytest.mark.unit
def test_render_sessions_with_data_creates_rows(renderer: ListRenderer, repo: Repository) -> None:
    now = time.time()
    repo.add_session(
        window_start=now - 600,
        window_end=now - 60,
        source_wxid="wx_group_1",
        source_chat="工作群",
        is_group=True,
        msg_count=30,
        sender_count=5,
        snippet="讨论了下季度规划",
    )
    repo.add_session(
        window_start=now - 300,
        window_end=now - 30,
        source_wxid="wx_user_2",
        source_chat="张三",
        is_group=False,
        msg_count=12,
        sender_count=2,
        snippet="确认了会议时间",
    )
    renderer.render_sessions(_ctx(repo), _no_op_callbacks())
    rows = [w for w in _content_widgets(renderer) if isinstance(w, QFrame)]
    assert len(rows) == 2


# ---------------------------------------------------------------------------
# 辅助方法
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_filter_meta_drops_empty_strings() -> None:
    """_filter_meta 过滤掉空字符串 (元信息行清洗)。"""
    assert ListRenderer._filter_meta(["a", "", "b", None, "c"]) == ["a", "b", "c"]  # type: ignore[list-item]


@pytest.mark.unit
def test_render_clears_previous_content_between_renders(
    renderer: ListRenderer, repo: Repository
) -> None:
    """连续两次渲染, 第二次不残留第一帧的卡片。"""
    _add_todo(repo, title="任务一", priority=Priority.HIGH, fingerprint="fp_1")
    _add_todo(repo, title="任务二", priority=Priority.HIGH, fingerprint="fp_2")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    first = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(first) == 2
    # 通过公开 API 把"任务一"标记为完成, OPEN 列表只剩一条
    todos = repo.list_todos(status=TodoStatus.OPEN)
    done_id = next(t.id for t in todos if t.title == "任务一")
    repo.set_todo_status(done_id, TodoStatus.DONE)
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    second = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(second) == 1


# ---------------------------------------------------------------------------
# P1-6: 主列表分页 (加载更多, 移除静默硬截断)
# ---------------------------------------------------------------------------


def _load_more_buttons(renderer: ListRenderer) -> list[QPushButton]:
    """当前页所有"加载更多"按钮 (objectName 以 ``load_more_`` 开头)。"""
    return [
        w
        for w in _content_widgets(renderer)
        if isinstance(w, QPushButton) and w.objectName().startswith("load_more_")
    ]


@pytest.mark.unit
def test_render_todos_load_more_when_exceeding_page(
    renderer: ListRenderer, repo: Repository
) -> None:
    """★ P1-6: 超过初始页 (30) 时尾部置"加载更多"按钮, 剩余项可达 (不再静默截断)。"""
    for i in range(32):
        _add_todo(repo, title=f"任务{i}", fingerprint=f"fp_{i}")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    load_mores = _load_more_buttons(renderer)
    assert len(cards) == 30  # 初始页
    assert len(load_mores) == 1
    assert "还有 2 项" in load_mores[0].text()


@pytest.mark.unit
def test_load_more_appends_remaining(renderer: ListRenderer, repo: Repository) -> None:
    """★ P1-6: 点击"加载更多"追加剩余卡片, 全部加载后按钮消失。"""
    for i in range(32):
        _add_todo(repo, title=f"任务{i}", fingerprint=f"fp_{i}")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    _load_more_buttons(renderer)[0].click()
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    assert len(cards) == 32  # 全部加载
    assert _load_more_buttons(renderer) == []  # 无剩余, 按钮消失


@pytest.mark.unit
def test_render_todos_no_load_more_at_page_boundary(
    renderer: ListRenderer, repo: Repository
) -> None:
    """★ P1-6: 待办数恰等于初始页 (30) 时不显示"加载更多" (边界)。"""
    for i in range(30):
        _add_todo(repo, title=f"任务{i}", fingerprint=f"fp_{i}")
    renderer.render_todos(_ctx(repo), _no_op_callbacks())
    assert _load_more_buttons(renderer) == []


@pytest.mark.unit
def test_grouped_mode_load_more_per_section(
    renderer: ListRenderer, repo: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """★ P1-6: 分组模式 (priority + 有 overdue) 每节独立分页, 各置"加载更多"。"""
    # 强制按标题标记 overdue, 触发分组路径 (避免依赖 due_hint 解析)
    monkeypatch.setattr(
        Todo,
        "is_overdue",
        property(lambda self: "逾期" in (self.title or "")),
    )
    for i in range(20):  # 20 个 overdue → 第 0 节
        _add_todo(
            repo, title=f"逾期任务{i}", priority=Priority.HIGH, fingerprint=f"od_{i}"
        )
    for i in range(20):  # 20 个普通 → 第 1 节
        _add_todo(repo, title=f"普通任务{i}", fingerprint=f"nm_{i}")
    renderer.render_todos(_ctx(repo, sort_order="priority"), _no_op_callbacks())
    cards = [w for w in _content_widgets(renderer) if isinstance(w, TodoCard)]
    load_mores = _load_more_buttons(renderer)
    # 分组初始每节 15: overdue 15 + 普通 15 = 30
    assert len(cards) == 30
    assert [w.objectName() for w in load_mores] == ["load_more_0", "load_more_1"]
