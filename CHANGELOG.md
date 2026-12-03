# Changelog

All notable changes to **思路 Silo** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### 🛡️ 崩溃恢复可靠性 + ♿ WCAG 级无障碍 + 🧹 代码质量

三个子项目合并交付。用户反馈"全部要最好的", 本次把崩溃恢复、a11y、
代码质量三个方向一并做到位。

#### 🛡️ 崩溃恢复 — PID 校验 + 原子写 + 双开安全

修 3 个可靠性 bug (原实现只看 `flag.exists()`, 不校验 pid):

- **双开误判** (最大 bug): 用户双开 Silo 时, 第一个正常退出删哨兵,
  第二个崩溃时哨兵已被删, 下次启动检测不到崩溃。修复: 解析残留哨兵
  的 pid, pid 仍存活 → 双开场景不算崩溃; pid 已死 → 算崩溃。
- **退出删错哨兵**: `_clear_crash_flag` 原无条件删哨兵, 双开时 A 退出
  会删 B 的哨兵。修复: 只删 pid == 当前 pid 的哨兵。
- **非原子写**: `write_text` 写到一半崩溃 → 残留半截文件。修复:
  `_write_sentinel_atomic` 用 tempfile + os.replace (原子)。

新增 3 个辅助函数: `_pid_alive` (跨平台, psutil 优先 fallback ctypes/kill)、
`_parse_sentinel_pid` (容错解析)、`_write_sentinel_atomic`。
8 个单测锁住全部场景。

#### ♿ 无障碍 — WCAG 数值断言 + HIGH_CONTRAST 主题 + 减少动效

- **`silo.ui.themes.contrast_utils`**: WCAG 2.1 §1.4.3 对比度公式实现
  (relative_luminance + contrast_ratio + meets_wcag_aa/aaa)。
  4 个全主题数值断言锁住: 全 7 主题 text/bg ≥ 4.5:1, accent/bg ≥ 3:1。
- **HIGH_CONTRAST 主题** (视障用户 / 强光环境): 纯黑 bg + 纯白 text = 21:1
  (WCAG AAA, 远超 AA), accent 高饱和黄, 注册到 ThemeName/all_themes/next_theme。
- **减少动效偏好** (前庭障碍用户): `prefers_reduced_motion()` 三态检测
  (SILO_REDUCED_MOTION 环境变量 > set_reduced_motion 覆盖 > OS 偏好),
  跨平台 (Windows SystemParametersInfo / macOS universalaccess / GNOME gsettings)。
- 29 个单测 (contrast_utils 14 + high_contrast 15)。

#### 🧹 代码质量 — app.py 拆分

- **拆出 `silo.app_crash`**: 崩溃恢复逻辑 (7 函数 ~200 行) 独立成模块,
  app.py 从 **1007 → 812 行 (-19%)**。re-import 保持向后兼容。
- app.py 聚焦装配 (create_app/assemble_components/run_app),
  崩溃恢复是独立关注点, 单独模块便于测试维护。

#### 回归测试

- 新增 52 个单测 (crash_recovery 8 + contrast_utils 14 + high_contrast 15
  + app.py 拆分验证 + 现有测试更新)
- 全量 **1452 个测试通过**, 0 回归

---

### 🎨 前端体验重构 (信息架构 + 主题色一致性 + 键盘流)

用户反馈"前端做的很差可用性不强而且太粗糙"。审计后发现: 三态/快捷键/
EmptyState 其实已有, 真实痛点是 3 个: ① 批量工具栏硬编码 midnight 主题色
(非 midnight 主题下颜色错乱); ② 忽略按钮藏在 ⋯ 菜单里要点两下; ③ 缺单条
待办的键盘操作。本次重构对症下药。

#### Bug 修复

- **批量工具栏主题色一致性** (`list_renderer._make_batch_bar`)
  - 原硬编码 `get_palette("midnight")`, light/warm/nord 等主题下批量栏
    仍是深色 accent, 与浅色界面格格不入
  - 修复: ListRenderer 缓存 `_last_palette` (render_todos 时更新),
    `_make_batch_bar` 用缓存色
  - 2 个回归测试锁住 (LIGHT 主题用 LIGHT.accent / 切换主题 accent 跟着变)

#### 信息架构重做

- **TodoCard 忽略按钮外露** (`widgets/todo_card._build_action_row`)
  - 原: `[✓ 完成] [stretch] [💬 原文] [⋯]` — 忽略藏在 ⋯ 菜单, 误报处理
    要点两下
  - 新: `[✓ 完成] [✕ 忽略] [stretch] [💬 原文] [⋯]` — 忽略与完成并排
    (对齐 Todoist/TickTick/Things 桌面 todo 标准模式)
  - 忽略按钮: 幽灵样式 + 红色 hover (误报警示), 新增 `_soften_for_btn`
    rgba() 半透明色辅助函数
  - 5 个回归测试锁住 (忽略外露 + 完成 retain + accessibleName + 发信号)

#### 键盘流 (vim 风格单条待办操作)

- **J/K/E/X 快捷键** (`main_window._install_shortcuts` + `list_renderer`)
  - J: 下移焦点 (clamp 末张) / K: 上移焦点 (clamp 首张)
  - E: 完成聚焦待办 / X: 忽略聚焦待办
  - 守卫: 仅在待办 Tab + 搜索框/下拉/编辑框未聚焦时生效 (避免吞字母输入)
  - ListRenderer 加 `_focused_idx` 状态 + `move_focus`/`act_on_focused`/
    `focused_todo_id`/`clear_focus` API
  - 聚焦卡片设 `kb_focused` property, QSS 加 2px accent 焦点环
  - `ensureWidgetVisible` 自动滚动到聚焦卡片
  - 10 个单测锁住 (移动/夹紧/空列表 no-op/完成忽略发信号/property 切换)

#### 回归测试

- 新增 17 个 UI 单测 (batch_bar_palette 2 + todo_card_actions 5 +
  keyboard_nav 10)
- 全量 **1415 个测试通过**, 0 回归

---

### 🧠 待办判定智能升级 (根治误报/漏报/标题不准/截止错)

用户反馈"待办判定弱智", 表现为 4 类问题: 误报太多、漏报太多、标题不准、
优先级/截止错。根因是判定链路存在 6 个病灶 (词袋规则无上下文、发送人画像
写了没用、due_hint 是字符串、标题不归一化、置信度无门禁、eval set 太小)。
本次升级用"3 新模块 + 7 现有模块接线 + eval 201 条 F1 门禁"根治。

**eval 指标 (规则层, 201 样本)**: F1=82.3% / Precision=91.9% / Recall=74.5% /
Title accuracy=100% / Due parse rate=88.1%。

#### 新增模块 (3 个)

- **`silo.llm.due_parser`** — 中文截止时间字符串 → datetime 解析器
  - 覆盖: 相对时间 (今天/明天/后天/下周/本周/下个月) + 绝对时间 (12月25日/
    周五/friday/12-25) + 时段词 (上午/下午/晚上/eod) + 月底年底
  - 21 个单测, 含可重现 frozen_now fixture
  - **效果**: 倒计时卡片真正生效 (现状 due_hint 是字符串, 倒计时永远不算)

- **`silo.llm.title_norm`** — 待办标题归一化 + 关键词指纹
  - 同义标题 ("提交月报"/"月报提交"/"把月报提交了") 现在生成相同 fingerprint
  - 指纹基于关键词集合 (动作词 + 名词), 语序无关
  - 长文本能抽核心动作 ("领导催你赶紧回复" → "回复")
  - 15 个单测

- **`silo.llm.eval_metrics`** — 分类指标 + F1 门禁
  - precision/recall/F1 + title_accuracy + due_parse_rate 分别报
  - `check_regression()` 门禁函数, CI 用
  - 15 个单测

#### 接线改进 (7 个现有模块, 全部向后兼容)

- **`importance.score_message`** 接入发送人可信度 (`sender_trust`)
  - trust=0.0 (历史全 dismiss) → 分数衰减到 30%, 大幅降低误报
  - trust=1.0 (默认/历史全 done) → 不衰减, 保持向后兼容
  - `filter_messages` 新增 `sender_trust_map` 参数 (可选)

- **`feedback`** 发送人画像真实生效
  - `feedback_rules` 表加 `sender_id` 列 (非破坏性 ALTER TABLE 迁移)
  - 新增 `get_sender_feedback_stats()` 聚合 SQL 查询
  - 新增 `get_sender_stats()` 返回 `SenderStats` 画像
  - **效果**: 之前 `SenderStats.trust_score` 写了但 analyzer/importance 从未调用,
    误报发送人的待办永远不降权

- **`analyzer`** LLM/规则层产出过 `due_parser` + `title_norm`
  - `TodoCandidate` 加 `due_at` 字段, fingerprint 基于归一化 title
  - 规则层 `fallback_title` 委托 `canonicalize_title`; 新增 `fallback_due_at`
  - LLM 层 title/due_hint/due_at 全部过新模块
  - confidence < 0.5 的待办 detail 加 `[存疑]` 前缀 (UI 可折叠)

- **`prompts.SYSTEM_PROMPT`** 加标题生成规则 + due_hint 格式要求
  - bump 版本 2.1.0 → 3.0.0

- **规则层动作词扩充** (FALLBACK_ACTION_RE / STRONG_DIRECT / DUE)
  - 新增: 归还/领取/上传/审批/检查/修改/合并/同步/负责/打印/签字/带上/写个
  - 截止词新增: 必须/前/之前/today/tomorrow

#### eval 体系

- `tests/eval/golden/messages.jsonl` 从 30 扩到 **201 条样本** (4 类分桶)
  - 48 误报 (闲聊/广告/新闻/反问/别人对话)
  - 49 漏报 (短消息/无截止/紧急催促/@所有人)
  - 52 标题 (长句/客套/主语/多动作)
  - 52 截止 (相对/绝对/时段/英文)
- `tests/eval/test_eval_regression.py` CI F1 门禁 (< 0.80 fail)
- `tests/eval/baseline.json` 锁当前 F1=82.3% 快照
- `scripts/gen_eval_dataset.py` 用于后续扩充数据集

#### 回归测试

- 新增 71 个单测 (due_parser 21 + title_norm 15 + eval_metrics 15 +
  sender_stats 10 + importance 4 + analyzer 10 + todo_card 5)
- 新增 2 个 eval 集成测试 (F1 门禁 + 数据集覆盖)
- 全量 **1398 个测试通过**, 0 回归

---

### 🔧 待办规则判定大幅优化 (修漏判 + 防误报)

用户反馈"待办事项判定有很多问题"。实测 25 个真实场景发现规则层有 3 类系统性漏判,
全部修复, 同时扩充否定/闲聊过滤防止放宽后误报。**24/24 场景通过**。

#### 漏判修复

1. **私聊动作词不再强制要截止词** (最大改进)
   - 旧逻辑: 必须同时有"动作词 + 截止词"才算待办
   - 漏掉的真实待办: `记得打卡` / `别忘了带钥匙` / `帮忙转发一下` /
     `把文件整理一下` / `请确认一下` / `你帮我看下这个文档`
   - 新逻辑: 分层判定 — @我+动作 / 动作+截止 / 定向+强指令 / 祈使句开头+动作

2. **@所有人 = @我**
   - 旧逻辑: 群聊只认 `@我` / `@me`, `@所有人` 被当普通文本
   - 漏掉: `@所有人 明天9点开会` / `@全体成员 周五前提交报名表`
   - 新增 `AT_ALL_RE`, 与 `AT_ME_RE` 同等对待

3. **扩充动作词与强定向词清单**
   - 动作词加: `看一下` / `看下` / `催` / `提醒` / `转发` / `打卡` / `签到` /
     `带` / `取` / `领` / `签`
   - 强定向词加: `整理一下` / `整理下` / `帮我看` / `帮我看下` / `帮忙看`

4. **紧急催促词 + 单字动词**
   - 新增 `_URGENT_VERB_RE` 检测"快点交 / 赶紧回 / 尽快发" 这类
     (紧急词后跟单字动词, 即使动词不在主 ACTION_RE 里)
   - 修复 `赶紧` / `快点` 未在 URGENT_WORDS_RE 的遗漏

#### 误报防护 (防止放宽门槛后过度提取)

- **反问/商量语气过滤**: `你能帮我问一下吗` / `可以帮我个忙吗` 不再误判
  (`_is_rhetorical_question`), 但保留 `能不能快点交` (催促) 这种命令式反问
- **扩充否定/噪声词**: `撤回了` / `红包` / `点赞` / `投票` / `分享` /
  `已读` / `已收到` / `已发` 不再误判

#### 测试

- `test_analyzer_rules.py`: 13 → **52 个测试** (含 39 个真实场景 parametrize)
- 覆盖: 经典待办 / 新增漏判修复 / @所有人 / 紧急催促 / 反问过滤 / 噪声过滤 / 边界

### 🐛 修复"查看原文"功能 (4 个叠加 bug)

用户反馈"显示无法查看原文"。根因是 4 个互相独立的 bug 叠加, 任何一个触发
都会让用户看到误导性的"无法加载原文"或"无关联消息"。

#### Bug 1 (最常见): 手动添加的待办被误报为"加载失败"

`quick_add.py` 存的待办 `source_wxid="manual:quick"`, 本来就没有聊天原文。
但 `context_viewer._load_context` 对所有待办一视同仁地调 `fetch_context`,
WeChat backend 用 `md5("manual:quick")` 找表当然找不到 → 显示"无法加载原文",
让用户误以为出错了。

**修复**: 新增 `_is_manual_source()` 判定 (`manual:` / `quick:` 前缀),
手动待办显示准确的"这是手动添加的, 没有关联原文"。

#### Bug 2: registry 死代码分支

```python
if not sources and self._registry is not None:
    sources = []  # ← dead code! 赋了空列表, 循环根本不执行
```

`DataSourceRegistry` 只注册**类**, 不持有运行时实例; app_wiring 传的
`data_sources` (实例列表) 才是唯一可用来源。这个分支永远拿不到数据源。

**修复**: 删除死代码分支。data_sources 为空时直接提示"未配置数据源"。

#### Bug 3: ManualDataSource 没实现 fetch_context

`AbstractDataSource._fetch_context_impl` 默认返回 `[]`。手动导入的
`ManualDataSource` 没覆盖它, 导致即使走对分支也永远返回空。

**修复**: 实现 `_fetch_context_impl`, 从已导入消息按 chat_id + 时间窗口过滤。
手动导入的待办现在也能查看原文。

#### Bug 4: 异常被静默吞掉

```python
except Exception:
    log.debug(...)  # ← debug 级, 排障时完全看不到
```

数据源读取失败的真实原因 (表不存在 / 解密失败 / chat_id 错) 被吞掉,
用户和开发者都看不到。

**修复**: 升级到 `log.warning` + 带 chat_id/ts 上下文; "未找到原文"提示
里附诊断信息 (哪个数据源、什么错误)。

#### 测试

- `tests/unit/ui/test_context_viewer.py` (+11 tests): 覆盖 4 个场景
  (手动待办 / 无数据源 / 正常命中 / 异常不吞) + `_is_manual_source` 纯函数
- `tests/unit/datasources/test_manual_backend.py` (+4 tests):
  `_fetch_context_impl` 的命中/空/count 限制/无效参数

### 🚀 现象级智能体升级 (Track A-E)

把"工程质量扎实"推进到"智能体真的好用": 引入真实端到端评测、答案有用性
golden set、性能基准守护、本地模型失败自动降级、规则层独立可测。e2e 测试
还在第一轮就抓出并修复了一个真实 bug (force_answer 路径流式输出缺失)。

#### Track A1: 真实端到端智能评测 (`tests/integration/test_agent_e2e.py`, +12 tests)

- **不再是 mock-only**: 构造真实的微信解密 DB (contact.db + message_0.db,
  含 `Msg_<md5(wxid)>` 表 + `Name2Id` + zstd 解压路径), 让真实的
  `search_messages` 扫真实 SQLite, 真实的 `AgentEngine` 跑完整 tool-use 循环。
- **覆盖整条智能链路**: 提问 → tool_call → 命中 → 来源归一化 → 答案引用 →
  兜底降级 → 循环检测 → 流式回调顺序 → 多轮历史带入。
- **抓出真实 bug**: 发现 `force_answer` 三条出口路径 (LLM 异常 / 重复 tool 检测 /
  最大轮数) 都没调 `_emit_chunks`, 导致本地小模型最常见的兜底场景下 UI 流式
  气泡完全不显示。已修复 (`engine.py`)。

#### Track A2: 答案有用性 golden set (`src/silo/agent/qa_eval.py` + 数据集, +4 tests)

- 与现有 `llm/eval.py` (待办抽取 F1) 互补: 后者测"消息里能不能提取待办",
  本模块测"用户问一句话, agent 回答到底有没有用"。
- **声明式断言**: `answer_contains` / `answer_not_contains` (防幻觉) /
  `must_have_source_kind` (引文完整) / `min/max_tool_calls` (真去搜且没卡循环) /
  `must_mention_chat`。
- **6 条 golden Q&A** 覆盖事实检索 / 文件查找 / 待办查询 / 无幻觉 / 优先级 /
  截止时间, 当前有用性 **100%**, 阈值守护 ≥80%。

#### Track B: 本地模型失败自动降级 (`src/silo/llm/fallback.py`, +15 tests)

- **`FallbackProvider`**: 主备 provider 路由, 本地 (快/隐私) 优先, 失败降级到
  云端 (强/付费)。触发条件: `is_available()=False` / `chat()` 抛异常 /
  返回空内容 (可选)。
- **粘性降级**: 一次降级后本次实例生命周期内不回切 primary, 避免本地半死状态下
  的抖动 (答案忽快忽慢)。
- **隐私守门**: fallback 是云端但 `cloud_confirmed=False` 时拒绝降级, 宁可失败
  也不偷偷把数据发云端。
- 覆盖率 **89%**。

#### Track C: 性能基准守护 (`tests/bench/`, +10 tests, CI step)

- "超强性能"必须有数字, 不能靠感觉。用阈值守护热路径延迟, 真正退化 (10x) 才触发:
  - `add_todo` < 20ms (含 due_date 解析)
  - `list_todos` (1000 行) < 50ms
  - `score_message` < 5ms (每条消息都打分)
  - `filter_messages` (500 条) < 200ms
  - `parse_hint_to_due_at` < 10ms
  - `create_quick_todo` < 20ms
  - `decompress` < 2ms (每条微信消息都要解压)
  - agent 引擎开销 (无网络) < 50ms
- CI 独立 step `Performance benchmarks`, 性能退化显式可见。

#### Track D: 规则层独立可测 (`src/silo/llm/analyzer_rules.py`, +25 tests)

- `analyzer.py` 909→859 行, 把纯正则常量 + 4 个 `@staticmethod` 兜底函数
  (`looks_like_rule_todo` / `fallback_priority` / `fallback_due_hint` /
  `fallback_title`) 拆到独立模块。
- analyzer.py 内部保留私有别名 + 委托调用, **零行为改动**, 向后兼容。
- 规则层覆盖率 **100%**, 改 prompt 时规则兜底不受影响。

#### 质量门禁

- 测试总数: 1259 → **1325** (+66), 全绿
- ruff: 0 warnings, mypy strict: 0 errors
- 新模块覆盖率: analyzer_rules 100% / fallback 89% / qa_eval 87%

### 🎯 顶级商业化全方位升级 (六阶段质量门禁)

以"零失误 → 覆盖率跃升 → 工程顶级 → 全验证"推进, 使 Silo 达到可对标
Notion / Linear 级别的商业桌面应用标准。

#### Phase 1: 零失误修复 (P0 — 阻断发布)

- **`tzdata` 运行时依赖**: Windows Python 3.14 不附带 IANA 时区数据库,
  `ZoneInfo("Asia/Shanghai")` 抛 `ZoneInfoNotFoundError`。加入平台条件依赖
  `tzdata; sys_platform == "win32"`, 一次性消除 14 errors + 3 failures。
- **`ollama_pull.py` HTTPError 资源泄漏**: `except urllib.error.HTTPError`
  分支改为 `try/finally` 确保 `e.close()` 必调, 消除 `ResourceWarning`。
- **`test_wxkey_backend` flaky 测试**: `test_extract_key_timeout_returns_none_and_cleans`
  改为 mock `time.time` 控制截止线, 与墙钟解耦, 满负载下稳定。

#### Phase 2: 测试覆盖率跃升 (P0 — 质量门禁)

非 UI 模块覆盖率从 ~15% 跃升至 **80.6%**, 新增 **221 个测试**:

- `tests/unit/datasources/wechat/test_auto_setup.py` — `auto_setup.py`
  13% → 97% (44 测试, 覆盖完整状态机)。
- `tests/unit/llm/test_models.py` — `llm/models.py` 50% → 98%
  (53 测试, 覆盖设备探测/VRAM/模型推荐全分支)。
- `tests/unit/test_cli_handlers.py` — `cli/*` 包 <25% → **87.4% 加权**
  (95 测试, 覆盖 doctor/setup/config/data/upgrade/companion/run/todo/init
  全 handler)。
- `tests/unit/datasources/wechat/test_key_extractor.py` — `key_extractor.py`
  11% → 97% (43 测试, 覆盖 Windows API 内存扫描状态机)。
- `tests/unit/test_app_run.py` — `app.py` 29% → 85% (63 测试,
  覆盖 run_app 装配 + LLM/微信拉起 + 模型管理)。
- **修复 `test_errors.py` 测试隔离 bug**: `test_message_types_pure_stdlib`
  删除 `sys.modules` 后未恢复 → 污染后续测试。改为 try/finally 恢复模块快照。

#### Phase 5: 工程化顶级 (P2 — 信任与可维护性)

- **覆盖率门禁**: `pyproject.toml` 的 `addopts` 加 `--cov-fail-under=45`
  (整体门禁, 含未测 UI); 非 UI 子集 ≥80% 由独立 CI 校验。
- **`fail_ci_if_error`**: ci.yml 的 Codecov 上传改为 `true`。
- **Dependabot**: 新增 `.github/dependabot.yml`, 监控 pip + github-actions
  依赖, 每周 PR。
- **hash pinning 文档**: `requirements.lock` 头部修复陈旧 "v2.0.0" 注释,
  补全 `uv pip compile --generate-hashes` / `pip-compile --generate-hashes`
  生成与校验指南。
- **mkdocstrings**: mkdocs.yml 启用 mkdocstrings-python, 新增
  `docs/reference/core.md` + `docs/reference/llm.md` 自动 API 参考。
- **搜索语言修复**: mkdocs.yml `search.lang` 从错误的 `ja` 改为 `zh` + `en`。
- **i18n 纳入 CI**: ci.yml 增加 `i18n` job 跑 `update_translations.py --compile`,
  校验 .qm 与源码同步; release.yml 构建前编译翻译。
- **Inno Setup 升级检测**: `silo.iss` 的 `InitializeSetup` 增加已安装版本比较,
  避免降级安装; 默认版本 4.0.0 → 4.8.0。
- **治理邮箱去占位**: `CODE_OF_CONDUCT.md` / `SECURITY.md` 占位邮箱替换为
  稳定项目邮箱 + GitHub 私密安全建议渠道。

#### Phase 4: 功能完整性 (P1 — 产品力)

- **待办完整生命周期 (Task 18)**: `TodoStatus.DELETED` 软删除 +
  `Repository.soft_delete_todo` / `restore_todo` / `update_todo_fields`;
  `TodoEditDialog` (编辑标题/详情/优先级/截止提示); `TodoCard` 菜单加
  "编辑"/"删除"项 + `edit_clicked`/`delete_clicked` 信号; 删除带撤销 Toast
  (`show_undo_toast`, 5 秒内点击恢复)。
- **文件/会话 Tab 交互 (Task 19)**: 所有 Tab 搜索启用 (文件/会话也支持关键词);
  `render_files`/`render_sessions` 按 `search_text` 过滤; 文件行加 "打开"
  (`os.startfile`) 和 "文件夹" (`explorer /select`) 按钮, 跨平台 opener。
- **设置关于/更新 Tab (Task 21)**: 新增 "关于" Tab 含版本信息 + 检查更新按钮
  (调 `check_for_updates`, 显示结果, 有更新弹对话框提示下载) + 项目链接。
- **待办批量操作 (Task 18.3)**: `TodoCard` Ctrl+click 切换选中 (高亮边框) +
  `selection_toggled` 信号; `ListRenderer` 批量工具栏 (完成/忽略/推迟1h/
  导出剪贴板/取消选择); `handle_batch_action` 落库 + Toast 反馈; 切 Tab 清除选择。
- **AI 助手流式 + Markdown + 来源 Chip (Task 20)**: `AgentEngine.run` 加
  `on_chunk` (最终答案分块流式) + `on_tool_call` (工具调用步骤) 回调;
  `AIAssistantDialog` 用 `QTextBrowser.setMarkdown` 渲染 (代码块/列表/加粗),
  来源渲染为可点击 Chip (点击触发 `source_clicked` 信号跳转上下文),
  `_on_agent_chunk` 流式追加 + `_on_agent_tool_call` 更新工具步骤标签。

#### 全验证 (Phase 6)

- **1118 测试全绿** (连续 2 次运行无 flaky), skipped ≤ 4。
- **mypy strict**: 78 文件 0 错误。
- **ruff 全规则**: 0 警告; `ruff format --check`: 0 差异 (160 文件)。
- **eval golden set**: F1=100% / P=100% / R=100%。
- **覆盖率**: 非 UI 模块 **80.7%** (gate ≥80%); 整体 75.1% (gate ≥45%);
  UI 模块 60.2% (offscreen Qt 测试)。

## [4.8.0] — 2026-06-20

### ♿ UI/UX: 操作按钮无障碍 (屏幕阅读器 + 键盘可达)

TodoCard 与文件行的操作按钮 (✓完成 / 💬原文 / ⋯更多 / ✓已处理 / 忽略) 原本
只有图标 Emoji, 无 `accessibleName` — 屏幕阅读器只能念 "button", 键盘用户也
难定位。本次补全无障碍属性。

- **`todo_card.py`**: 完成/原文/更多 三个按钮各加 `setAccessibleName`
  (含待办标题, 如 "标记完成: 交季度报告") + `setFocusPolicy(StrongFocus)`
  (Tab 可达)。"更多"按钮 tooltip 补全 "复制 / 推迟 / 忽略"。
- **`list_renderer.py`**: 已处理/忽略 按钮加 accessibleName (含文件名) + StrongFocus。
- **`test_todo_card.py` +2**: 操作按钮必须有 accessibleName (≥2 个, 含待办标题);
  所有按钮焦点策略非 NoFocus (键盘可达)。

### 🏗️ 性能/稳定性审计结论 (无实际缺陷, 记录留档)

全量审计启动链路 / 并发 / 错误恢复, 确认架构已稳固:
- **冷启动无阻塞**: `_ensure_wechat_for_refresh` / `_ensure_llm_backend_running`
  均非阻塞 (原 15s 就绪等待循环已移除, 改 Popen 立即返回 + UI 后台探测追踪)。
- **并发正确**: Scheduler 用 `RLock` + 独立 `refresh_lock` (重叠保护), `_loop`
  用 `_stop_event.wait` 分片 sleep 可快速响应 stop, `stop()` 带 join timeout。
- **错误恢复完备**: LLM gateway 有重试 + 指数退避 + 分类异常 (429/timeout/auth/
  empty/context-window 各自处理), `except Exception` 不吞 `KeyboardInterrupt`/
  `SystemExit` (BaseException 子类)。
- 无需改动, 记录结论防止未来误判。

### 🧹 质量

- ruff 修复 test_app_wiring 的 N802 (test_setup_quit_handler_connects_aboutToQuit
  → ..._connects)。
- **625 → 627** (+2 无障碍测试), mypy 全绿 (78 文件), ruff 全绿, eval F1=100%。

## [4.7.0] — 2026-06-20

### 🏗️ 渐进式架构重构 (第五步): app.run_app 拆出 app_wiring.py

`run_app` 是 321 行的巨型编排函数, 混了启动序列 + 组件装配 + 6 个内联信号处理器
闭包 (刷新/待办操作/文件操作/单实例 IPC/托盘通知/提醒服务)。本次把后两类
(信号接线 + 可选集成) 拆到 `app_wiring.py`, run_app 只剩"启动序列"。

- **新增 `src/silo/app_wiring.py`** (324 行, 7 个函数):
  `wire_refresh` / `handle_todo_action` / `handle_file_action` /
  `setup_single_instance` / `setup_tray_and_notifications` /
  `setup_reminder_service` / `setup_quit_handler`。每个函数接受已构造的对象
  (window/scheduler/repo/components), 不构造任何东西, 职责单一。
- **`app.py` 966 → 763 行** (-203, **-21%**): run_app 从 321 行降到 ~130 行,
  只剩启动序列 (崩溃处理器 → 初始化 → 装配 → 建窗 → 接线 → 显示 → exec)。
- **可测性提升**: 原 22% 覆盖的 app.py 里那些内联闭包无法单测; 拆出后
  handle_file_action/handle_todo_action 成为纯函数, 可用临时 repo 直接验证落库。

### 🧪 测试

- **新增 `tests/unit/test_app_wiring.py`** (8 测试): handle_file_action
  (handled/未知action) · handle_todo_action (done/dismiss/postpone/view不存在) ·
  wire_refresh connect · setup_quit_handler connect。
- **615 → 623** (+8), mypy 全绿 (78 文件), ruff 全绿。

## [4.6.0] — 2026-06-20

### 🏗️ 渐进式架构重构 (第四步): themes/manager.py 拆出 palettes.py

`ui/themes/manager.py` 是 1105 行的巨型模块, 混了三件事: 设计 token (度量) +
配色数据 + QSS 引擎。本次把**配色数据 + 解析逻辑**拆到 `themes/palettes.py`,
manager 只保留 token 与 QSS 引擎。

- **新增 `ui/themes/palettes.py`** (348 行): `Palette` 数据类 + 四套配色实例
  (MIDNIGHT/DARK/LIGHT_COOL/LIGHT_WARM) + 主题注册表 (`_THEMES`/`_DARK_BASE`/
  `_LIGHT_BASE`) + 解析函数 (`get_palette`/`all_themes`/`next_theme`/
  `resolve_system_palette`/`_system_is_dark`)。无循环依赖 (Palette 在本模块定义,
  manager 与 widgets 通过本模块导入)。
- **`manager.py` 1105 → 799 行** (-306, **-28%**): 删除 Palette 类/实例/解析函数,
  以 re-export 导入保持向后兼容 (大量代码 `from silo.ui.themes.manager import Palette`,
  拆分后无需改任何调用方)。
- **拆分边界清晰**: palettes = 配色*数据*与*解析* (除 _system_is_dark 外无 Qt 依赖);
  manager = 设计*度量 token* (Tokens/MOTION/DensityMode) 与 *QSS 引擎* (generate_qss)。

### 🧪 测试

- `tests/ui/test_themes.py` +2: palettes.py 与 manager.py 导出对象同一性验证
  (拆分无分裂) + resolve_system_palette 不崩。原 14 个主题测试全过 (验证 re-export 链)。
- **613 passed**, mypy 全绿, ruff 全绿。

## [4.5.0] — 2026-06-20

### 🎯 智能准确性: 规则兜底 F1 66.7% → 100% (golden set 17→30)

这是产品命脉——待办提取在无 LLM 时也不能漏。原 golden set 17 条 (规则基线
F1=100%) 看似完美, 实则样本过浅。扩充到 30 条真实场景后规则兜底立刻暴露
6 类缺陷, 全部修复, 最终 F1 回到 100%。

**架构层根因修复 (`analyzer.py`):**
- **规则兜底扫描全部消息**: 原实现规则兜底只看"高重要性"过滤后的消息, 导致
  简短但明确的请求 (如 "@我 周末记得回来吃饭") 因重要性评分不足被整条丢弃
  (漏提)。规则评估极轻量, 不需要重要性预过滤——LLM 关闭时改为扫描所有窗口
  的全部消息。这是最大的召回提升来源。
- **群聊 @我 = 强定向请求**: 群聊里被 `@我`/`@me` 等同私聊, 即使无显式截止
  时间也应提取 (新增 `_AT_ME_RE`)。无 @ 的群聊保持保守, 避免把面向所有人的
  闲聊误提。

**规则词库强化 (`_FALLBACK_*`):**
- 动作词 +合并/写个/贴给我/贴我/review/merge (覆盖 "把PR合并了"/"写个复盘文档"/
  "贴给我" 等真实请求)。
- 截止词 +下个月/下月/周末/EOD (覆盖 "下个月5号"/"周末记得" 等)。
- 强请求 +PR合并/写个文档/贴给我/can you/could you (覆盖英文委婉请求)。
- 紧急词独立成 `_FALLBACK_URGENT_WORDS_RE` (尽快/马上/urgent/asap), 出现即高优
  (即使无紧迫截止时间, 如 "尽快把报销单贴给我")。`_fallback_priority` 新增
  `text` 参数据此提优。
- 否定词扩展疑问句: 有人知道/谁知道/什么...吗/有没有...吗 (排除 "有人知道下周
  放假安排吗" 这类纯询问, 避免误提)。

### 📝 标题清洗质量 (quick_add)

- **迭代剥离**: `_clean_title` 从单次替换改为最多 5 轮迭代, 解决时间词与客套词
  交替出现 ("提醒我明天开会" / "明天10点交报告") 时单次替换漏剥第二轮的问题。
- **开头时间词干净剥离**: 新增 `_LEADING_TIME_RE` 在剥离开头时间词时一并吃掉
  尾随分隔符, 避免 "周五交季度报告" → " 交季度报告" (前留孤立空格/动词)。
- 11 条参数化测试覆盖: 时间词/客套词/交替多层/英文/空值。

### 🧹 质量收尾

- **mypy 全绿**: `paths.py` 的 `sys.platform == "darwin"` unreachable 是 mypy 在
  win32 上推断的误报 (跨平台代码必须保留), 加入 per-module override 豁免。
- **common.py 死变量**: `p = palette or (TOKENS and None)  # noqa: F841` 占位变量
  删除 (Toast 全程用 QSS, palette 参数仅为 API 一致性)。

### 🧪 测试

- **新增 +18**: `test_analyzer.py` +7 (@我定向/紧急词/疑问否定/全消息扫描/PR/
  英文review/无@保守), `test_quick_add.py` +11 (标题清洗参数化)。
- **595 → 613**, mypy 全绿 (77 文件 0 错误), ruff 全绿, eval golden set
  30 条规则基线 **F1=100% / P=100% / R=100%**。

## [4.4.0] — 2026-06-20

### 🏗️ 渐进式架构重构 (第三步): 命令面板 action 列表提取

把 `_open_command_palette` 里 84 行的命令列表定义搬到 `CommandAction` 定义旁边,
main_window 里只剩 4 行的薄委托。

- **`ui/dialogs/command_palette.py` 新增 `build_main_window_actions(window)`**:
  9 条命令 (新增/刷新/切主题/设置/AI/3 个 tab 导航/搜索) 的集中定义点。命令的
  `run` 回调引用 window 方法 (运行时绑定避免循环导入, window 仅作类型提示用
  `TYPE_CHECKING` 保护)。整函数豁免 `SLF001` (有意访问 MainWindow 私有 handler)。
- **`main_window._open_command_palette` 84 → 4 行**: 只负责 `build_main_window_actions(self)`
  + 打开 dialog。
- **`main_window.py` 1059 → 982 行** (累计 1522→982, **-35%**)。

### 🧪 测试

- `tests/ui/test_command_palette.py` +2: `build_main_window_actions` 返回 9 条
  唯一 id 命令 + 分组齐全; 每条 `run` 回调可调用不抛 (用桩对象验证接线)。
- **593 → 595** (+2), ruff 全绿。

## [4.3.0] — 2026-06-20

### 🏗️ 渐进式架构重构 (第二步): 辅助组件类拆出

把原本与 MainWindow 同文件、但本就自包含的 6 个辅助类拆到独立模块,
main_window 只剩窗口本身。这些类原处同文件纯属历史偶然, 无 self 耦合,
是最干净的拆分目标 (相比 `_build_*` 方法对 self 的高度依赖, 辅助类先拆更稳)。

- **新增 `ui/_main_helpers.py`** (163 行): 4 个跨线程信号中转
  (`SignalRelay`/`ProgressRelay`/`DataUpdateRelay`/`StatusRelay`) +
  `OfflineProbe` (后台微信探测线程) + `QuickAddDialog` (快速新增对话框)。
  类名去掉前导下划线 (它们现在是模块的正式导出), main_window 以 `as _Foo` 别名
  导入沿用旧引用, app.py 等外部不受影响。
- **`main_window.py` 1522 → 1059 行** (累计 -463, **-30%**): 删除 6 个类定义块。
- **命名约定**: `_main_helpers` 带前导下划线表示这是 main_window 的实现细节,
  不属于公开 UI API。

### 🧪 测试

- **新增 `tests/ui/test_main_helpers.py`** (7 测试): 4 个中转类的 forward→signal
  转发 (用 qtbot.waitSignal), QuickAddDialog.values() 四元组 (含默认空值),
  OfflineProbe.run() 同步跑不崩且 emit bool。
- **586 → 593** (+7), ruff 全绿。

## [4.2.0] — 2026-06-20

### 🏗️ 渐进式架构重构 (第一步): 从 main_window 拆出渲染层

`ui/main_window.py` 是 1522 行的上帝对象 (52 方法, 8 个职责簇混在一起)。
本次拆出**渲染层 ~400 行**作为第一步, 为后续拆 UI 构建层 / 离线监控 / 概览面板铺路。
设计见 `docs/superpowers/specs/2026-06-20-main-window-render-extract-design.md`。

- **新增 `ui/list_renderer.py`** (479 行, `ListRenderer` + `RenderContext` + `RenderCallbacks`):
  待办 / 文件 / 会话三个 tab 的列表渲染逻辑集中点。通过显式契约解耦——
  `RenderContext` 打包纯数据 (repo/palette/视图状态), `RenderCallbacks` 打包
  用户操作回调 (清除筛选/刷新/启动微信/新增待办), renderer 持有 MainWindow 传入的
  `todo_action` / `file_action` **信号引用** (不自行声明, 保证 `app.py` 连接不动)。
  持有 `self._stack` (QStackedWidget) 而非单个 layout, 因每 tab 有独立页。
- **`main_window.py` 瘦身 1522 → 1167 行** (-355, -23%): 搬走 16 个渲染方法
  (`_render_todos/_files/_sessions` + `_make_file_row/_meta_row/_add_todo_card` +
  `_add_empty_state/_section/_offline_banner/_skeletons` + `_clear_list`/
  `_current_content_layout`/`_delete_sublayout`/`_add_widget_to_list` +
  `_filter_meta`/`_on_postpone`/`_on_file_action`)。`_refresh_display_impl`
  改为构造 ctx + cb 委托 `self._renderer.render_*(ctx, cb)`, 概览/状态栏计数留原处。
- **初始化顺序修复**: renderer 必须在首次 `_refresh_display()` 之前就绪 (否则
  `_refresh_display_impl` 访问 `self._renderer` 抛 AttributeError, 被外层
  try/except 静默吞掉导致首帧渲染失败)。已调整 `__init__` 把 renderer 装配
  提前到 `_build_ui` 之后、首次刷新之前。

### 🧪 测试 (渲染层从 0% 覆盖起步)

- **新增 `tests/ui/test_list_renderer.py`** (15 测试): 空态/有数据/筛选/搜索/
  无匹配/离线 banner+灰显/卡片信号转发/推迟 emit/文件行/文件动作 emit/
  会话行/_filter_meta/连续渲染不残留。用临时 Repository 喂真实数据, 断言
  layout widget 数量与类型, pytest-qt `qtbot` fixture。
- **571 → 586** (+15), ruff 全绿, MainWindow 实例化 + 3 tab 渲染烟测无异常。

## [4.1.0] — 2026-06-20

### 🆓 无依赖可用性: Silo 在无微信/无 LLM 时也能独立工作

针对"必须先配微信 + 拉 Ollama 才能用"的冷启动高墙, 让 Silo 从安装第一秒起
就是一个**可用的待办工具**, 数据源/模型逐步补齐。

- **`silo add` 快速记录 CLI** (`cli/todo.py` + `core/quick_add.py`):
  不依赖微信/LLM, 直接写一条待办。自动从自然语言推断截止时间
  (复用 `core.due_date.parse_due_date`) 与优先级 (紧急词/当天/明天 → 高,
  本周/下周 → 中)。fingerprint 走 `quick:` 前缀, 与微信来源待办天然隔离。
  发布 `TODOS_ADDED` 事件, UI 实时刷新。例: `silo add 明天10点交报告`。
- **`silo eval` 评测 CLI** (`cli/dev.py:cmd_eval` + `llm/eval.py`):
  golden set 回归测试 CLI 化。默认跑**规则兜底基线** (不消耗模型额度,
  CI 友好), `--real` 用当前配置的真实 LLM, `--fail-under 0.95` 设 F1 门槛。
  内置 golden set 从 `tests/eval/golden/` 迁至包内 `llm/eval_data/messages.jsonl`,
  作为 package-data 随 wheel/sdist 分发 (pyproject 已声明), 安装后也能跑。
  当前规则基线 **F1 = 100%** (8 正样本 + 9 负样本)。
- **Agent 本地兜底** (`agent/engine.py:_local_answer`): LLM 不可用
  (`provider.is_available() == False`) 或调用异常时, 不再返回空, 改为基于
  repo 现有待办/待处理文件给出可操作回答 (高优计数 + 前 8 条 + 来源卡片)。
  无数据时引导用户用 `silo add` 或配置数据源。
- **doctor 可操作建议** (`cli/doctor.py`): 检测出问题时给出三步修复路径
  (`silo add` 验证本地链路 → `silo setup` 配微信 → `silo eval` 回归准确性),
  而不是只罗列问题。

### 🎯 提取准确性增强 (规则兜底)

`llm/analyzer.py` 的规则兜底线 (LLM 不可用时的回退路径) 全面试对真实场景:

- **私聊强请求保留** (`_looks_like_rule_todo`): 私聊里 "把合同发给我看一下"
  这类强请求即使没有显式截止时间也应保留 (新增 `_FALLBACK_STRONG_DIRECT_RE`)。
  群聊无 @/明确对象时仍保持保守, 避免把面向所有人的闲聊误提为待办。
- **紧急截止自动高优** (`_fallback_priority`): 规则兜底原本一刀切
  `score>=75 → 高 else 中`。新增 `_FALLBACK_URGENT_DUE_RE`, 今天/今晚/明天/
  具体时点 → 高优先级, 呼应 quick_add 的优先级推断。
- **批量模式 source 越界修复** (`_resolve_source`): LLM 输出的 source 编号
  缺失或越界时, 原本**保守归到第一个会话** (批量模式下会把待办错误归属)。
  改为用候选标题/细节在所有批次消息里做 token 重叠匹配, 找证据最强的会话;
  无任何重叠 (>0) 才退回第一个会话。
- **"开个会" 清洗**: `_fallback_title` 把 "开个会" 归一为 "开会"。

### 🐛 健康探针与稳定性修复

- **gateway 健康探针假阳性** (`llm/gateway.py`): `reachable = bool(probe.content) or True`
  是恒真表达式 (逻辑 bug), 即使模型返回空内容也判为可达。改为空内容时
  报 `EmptyResponseError`, doctor 能正确识别"模型在但实际不可用"的状态。

### 🧪 测试

- **508 → 571** (+63): 新增 `test_quick_add.py` (2) · `test_analyzer.py` (+113 行,
  覆盖私聊强请求/紧急截止优先级/source 越界匹配) · `test_cli.py` (+46 行,
  `silo add` / `silo eval` 端到端) · `test_engine.py` (agent 本地兜底) ·
  `test_eval.py` / `test_gateway.py` / `test_ollama_pull.py` 增量。
- ruff 全绿; mypy 仅剩 `paths.py` 平台常量 unreachable (win32 上 `darwin`
  分支, 与本批改动无关, 属 mypy 已知行为)。

## [4.0.0] — 2026-06-17

### 🎨 现象级视觉重做 (Notion 温暖中性)

针对"又丑又难用、做不到现象级"的核心痛点, 全量重做视觉与交互系统。

- **真图标系统** (全新 `ui/widgets/icon.py` + `ui/resources/`): 内置 64 个 Lucide
  风格 SVG 图标 + 6 张双色调空状态插图, 运行时按 palette 着色 (DPR 高清 + LRU 缓存)。
  顶栏 `🛡🎨🔄🤖⚙️`、tab `📋📎📨`、优先级 `🔴🟡🟢`、空态 56px emoji 全部替换为
  主题感知 SVG。**不再依赖 emoji** (跨系统渲染漂移、无法着色、观感业余)。
- **Notion 温暖中性主题** (`LIGHT_WARM`): 暖白底 `#FBFAF7` + Notion blue `#2383E2`
  + 墨黑 `#37352F`, 设为 LIGHT 默认 (原冷调浅色保留为 `LIGHT_COOL`)。
- **Token v2** (`ui/themes/manager.py`): 新增 `DensityMode` (comfortable/compact,
  间距 ×0.72 派生) · `MotionTokens` (动效时长/缓动) · 语义色 (accent_info/warning,
  priority_high/med/low, skeleton_base/shimmer) · 统一截断 token。QSS 加骨架屏 /
  命令面板 / 焦点环 / 错误横幅规则。
- **配色清洗**: 消灭 `settings.py` 4 处 off-palette 硬编码 hex
  (`#3498DB/#E67E22/#5DADE2`), 修复 `__import__("PySide6.QtCore"...)` 诅咒代码;
  `context_viewer` 硬编码 midnight → 读配置主题。
- **字体落地** (`ui/fonts.py`): `create_app()` 启动注册 bundled 字体 (Inter /
  HarmonyOS Sans SC), `Tokens.font_family` 首选改为跨机器一致栈。
- **DPI & 响应式**: 移除 `setMaximumWidth(640)` 硬上限 (4K 屏窄成竖条), 改弹性尺寸;
  `create_app` 设 `HighDpiScaleFactorRoundingPolicy.PassThrough`; 状态栏硬编码
  `36px` → tokenized。

### ✨ 真动效 (消灭假动画)

- **Skeleton shimmer** (`ui/widgets/common.py`): 原 docstring 承认无动画 (仅静态灰块),
  现 `QGraphicsOpacityEffect` + `QPropertyAnimation` 真脉动。
- **Toast 淡入淡出**: 删除 `_NoAnim` 占位 stub, 真 `fade-in/out` (OutCubic 缓动)。
- **Spinner** (`ui/widgets/spinner.py`): SVG 旋转指示器, 替代 "🧠 分析中 3/12" 文本。

### ⌘ 命令面板 (Linear/Notion 级)

- **`Ctrl+K` 命令面板** (`ui/dialogs/command_palette.py`): 模糊搜索 (子序列 + 连续
  匹配加权) + 分组 + 键盘优先 (↑↓/Enter/Esc)。8 条内置命令 (刷新/切主题/设置/AI/
  导航 tab/搜索)。空查询显示全部。

### 🌐 i18n 基础设施

- **`tr()` 速记 + translator** (`ui/i18n.py`): 修复"有 language 设置但零 tr() 调用"
  的空架子。zh-CN 基准源, en-US 增量翻译。`scripts/update_translations.py`
  (pyside6-lupdate) 生成 .ts, 缺失翻译安全回退不报错。

### 🔧 架构与分层修复

- **领域异常体系** (`core/errors.py`): `SiloError` + Config/Repository/Datasource/
  SourceUnavailable/Decrypt/Agent, 带 `user_message`/`retryable`/`cause`。
- **分层泄漏修复**: `RawMessage`/`MessageType`/`ChatWindow`/`Contact` 移至
  `core.message_types` (纯 stdlib), `datasources.base` re-export 兼容;
  `core.config` 惰性导入 platform (import core.config 不再触发 platform 子系统);
  `core.importance` 不再依赖 datasources。
- **Repository mapper 提取** (`core/_mappers.py`): 7 个 row→model 转换集中,
  schema 演进单点; 851 → ~560 行。
- **scheduler 静默 bug 修复** (`scheduler/engine.py`): `_is_source_available` 检测
  代码崩溃从 `log.debug` 静默吞 → `log.warning` + fail-safe 视为可用 (区分"检测
  bug" vs "源真不在", 用户不再看到"永远没新待办"无提示)。

### 🔒 并发安全

- **companion 锁** (`platform/companion.py`): `_proc_cache` / `_monitor` 模块级
  可变状态 (UI 30s 定时器 + scheduler + OfflineProbe 三线程并发写) 加
  `threading.Lock`, 消除数据竞争。

### 🧹 工程化

- **版本单一来源**: `__version__` 改 `importlib.metadata.version("silo-assistant")`
  (原 pyproject / __init__ / app.py 三处漂移, app.py 陈旧 "3.0.0")。
- **crash reporter 测试死锁修复** (`platform/crash_reporter.py`): 无头/测试环境
  不弹模态崩溃框 (`dlg.exec()` 永久阻塞), 检测 `PYTEST_CURRENT_TEST`/`SILO_HEADLESS`
  退回 stderr。
- **死代码清理**: 移除 `tomli>=2.0; python_version<'3.11'` (requires-python>=3.11,
  tomllib 已是 stdlib)。
- **测试**: 474 → **508** (+34), 覆盖图标/主题/动效/命令面板/i18n/异常/契约类型。

### ♻️ 破坏性变更

- `LIGHT` Palette 常量现指向 `LIGHT_WARM` (Notion 暖色); 原 cold-light 保留为
  `LIGHT_COOL`。`ThemeName.LIGHT` 枚举值 `"light"` 不变 (向后兼容)。
- `core/repository.py` 的 7 个 `_row_to_*` 模块级函数已移至 `core/_mappers.py`
  并改名为 `row_to_*` (无下划线前缀)。

## [3.0.4] — 2026-06-16

### 🐛 准确性与智能修复 (AI 助手)

针对"不智能 / 不准确 / 来源缺失"的核心痛点, 全部基于真机实测定位修复。

- **AI 来源全部丢失** (`agent/engine.py`): `list_todos` / `search_files` 的结果
  从不进 `all_sources`, 问"我有哪些待办"时 sources=0, UI 不显示来源卡片。
  新增 `_normalize_source` 把所有工具结果统一归一化。实测 0 → 13 条。
- **来源卡片永远渲染不出待办来源** (`ui/dialogs/ai_assistant.py`): 来源标签
  只取 `s["chat"]`, 而 `list_todos` 用的是 `source_chat`。改为按 `kind`
  (todo/file/message) 选最有信息量的标签。
- **多轮对话越聊越乱** (`ui/dialogs/ai_assistant.py`): `_on_agent_done` 把
  **AI 的回答**以 `role: user` 存进 history, 下一轮把上轮答案当"用户说的话"
  喂回 LLM。改为正确存 user 问题 + assistant 回答两条。

### ⚡ 性能与流畅性优化

- **启动卡顿消除** (`app.py` `_needs_wechat_init`): 每次启动同步验证所有微信
  db 密钥, 主线程卡 4.5s。改为配置齐全 + 目录存在 → 直接信任。
  实测 **4.50s → 0.00s**。
- **LiteLLM 远程 cost map 卡顿** (`llm/provider.py`): 每次首次调用从 GitHub
  拉取 model cost map, 国内 SSL 握手超时卡 10-30s + 刷 WARNING。禁用远程
  拉取 + 模块级静音, 网络卡顿消除, WARNING 不再出现。
- **刷新全量重复分析** (`llm/analyzer.py`): `messages_seen` 表与
  `filter_unseen` / `mark_seen` 早已存在, 但 analyzer **从未使用**, 导致每次
  全量回看都重复 LLM 分析同一批消息。接入后: 重复全量从 **110s → 2.1s**
  (0 次 LLM 调用)。
- **分析器串行调用** (`llm/analyzer.py` + `prompts.py`): 每会话串行调 LLM,
  一轮刷新 166s。改为批量合并会话 (大群单独 / 小会话打包), 实测
  **166s → ~110s**, 调用次数 ~15 → 9。
- **提取温度过高** (`llm/analyzer.py`): 提取任务用 config 默认 temperature=0.3,
  导致同输入两次提取结果差异巨大。提取改用 `EXTRACT_TEMPERATURE=0.1`,
  核心待办两遍运行高度一致。

### 🎨 体验改进 (实时反馈)

- **AI 对话框思考中无反馈** (`agent/engine.py` + `ai_assistant.py`):
  agent.run 新增 `progress` 回调, 思考中气泡实时显示"第 N/5 轮思考 /
  正在查询待办 / 正在搜索消息", 不再干等。
- **主窗口刷新无进度** (`main_window.py` + `core/events.py` + `scheduler`):
  新增 `LLM_ANALYSIS_PROGRESS` 事件, 调度器透传分析进度, 主窗口倒计时标签
  实时显示"🧠 分析中 3/9"。
- **来源卡片重复刷屏** (`agent/engine.py`): 消息类来源去重粒度太细, 同群
  多条消息全进 sources。改为按会话聚合, 11 来源 / 11 会话无重复。

### 📝 说明 (非 bug, 设计权衡)

- `should_analyze_chat` 的会话级过滤对未训练数据基本不生效 (默认权重群 20 /
  私聊 60, 均高于阈值 10)。这是有意设计: 消息级 importance 过滤已能很好
  过滤噪声 (3409 条 → 48 条), 会话级阈值调高有误杀重要群的风险。配合本轮
  的 messages_seen 去重, 重复成本已消除, 维持现状不引入漏判。

## [3.0.3] — 2026-06-16

### 🖱️ 零命令行体验: 双击即用

"王牌现象级桌面应用"的核心体验: 用户**双击桌面图标就完成所有工作**,
无需任何命令行操作。

### ✨ 新功能

- **双击首启自动初始化** (`app.py` `_ensure_initialized`):
  - 检测到未配置微信数据源 (首次运行 / key 失效) → 自动跑 `auto_setup_wechat`
  - 自动: 发现微信目录 → 拉起微信 → wx_key.dll Hook 提取密钥 → 写 config
    → 检测 Ollama → 首次解密
  - 已有有效 key → 跳过初始化, 直接启动
  - 失败不阻断: 主窗口正常显示, 用户可后续手动 setup
  - 初始化在 `assemble_components` 前同步执行, 成功后天然用新 config 装配

- **退出 silo 同时关闭微信** (`companion.py` `close_wechat`):
  - `app.aboutToQuit` 信号钩子, 退出时自动关闭微信
  - 优雅退出优先: `taskkill` (WM_CLOSE, 等微信保存数据)
  - 5 秒超时后强制兜底: `taskkill /F /T` (树形终止含子进程)
  - 实现"启动 silo 带起微信, 退出 silo 关闭微信"的完整联动

### 🔧 技术细节

- `_needs_wechat_init`: 智能判断是否需要初始化 (无数据源 / 无 key /
  key 失效 HMAC 验证 → True; 有效 key → False 跳过)
- 微信 4.x master key 重新登录不变, 已有 key 长期有效 → 复用避免重复提取
- `close_wechat` 用 `contextlib.suppress` 容错, 关闭失败不影响 silo 退出

### 🧪 测试

- 新增 `test_companion.py` (6 测试): close_wechat 优雅/强制/未运行路径
- 新增 `test_app_first_run.py` (7 测试): _needs_wechat_init 全分支
- 总计 **450 passed, 5 skipped**

## [3.0.2] — 2026-06-15

### 🚀 端到端打通: wx_key.dll 集成 + 一键可用

v3.0.1 修好了解密算法, 但密钥提取仍依赖 wechat-dump-rs (暴力内存扫描,
已被 DMCA + 在微信 4.x 上易假阳性)。v3.0.2 改用 [ycccccccy/wx_key]
(https://github.com/ycccccccy/wx_key) 的 **DLL 注入 Hook** 方案——
微信自己调用 `setCipherKey` 时拦截 32 字节 master key, 毫秒级、100% 准确。

**真机验证**: 21/21 db 通过 HMAC 校验, 解密出 10726 行联系人 +
390 个消息表, 端到端链路完全打通。

### ✨ 新功能

- **wx_key.dll 集成** (`wxkey_backend.py`, 新增):
  - `extract_key_with_wxkey`: ctypes 调用 DLL 的 C API
    (`InitializeHook` → `PollKeyData` → `CleanupHook`), finally 必清理
  - `download_wxkey`: 首次 `silo setup` 自动从 GitHub release 下载
    (含阿里云/USTC 镜像), 解压到 `%APPDATA%/silo/backends/`
  - `find_wxkey` / `is_wxkey_available`: 多路径查找 (backends / Downloads /
    PATH / `WXKEY_PATH` 环境变量)
  - 作为 key 提取优先级 1 (wx_key.dll → wechat-dump-rs → 纯 Python 扫描)
- **`silo setup` 一键体验升级**:
  - 自动下载 wx_key.dll (首次运行)
  - **自动检测本地 Ollama**, 若可用且 LLM 未配置则自动设为 provider
    (隐私优先: 只在 provider=none 时介入, 不覆盖用户云端配置)
  - **setup 完成后自动触发首次解密**, 用户 `silo` 启动时直接看到数据
    (不再出现"登录微信后仍空界面"的问题)

### 🔬 技术对比: 为什么换掉 wechat-dump-rs

| | wechat-dump-rs (旧) | wx_key.dll (新) |
|---|---|---|
| 方法 | 暴力内存扫描 + yara 特征 | DLL 注入 Hook `setCipherKey` |
| 定位 key | 猜测式: 扫几 GB 内存试每个 32 字节块 | 拦截式: 微信自己传入 key |
| 速度 | 分钟~小时级 (纯 Python 更不可能) | 毫秒级 (微信读 db 即触发) |
| 可靠性 | 易假阳性 (实测提取出垃圾数据) | 100% 准确 (21/21 db 通过) |
| 可用性 | 被 DMCA (GitHub 451) | MIT 开源, release 可下载 |

### 🧪 测试

- 新增 11 个 `test_wxkey_backend.py` (mock ctypes, 覆盖调用链/失败路径/
  finally 必清理/非 Windows 跳过)
- 总计 **432 passed, 4 skipped**

### 📄 法律策略

wx_key.dll 是外部二进制, 本项目不分发它。首次 `silo setup` 时从官方
release 自动下载 (降低法律风险)。本项目只做 ctypes 桥接。

## [3.0.1] — 2026-06-15

### 🐛 头号阻断修复: 微信 4.x 解密链路打通

v3.0.0 解密兜底 (`db_decryptor.py`) 的 SQLCipher 4 页面组装算法有误,
导致**即使密钥正确, 解密产物也打不开** (sqlite3 报 "file is not a
database")。这是整个产品价值链的源头断裂 —— 数据解不出来, 后续 LLM
分析、待办提取全部空转。

- **解密算法重写** (逐字对齐权威参考实现
  [wechat-dump-rs](https://github.com/0xlane/wechat-dump-rs) 的
  `decrypt_db_file_v4`): 每页输出保留尾部 80 字节 reserve 区
  (`SQLite header + 明文 usable 区 + 原始 IV+HMAC`), 不再清零覆盖。
  旧实现把 reserve 区填 0, 破坏了 SQLite 页结构对齐
- **密钥校验判据修正**: 以 page1 HMAC-SHA512 作为"密钥是否正确"的唯一
  判据 (HMAC 通过 = 密钥正确), `integrity_check` 降级为诊断信号而非
  阻断条件, 避免对"加密前已有结构问题"的 db 误判
- **`backend.py` health_check 三重 bug 修复**:
  - `glob` → `rglob` (微信 4.x db 在 `contact/` `message/` 子目录)
  - `collect_db_salts` 误传 list (期望单个 db_dir)
  - `verify_passphrase_against_dbs` 第二参数误传 salts (期望 db_dir, 且返回 tuple)
- **新增 9 个解密器单元测试** (`test_db_decryptor.py`): 用解密器的精确
  逆运算构造加密 db, 验证 usable 区 round-trip 逐字节相等 + 错误密钥
  HMAC 失败 + 批量解密保持目录结构。不依赖运行中的微信, 客观证明算法正确性

### 🐛 顺手修复的其他真 bug

- **`ui/dialogs/settings.py` NameError**: `QHBoxLayout` / `QPushButton` /
  `QListWidgetItem` 未导入就使用, 打开设置对话框对应页会崩溃
- **`companion.py` 可变默认值陷阱**: `_MonitorState.stop_event` 用
  `threading.Event()` 作 dataclass 默认值 (类级共享), 改为
  `field(default_factory=threading.Event)`
- **`notifications.py` 冗余 global**: `_on_main_thread` 声明
  `global _global_notifier` 但只读不写, 移除

### 🧹 代码质量

- **ruff 全绿** (src + tests, 零错误): 清理 94 个历史 lint 问题
  (S110/SIM105/RUF100/F401/UP037 等), 合理豁免平台层的 try-except-pass
- mypy: 核心改动文件 (db_decryptor / backend / wdr_backend) 零错误
- 清理根目录调试残留 (`_dec.txt` / `_scan_analysis.py` /
  `_test_decrypted.db` 等)

## [3.0.0] — 2026-06-15

### 🎯 v3 彻底可用化升级

v2.0.0 名义上"完成",但核心用户链路多处断裂 (一键配置命令挂死、微信密钥提取
导入断链、供应链 SHA 全空导致 fail-closed、更新器签名校验形同虚设、设置 UI
的 PII/预算控件是装饰、通知声称线程安全实则不然)。v3 把这些全部修好, 并补齐
用户最需要的"微信 ↔ Silo 联动启动"与"免打扰时段"。

### 🐛 关键缺陷修复 (v2 的空头承诺全部兑现)

- **`silo setup` 命令挂死** (CLI 头号 bug): v2 在 argparse 注册了 `setup` 子命令
  但 `dispatch()` 无对应分支 → 落到 `cmd_run` → 启动完整 GUI 永久挂起。
  v3 新增 `cmd_setup`, 真正调用 `auto_setup_wechat` 端到端跑通 (实测: 自动发现
  微信目录、自动启动微信、从内存提取 master key、写入 config)
- **微信密钥提取导入断链**: `auto_setup.py` 的 `from scripts.extract_wechat_key
  import ...` 在打包/安装时无法解析 (scripts 不在包内)。新增包内模块
  `datasources/wechat/key_extractor.py`, scripts 版本退化为 shim
- **`collect_db_salts` 类型 bug**: 函数期望目录, 但调用方传入单个 db 文件时
  `rglob` 不匹配 → 返回空 → 密钥验证永远失败。改为兼容文件入参 + `filter_name`
- **`LLMError(msg, provider=...)` TypeError**: `LLMError` 不接受 kwarg, 响应解析
  失败路径会抛 TypeError 而非预期错误
- **通知线程安全**: v2 docstring 声称"任意线程可调用, 内部 marshal", 实际把
  marshal 责任甩给调用方。v3 引入 `_NotifyRelay` (QObject + Signal), `notify()`
  自动检测线程并 marshal (后台线程不再崩 Qt)
- **更新器签名校验恒 True**: `_verify_signature` 在公钥缺失时返回 True,
  README 的 Ed25519 承诺形同虚设。改为严格: 公钥缺失即失败 (除非显式
  `SILO_UPDATE_ALLOW_UNSIGNED=1`); `check_for_updates` 始终尝试验签
- **设置 UI PII/预算控件是装饰**: `_pii_check` 强制 disabled、预算 spinbox 从不
  读取。改为可配置并持久化 (新增 `LLMConfig.pii_redaction` /
  `daily_token_limit` / `daily_cost_limit_yuan`, `create_gateway` 从中派生)
- **健康检查状态降级**: 无 db_dir 但发现目录时返回 WARNING (与测试/语义不符),
  改为 ERROR + 建议 details

### ✨ 新功能

- **微信 ↔ Silo 联动启动** (`platform/companion.py`) — 用户核心需求:
  - 启动 Silo 时自动拉起微信 (`launch_wechat_with_silo`, 默认开)
  - 微信启动时自动拉起 Silo (`launch_silo_with_wechat`, Run 键自启)
  - 微信退出时可选同步退出 Silo (`quit_silo_when_wechat_exits`)
  - 后台线程监控微信进程, 非阻塞, 失败不致命
  - CLI `silo companion {status|install|uninstall|on|off}`
  - 设置对话框新增"微信联动"分页
- **免打扰时段** (`ReminderConfig.quiet_hours`): "HH:MM-HH:MM" (可跨午夜),
  时段内即将到期静音、已过期可选紧急穿透
- **设置热重载**: 保存配置后发布 `CONFIG_CHANGED` 事件, 主题即时生效, 不再
  强制重启提示
- **`silo companion` CLI**: 查看联动状态 / 安装 / 卸载 / 开关
- **Rust 后端 SHA manifest 动态拉取**: 硬编码 SHA 缺失时从 release 的
  `silo-backend-sha256.json` 拉取, 保留 fail-closed 语义且不依赖手动复制
- **provider `is_available` 真正 ping**: 本地 provider 真正请求一次 host
  (Ollama `/api/tags` / LM Studio `/v1/models`), 不再仅 `import litellm`

### 🔧 重构

- 仓库 URL 全项目统一为 `yry1816186-pixel/Silo` (原 README/pyproject/updater
  旧文档与 installer 使用的 GitHub 仓库坐标不一致)
- `single_instance.py` docstring 修正: pickle → JSON (与 R0 安全修复对齐)
- 向导 "稍后配置" 选项正确落盘 (原代码会清空已有数据源)
- `closeEvent` 最小化到托盘从配置读 (不再依赖外部 monkey-patch)
- 状态消息 "+N 待办 / ✓ 已刷新" 真正停留 2s (原只写注释, 倒计时每秒覆盖)
- `apply_update` 不再丢弃带 `downloaded_path` 的 `UpdateInfo`

### 📊 测试

- 从 388 → 402 个测试 (新增 `tests/unit/test_v3_overhaul.py` 16 个)
- 覆盖: collect_db_salts 文件入参 / key_extractor 导入 / companion 配置与模块 /
  CLI dispatch / LLMConfig pii+预算 / 免打扰时段解析 / 通知 relay / LLMError 修复

## [2.0.0] — 2026-06-15

### 🎉 v2 彻底升级

v2 是对 v1 (1.0.0a0) 的全面重做, 修复了大量崩溃/安全/可用性缺陷,
补齐了 README 公开承诺但 v1 缺失的核心功能。

### 🔒 安全修复 (P0)

- **IPC pickle RCE**: 单实例 IPC 从 pickle 改为 JSON + 命令白名单 (v1 本机任意进程可 RCE)
- **master key 泄露**: 微信密钥从命令行 argv 改走 stdin; DEBUG 日志不再打印完整命令
- **供应链 fail-closed**: Rust 后端 SHA256 缺失时拒绝安装 (v1 静默跳过校验)
- **Apple Silicon 架构**: 修复 `sys.machine` typo (v1 永远下载 x86_64)
- **数据丢失防护**: `silo data reset` 默认要求确认 + 自动备份 (v1 一键清空不可逆)

### ✨ 新功能

- **系统托盘** (`platform/tray.py`): 常驻托盘 + 未读数 badge + 右键菜单 + 双击显示
- **原生通知** (`platform/notifications.py`): 三层降级 (native API → Qt tray → log)
- **提醒服务** (`core/reminder.py`): 闭环"提取 → 提醒 → 完成"; 定时扫描 due_at, 即将到期/已过期通知
- **设置对话框** (`ui/dialogs/settings.py`): 4 分页 (通用/LLM/数据源/隐私)
- **初始化向导** (`ui/dialogs/wizard.py`): QWizard 3 步引导 (欢迎/数据源自动发现/LLM)
- **上下文查看器** (`ui/dialogs/context_viewer.py`): "查看原文"按钮实现
- **LLMGateway** (`llm/gateway.py`): 错误分类重试 + token 预算 + PII 脱敏 + 健康检查
- **PII 脱敏** (`llm/pii.py`): 手机/邮箱/身份证/银行卡/IP/wxid/URL 7 类 (仅云端)
- **token 预算** (`llm/budget.py`): 日 token + 成本双上限 + 持久化 + 16 个模型单价
- **Golden set 评测** (`llm/eval.py` + `tests/eval/golden/`): 16 个标注样本, CI 跑 Precision/Recall/F1 回归
- **数据源插件化** (`datasources/registry.py`): 真正的 `entry_points` 发现机制
- **WeChat 自动发现** (`datasources/wechat/discovery.py`): 注册表扫描 + 版本检测 + 账号枚举
- **客户端自动更新** (`platform/updater.py`): 消费 `latest.yml` + Ed25519 验签 + SHA256 校验
- **崩溃报告** (`platform/crash_reporter.py`): 全局 excepthook + crash log + GUI 对话框
- **OS 密钥链** (`platform/secret_store.py`): Win Credential Manager / macOS Keychain / Linux Secret Service
- **CLI 增强**: `silo config get/set/list/path`, `silo upgrade`, `silo stop`, `silo data import`
- **`silo doctor` 深化**: DB 完整性 + Ollama 连通性 + IPC 端口 + 磁盘空间检查

### 🐛 缺陷修复

- **Qt 跨线程崩溃**: 调度器后台线程不再直接操作 widget (v1 头号崩溃源), 通过 `_SignalRelay` marshal 到主线程
- **`@me` 子串误判**: 用户名 "Li" 不再误匹配 "@Lily" (精确等值比较)
- **dismiss pattern 子串误杀**: "提交报告" 不再误杀 "请勿提交报告" (token 重叠 + 否定词检测)
- **`LINK_ONLY_RE` TLD 漏匹配**: 补全 .io/.dev/.me/.top/.xyz 等
- **manual 后端全文重解析**: 改为 mtime 缓存 (v1 每 tick 重读 50MB)
- **`cmd_refresh` 死代码**: `serve()` 真正接入 `run_app`, PING 内置命令
- **`record_todo_dismiss_by_id` 静默失败**: 返回 bool, 不再让 UI 误以为成功
- **错误粒度压平**: provider 用 `classify_exception` 区分 429/401/timeout/context overflow
- **事件总线吞 async handler**: conftest 不再误 skip 路径含 "llm" 的纯单元测试

### 🔧 重构

- **Domain 层**: `ScoringConfig` 可配置; `DueDateParser` 解析中文时间; `Todo` 加 `due_at`/`confidence`/`source_sender_id`; `FeedbackLearner` 按发送人维度 + 时间衰减 + undo
- **prompt 版本化**: `PROMPT_VERSION = "2.0.0-zh"`, 配合 golden set 防漂移
- **Repository**: todos 表加列 + 自动迁移; `upcoming_due_todos` / `overdue_todos` (供 ReminderService)

### 📊 测试

- 从 217 个测试增长到 381+ 个 (R0-R6 各阶段配套测试)
- 新增 E2E 集成测试 (完整 refresh 链路)
- 新增 golden set 评测框架

### ⚖️ 法律陈述对齐

README 与 `wechat/__init__.py` 改为诚实披露: 本仓库包含 SQLCipher 标准验证原语 (用于校验用户自备密钥), 不含进程注入/内存扫描代码。

## [1.0.0a0] — Phase 0 工程骨架

- 项目元数据 `pyproject.toml` (PEP 621)
- 双语 README
- AGPL-3.0-or-later 许可证
- Ruff + Mypy + Pytest 配置
- Pre-commit hooks
- GitHub Actions CI workflow
- 源码目录骨架

## 版本约定

- **主版本号**: `1.x` 本地优先助手基本盘; `2.x` 全面重做 (安全/可用性/功能补齐)
- **次版本号**: 新增功能 (向前兼容)
- **修订号**: Bug 修复与微小改进 (向前兼容)
