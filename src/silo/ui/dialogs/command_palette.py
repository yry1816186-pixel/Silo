"""命令面板 (v4.0.0) — ⌘K / Ctrl+K 快速操作。

Linear / Notion / Raycast 风格的全局命令面板。模糊搜索:
- 动作 (刷新 / 切主题 / 打开设置 / 全部标已读 / 切密度)
- 导航 (切到 待办/文件/会话 tab)

特性:
- 模糊匹配 (子序列 + 连续匹配加权)
- 键盘优先: ↑↓ 选择, Enter 执行, Esc 关闭
- 无鼠标即可完成所有操作
- 主题感知 (palette 着色)
- 空查询时显示全部命令 (按分组)

用法::

    palette = CommandPalette(main_window, actions=action_list)
    palette.exec()  # 模态

主窗口在 Ctrl+K 快捷键里调用。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, Signal

if TYPE_CHECKING:
    from silo.ui.main_window import MainWindow
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from silo.ui.i18n import tr
from silo.ui.themes.manager import TOKENS, Palette, get_palette
from silo.ui.widgets.icon import IconLabel

if TYPE_CHECKING:
    pass

log = logging.getLogger(__name__)

__all__ = [
    "CommandAction",
    "CommandPalette",
    "build_main_window_actions",
    "fuzzy_score",
]


@dataclass(frozen=True, slots=True)
class CommandAction:
    """一条命令。

    Attributes:
        id: 唯一标识 (用于去重 / 日志)
        title: 主标题 (搜索匹配项)
        hint: 副标题 (说明 / 上下文)
        group: 分组 ("操作" / "导航" / "待办" / ...)
        icon: SVG 图标名 (可选)
        shortcut: 快捷键显示文本 (如 "Ctrl+R"), 可选
        run: 执行回调
        keywords: 额外搜索关键词 (标题之外)
    """

    id: str
    title: str
    run: Callable[[], None]
    group: str = "操作"
    hint: str = ""
    icon: str = ""
    shortcut: str = ""
    keywords: tuple[str, ...] = ()


def fuzzy_score(query: str, target: str) -> int:
    """模糊匹配评分 (子序列匹配)。

    返回:
        -1 = 不匹配; 0+ = 匹配分, 越高越靠前。
        连续匹配 / 前缀匹配 加权。
    """
    if not query:
        return 1
    q = query.lower()
    t = target.lower()
    if q in t:
        # 子串匹配: 越靠前 + 完整词匹配 分越高
        score = 100 - t.index(q) * 2
        if t.startswith(q):
            score += 50
        if q == t:
            score += 100
        return score
    # 子序列匹配
    qi = 0
    last_match = -2
    consecutive = 0
    score = 0
    for ti, ch in enumerate(t):
        if qi < len(q) and ch == q[qi]:
            if ti == last_match + 1:
                consecutive += 1
                score += 5 * consecutive  # 连续匹配加权
            else:
                consecutive = 0
                score += 1
            last_match = ti
            qi += 1
    if qi < len(query):
        return -1  # 未全部匹配
    return score


def build_main_window_actions(window: MainWindow) -> list[CommandAction]:
    """构造 MainWindow 命令面板的命令列表。

    把 action 定义从 main_window._open_command_palette (84 行) 拆出, 集中到
    CommandAction 定义旁边。命令的 ``run`` 回调引用 window 的方法 (运行时绑定,
    避免循环导入; window 仅作类型提示用 TYPE_CHECKING 保护)。

    这里有意访问 MainWindow 的私有 handler (``_open_quick_add`` 等), 故整函数豁免
    SLF001。
    """
    # ruff: noqa: SLF001
    return [
        CommandAction(
            id="quick-add",
            title=tr("新增待办"),
            hint=tr("手动记录一条事项"),
            group=tr("操作"),
            icon="plus",
            run=window._open_quick_add,
        ),
        CommandAction(
            id="refresh",
            title=tr("立即刷新"),
            hint=tr("重新拉取消息并分析"),
            group=tr("操作"),
            icon="refresh",
            shortcut="Ctrl+R",
            run=window._on_refresh_clicked,
        ),
        CommandAction(
            id="cycle-theme",
            title=tr("切换主题"),
            hint=tr("在深色/浅色/午夜之间循环"),
            group=tr("操作"),
            icon="palette",
            shortcut="Ctrl+T",
            run=window._cycle_theme,
        ),
        CommandAction(
            id="open-settings",
            title=tr("打开设置"),
            group=tr("操作"),
            icon="settings",
            run=window._open_settings,
        ),
        CommandAction(
            id="open-ai",
            title=tr("打开 AI 助手"),
            group=tr("操作"),
            icon="brain",
            run=window._open_ai_assistant,
        ),
        CommandAction(
            id="goto-todos",
            title=tr("待办"),
            hint=tr("切换到待办标签页"),
            group=tr("导航"),
            icon="list-checks",
            shortcut="Ctrl+1",
            run=lambda: window._tabbar.setCurrentIndex(window._TAB_TODO),
        ),
        CommandAction(
            id="goto-files",
            title=tr("文件"),
            hint=tr("切换到文件标签页"),
            group=tr("导航"),
            icon="paperclip",
            shortcut="Ctrl+2",
            run=lambda: window._tabbar.setCurrentIndex(window._TAB_FILE),
        ),
        CommandAction(
            id="goto-sessions",
            title=tr("会话"),
            hint=tr("切换到会话标签页"),
            group=tr("导航"),
            icon="message-square",
            shortcut="Ctrl+3",
            run=lambda: window._tabbar.setCurrentIndex(window._TAB_SESSION),
        ),
        CommandAction(
            id="focus-search",
            title=tr("搜索待办"),
            hint=tr("聚焦搜索框"),
            group=tr("导航"),
            icon="search",
            shortcut="Ctrl+F",
            run=window._search.setFocus,
        ),
    ]


class CommandPalette(QDialog):
    """命令面板对话框 (⌘K)。

    Signals:
        executed(CommandAction): 命令执行后发出 (供主窗口刷新 / 关闭面板)
    """

    executed = Signal(object)  # CommandAction

    def __init__(
        self,
        parent: QWidget,
        actions: list[CommandAction],
        *,
        palette: Palette | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("commandPalette")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self._actions = actions
        self._palette = palette or get_palette("light")
        self._filtered: list[CommandAction] = []

        self.setMinimumWidth(520)
        self.setMaximumWidth(640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # 搜索框
        self._search = QLineEdit()
        self._search.setPlaceholderText(tr("输入命令或搜索…"))
        self._search.setClearButtonEnabled(True)
        self._search.setObjectName("commandSearch")
        self._search.setContentsMargins(TOKENS.sp_3, TOKENS.sp_3, TOKENS.sp_3, TOKENS.sp_2)
        self._search.textChanged.connect(self._on_search_changed)
        layout.addWidget(self._search)

        # 结果列表
        self._list = QListWidget()
        self._list.setObjectName("cmdList")
        self._list.setItemAlignment(Qt.AlignmentFlag.AlignLeft)
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # 焦点留在搜索框
        self._list.itemActivated.connect(self._on_item_activated)
        self._list.setMaximumHeight(360)
        layout.addWidget(self._list)

        # 底部提示
        hint_bar = QFrame()
        hint_layout = QHBoxLayout(hint_bar)
        hint_layout.setContentsMargins(TOKENS.sp_3, TOKENS.sp_2, TOKENS.sp_3, TOKENS.sp_2)
        hint = QLabel(tr("↑↓ 选择   ↵ 执行   esc 关闭"))
        hint.setObjectName("faint")
        hint_layout.addWidget(hint)
        hint_layout.addStretch()
        self._count_label = QLabel("")
        self._count_label.setObjectName("faint")
        hint_layout.addWidget(self._count_label)
        layout.addWidget(hint_bar)

        self._refresh("")
        self._search.setFocus()

    def _on_search_changed(self, text: str) -> None:
        self._refresh(text)

    def _refresh(self, query: str) -> None:
        """根据查询重新计算并填充结果列表。"""
        scored: list[tuple[int, CommandAction]] = []
        for action in self._actions:
            # 标题 + 关键词 都参与匹配, 取最高分
            candidates = [action.title, *action.keywords]
            best = max((fuzzy_score(query, c) for c in candidates if c), default=-1)
            if best >= 0:
                scored.append((best, action))
        # 按分组稳定排序, 再按分数
        group_order = {"导航": 0, "操作": 1, "待办": 2, "视图": 3}
        scored.sort(key=lambda x: (-x[0], group_order.get(x[1].group, 9), x[1].title))
        self._filtered = [a for _, a in scored]

        self._list.clear()
        last_group = ""
        for action in self._filtered:
            if action.group != last_group:
                last_group = action.group
                header = QListWidgetItem(action.group)
                header.setFlags(Qt.ItemFlag.NoItemFlags)  # 不可选的分组标题
                self._list.addItem(header)
            item = QListWidgetItem()
            widget = _CommandItemWidget(action, palette=self._palette)
            item.setSizeHint(widget.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, action.id)
            self._list.addItem(item)
            self._list.setItemWidget(item, widget)

        self._count_label.setText(tr("{n} 条结果").format(n=len(self._filtered)))
        if self._filtered:
            # 选中第一条可选项
            for i in range(self._list.count()):
                it = self._list.item(i)
                if it.flags() & Qt.ItemFlag.ItemIsSelectable:
                    self._list.setCurrentRow(i)
                    break

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        action = self._find_action_by_id(item.data(Qt.ItemDataRole.UserRole))
        if action is not None:
            self._run(action)

    def _find_action_by_id(self, action_id: object) -> CommandAction | None:
        if not isinstance(action_id, str):
            return None
        return next((a for a in self._filtered if a.id == action_id), None)

    def _run(self, action: CommandAction) -> None:
        try:
            action.run()
        except Exception:
            log.exception("命令执行失败: %s", action.id)
        self.executed.emit(action)
        self.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.reject()
            return
        if key == Qt.Key.Key_Down:
            self._move_selection(1)
            return
        if key == Qt.Key.Key_Up:
            self._move_selection(-1)
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            row = self._list.currentRow()
            if row >= 0:
                item = self._list.item(row)
                if item and (item.flags() & Qt.ItemFlag.ItemIsSelectable):
                    self._on_item_activated(item)
                    return
        super().keyPressEvent(event)

    def _move_selection(self, delta: int) -> None:
        """在可选 item 间移动 (跳过分组标题)。"""
        n = self._list.count()
        if n == 0:
            return
        cur = self._list.currentRow()
        i = cur if cur >= 0 else 0
        for _ in range(n):
            i = (i + delta) % n
            it = self._list.item(i)
            if it and (it.flags() & Qt.ItemFlag.ItemIsSelectable):
                self._list.setCurrentRow(i)
                self._list.scrollToItem(it)
                return


class _CommandItemWidget(QWidget):
    """单条命令项 widget (图标 + 标题/副标题 + 快捷键)。"""

    def __init__(
        self, action: CommandAction, *, palette: Palette, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("cmdItem")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(TOKENS.sp_3, TOKENS.sp_1, TOKENS.sp_3, TOKENS.sp_1)
        layout.setSpacing(TOKENS.sp_2)

        if action.icon:
            import contextlib

            with contextlib.suppress(Exception):  # 图标缺失不崩, 仅跳过图标
                icon_lbl = IconLabel(action.icon, size=TOKENS.icon_md, palette=palette)
                layout.addWidget(icon_lbl)

        text_col = QVBoxLayout()
        text_col.setSpacing(0)
        title = QLabel(action.title)
        title.setObjectName("cmdItemTitle")
        text_col.addWidget(title)
        if action.hint:
            hint = QLabel(action.hint)
            hint.setObjectName("cmdItemHint")
            text_col.addWidget(hint)
        layout.addLayout(text_col, 1)

        if action.shortcut:
            sc = QLabel(action.shortcut)
            sc.setObjectName("cmdItemShortcut")
            layout.addWidget(sc)
