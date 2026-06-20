# 设计: 从 MainWindow 拆出渲染层 (ui/list_renderer.py)

**日期**: 2026-06-20
**版本**: 4.1.0 → 4.2.0 (渐进式重构第一步)
**作者**: brainstorming session
**状态**: 待批准

## 背景与动机

`ui/main_window.py` 是 1522 行的上帝对象 (52 方法), 8 个职责簇混在一起。
本次只拆**渲染层**这一簇 (~400 行, 最大块), 作为渐进式重构的第一步。
拆完 MainWindow 立即瘦约 30%, 为后续拆 UI 构建层 / 离线监控 / 概览面板铺路。

## 范围 (本次只做这些)

### 搬出的方法 (→ `ui/list_renderer.py`)

| 当前位置 | 方法 | 行数 | 职责 |
|---|---|---|---|
| L1028 | `_render_todos` | 83 | 待办列表渲染 (筛选/搜索/排序/分组/空态) |
| L1112 | `_add_todo_card` | 16 | 单个待办卡片接线 |
| L1129 | `_on_postpone` | 3 | 推迟回调 |
| L1135 | `_render_files` | 17 | 文件列表渲染 |
| L1153 | `_make_file_row` | 69 | 文件行 widget 构造 |
| L1223 | `_on_file_action` | 9 | 文件操作回调 |
| L1235 | `_render_sessions` | 44 | 会话列表渲染 |
| L1282 | `_make_meta_row` | 51 | 会话元信息行 |
| L1335 | `_filter_meta` | 2 | 元信息过滤 helper |
| L993 | `_add_empty_state` | 13 | 空态 widget |
| L1011 | `_add_offline_banner` | 14 | 离线 banner |
| L990 | `_add_section` | 2 | 分节标题 |
| L986 | `_add_widget_to_list` | 3 | widget 入列表 |
| L968 | `_clear_list` | 9 | 清空列表 |
| L978 | `_delete_sublayout` | 7 | 删子布局 |
| L964 | `_current_content_layout` | 3 | 取当前布局 |
| **合计** | | **~395** | |

辅助方法 `_refresh_display_impl` (L943, 20 行) 是渲染总分发 (按 tab 选 _render_*),
**留在 MainWindow**, 因为它还负责 `_update_overview()` 和状态栏计数 (非渲染职责),
但改成委托给 `self._renderer.render_*(ctx, cb)`。

### 留在 MainWindow 的

- 所有 `_build_*` (下一轮拆 UI 构建层)
- `_refresh_display` / `_refresh_display_impl` 改为委托 `self._renderer.render_*(ctx, cb)`
- 所有状态字段 (`_wechat_offline` / `_search_text` / `_sort_order` / `_priority_filter`)
- 信号定义 (`todo_action` / `file_action`)
- `_open_quick_add` / `_on_refresh_clicked` / `_launch_wechat_from_ui` (回调用)

## 架构设计

### 核心思路: `ListRenderer` 类 + `RenderContext` 数据包

渲染逻辑的输入是**纯数据** (todos/files/sessions + 当前视图状态), 输出是
**把 widget 挂到目标 layout**。用一个显式的 context 对象打包所有依赖,
renderer 不再持有 MainWindow 引用, 避免循环耦合。

**关键结构事实** (核对源码确认): 列表区是 `QStackedWidget` (`self._stack`),
每 tab 一页, 每页是带 `content_layout` 的 scroll area。`_current_content_layout()`
返回当前页的 layout。所以 renderer 必须持有 `self._stack` 引用 (而不是单个 layout),
自己实现 `_current_content_layout()` 取当前页。

```python
# ui/list_renderer.py

@dataclass(frozen=True, slots=True)
class RenderContext:
    """一次渲染所需的全部输入。"""
    repo: Repository
    palette: Palette
    wechat_offline: bool
    search_text: str
    sort_order: str
    priority_filter: str

@dataclass(slots=True)
class RenderCallbacks:
    """用户操作回路由 MainWindow 实现。"""
    on_clear_filters: Callable[[], None]
    on_refresh_clicked: Callable[[], None]
    on_launch_wechat: Callable[[], None]
    on_open_quick_add: Callable[[], None]

class ListRenderer(QObject):
    """列表区渲染器: 待办 / 文件 / 会话三 tab 的渲染逻辑集中点。

    继承 QObject 是为了持有 Signal (PySide6 Signal 是 QObject 描述符,
    只能在 QObject 子类的类体里声明, 不能在 dataclass 或普通类里用)。
    持有 self._stack (QStackedWidget) 而非单个 layout, 因为每 tab 有独立页。
    """

    # 信号在类体声明 (PySide6 要求), MainWindow connect 到自己的 handler
    todo_action = Signal(int, str)
    file_action = Signal(int, str)

    def __init__(self, stack: "QStackedWidget", toast_host: "ToastHost"):
        super().__init__()
        self._stack = stack
        self._toast = toast_host

    def render_todos(self, ctx: RenderContext, cb: RenderCallbacks) -> None: ...
    def render_files(self, ctx: RenderContext, cb: RenderCallbacks) -> None: ...
    def render_sessions(self, ctx: RenderContext, cb: RenderCallbacks) -> None: ...

    # 私有 helper (从 MainWindow 整体搬迁, 实现不改):
    #   _current_content_layout / _clear_list / _delete_sublayout /
    #   _add_widget_to_list / _add_section / _add_empty_state /
    #   _add_skeletons / _add_offline_banner / _add_todo_card /
    #   _make_file_row / _make_meta_row / _filter_meta
    #   _on_postpone / _on_file_action (toast 反馈留这里, 落库 emit 信号)

class MainWindow(QMainWindow):
    def __init__(self, ...):
        ...
        self._renderer = ListRenderer(
            stack=self._stack,
            toast_host=self._toast_host,
        )
        self._renderer.todo_action.connect(self._on_todo_action)
        self._renderer.file_action.connect(self._on_file_action)

    def _refresh_display_impl(self):
        idx = self._stack.currentIndex()
        ctx = RenderContext(
            repo=self.repo, palette=self.palette,
            wechat_offline=self._wechat_offline,
            search_text=self._search_text, sort_order=self._sort_order,
            priority_filter=self._priority_filter,
        )
        cb = RenderCallbacks(
            on_clear_filters=self._clear_filters,
            on_refresh_clicked=self._on_refresh_clicked,
            on_launch_wechat=self._launch_wechat_from_ui,
            on_open_quick_add=self._open_quick_add,
        )
        if idx == self._TAB_TODO:
            self._renderer.render_todos(ctx, cb)
        elif idx == self._TAB_FILE:
            self._renderer.render_files(ctx, cb)
        else:
            self._renderer.render_sessions(ctx, cb)
        self._update_overview()
        # 状态栏计数更新留在 MainWindow (非渲染职责)
```

### 为什么是 RenderContext + RenderCallbacks 而不是传 self

| 方案 | 优点 | 缺点 |
|---|---|---|
| 传 `self` (MainWindow) | 改动最小 | renderer 仍能摸到 MainWindow 一切, 没真正解耦 |
| **RenderContext + Callbacks** ✅ | 显式契约, renderer 可独立测试, MainWindow 改动不波及渲染 | 多写两个 dataclass |
| 全静态函数 | 最解耦 | 信号 emit / toast 难处理, 需大量参数 |

选第二个: **显式契约的价值 > 多两个 dataclass 的成本**。
renderer 既能被 MainWindow 持有, 也能在测试里直接 new 出来喂假数据验证渲染输出。

## 关键决策

1. **Layout 所有权不变**: `content_layout` 仍在 MainWindow 构建, 只是传引用给 renderer。
   renderer 往里 add/remove widget, 不拥有 layout 生命周期。
2. **信号方向**: renderer 持有 `todo_action` / `file_action` 信号, MainWindow
   connect 到自己的 handler。_on_postpone / _on_file_action 的 toast 反馈
   逻辑**留在 renderer** (因为它持有 toast_host), 但落库动作 emit 给 MainWindow。
3. **TodoCard / file_row / meta_row 内部构造**: 全部搬进 renderer, MainWindow
   不再 import TodoCard 等渲染专用 widget。
4. **`_current_content_layout` 的 tab 切换布局逻辑**: 搬进 renderer 的
   `_clear_list`, renderer 内部知道怎么清自己持有的 layout。

## 测试策略 (重点)

渲染层 0% 覆盖是当前最大风险。本次拆分**顺便补测试**:

1. **单元测试 `tests/unit/ui/test_list_renderer.py`** (新建):
   - `render_todos` 空态/有数据/筛选/搜索/排序/逾期分组 — 用临时 Repository
     喂假 todos, 断言 layout 里 widget 数量 / 类型
   - `render_files` 空态/有数据
   - `render_sessions` 空态/有数据
   - `RenderCallbacks` 被正确触发 (用 mock)
2. **回归**: 现有 `tests/unit/ui/test_main_window.py` (如有) 必须全绿,
   确保接线没断。MainWindow 本身的渲染行为不变, 只是委托给 renderer。
3. **烟测**: 启动 UI (已有 fixture), 三个 tab 切换 + 刷新 + 搜索正常。

`pytest-qt` 已是 dev 依赖, 用 `qtbot` fixture 操作 widget。

## 验证标准 (本步完成的定义)

- [ ] `ui/list_renderer.py` 存在, 行数 ~400
- [ ] `ui/main_window.py` 从 1522 行降到 ~1150 行以下
- [ ] `tests/unit/ui/test_list_renderer.py` 覆盖 render_todos/files/sessions 核心路径
- [ ] 全量 `pytest` 仍 571+ passed (新增的 renderer 测试额外 +N)
- [ ] `ruff check` 全绿
- [ ] 手动烟测: 启动 UI, 三 tab 切换/刷新/搜索/筛选无回归
- [ ] **一个 commit**, message: `refactor(ui): 拆出渲染层 ListRenderer (main_window 1522→~1150)`

## 风险与回滚

- **风险**: 信号接线错位 → 操作无响应。缓解: 渲染层信号名保持 `todo_action` / `file_action`
  不变, MainWindow connect 逻辑对照原 emit 点逐个核对。
- **风险**: layout 引用混乱 → widget 不显示。缓解: `_clear_list` 逻辑整体搬迁,
  不改实现, 只改持有者。
- **回滚**: 单 commit, 任何问题 `git revert <hash>` 即恢复 1522 行原状。渐进式
  一步一提交的设计保证本步失败不影响 4.1.0 基线。

## 不在本次范围 (明确排除)

- 拆 UI 构建层 (`_build_*`) — 下一轮
- 拆离线监控 (`_OfflineProbe` + 离线状态) — 下一轮
- 拆概览面板 (`_update_overview` / `_overview_health`) — 下一轮
- themes/manager.py 1105 行 — 另一个独立重构, 不在 main_window 系列
- app.py / analyzer.py / repository.py 拆分 — 后续独立 spec

## 后续路线 (本 spec 之后)

按独立性 + 风险排序:

1. ✅ **渲染层** (本 spec, 4.2.0) — 已完成, main_window 1522→1167
2. ✅ **辅助组件类** (4.3.0) — 已完成, 6 个自包含类拆至 ui/_main_helpers.py, →1059
3. ✅ **命令面板 action 列表** (4.4.0) — 已完成, build_main_window_actions 集中定义, →982
4. ⏸️ **UI 构建层 / dialog 接线 / 离线状态机** — 评估后决定**不拆**:
   这些方法 (`_build_*` / `_open_*` / `_set_offline`) 与 self 深度耦合 (写
   self.palette / self.theme_name / self.repo, 调 self._apply_theme / _refresh_display),
   强行提取只会增加间接层而无真正解耦, 边际收益递减。当前 main_window 982 行
   已是合理规模 (核心是 __init__ 109 行 + 事件路由 + 生命周期)。

**结论**: 三步拆分共移出 ~640 行, main_window 1522→982 (-35%), 拆出的模块
(list_renderer / _main_helpers / command_palette factory) 全部可独立单测,
UI 测试从 0 起步新增 24 个。架构目标达成, 停在此处。
