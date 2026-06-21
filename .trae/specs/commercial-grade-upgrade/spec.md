# 顶级商业化全方位升级 Spec

## Why

思路 Silo 已迭代至 v4.8.0 (631 测试, mypy strict, ruff 全规则, 4 套主题, 命令面板, AI 助手), 但距离"全世界顶级有影响力项目"仍有系统性差距: (1) **零失误门槛未达** — 5 failed / 14 errors 阻断发布; (2) **测试覆盖率仅 15%** — core/_mappers / wechat 解密链路 / cli handlers / llm/models 大片零测试, 不符合商业级质量门禁; (3) **UI 功能缺口显著** — 待办不可编辑/删除、i18n/DensityMode/Spinner/Skeleton/errorBanner 均为"装饰性"实现未接线、a11y 覆盖率仅 8%、会话/文件 Tab 不可交互; (4) **工程化闭环不完整** — 覆盖率门禁未强制、无 Dependabot、锁文件无 hash pinning、仅 Windows 单平台、无 API 参考文档。本次升级以"零失误 → 覆盖率跃升 → UI 现象级 → 功能完整 → 工程顶级 → 全验证"六阶段推进, 使 Silo 达到可对标 Notion / Linear 级别的顶级商业桌面应用标准。

## What Changes

### Phase 1: 零失误修复 (P0 — 阻断发布)
- **新增 `tzdata` 运行时依赖**: Windows Python 3.14 不附带 IANA 时区数据库, `ZoneInfo("Asia/Shanghai")` 抛 `ZoneInfoNotFoundError`。加入 `pyproject.toml` 平台条件依赖 `tzdata; sys_platform == "win32"`, 一次性消除 14 errors + 3 failures。
- **修复 `ollama_pull.py` HTTPError 资源泄漏**: `except urllib.error.HTTPError` 分支调用 `e.read()` 后未显式 `e.close()`, GC 隐式清理触发 `ResourceWarning`, 被 `filterwarnings = ["error"]` 升级为测试失败。改为 `try/finally` 确保关闭。
- **消除 `test_wxkey_backend` flaky 测试**: `test_extract_key_timeout_returns_none_and_cleans` 用 `timeout=0.5` + 真实 `time.time()`, 满负载下 0.5s 内可能未完成 2 次轮询。改为 mock `time.time` 控制截止线, 与墙钟解耦。

### Phase 2: 测试覆盖率跃升 (P0 — 质量门禁)
- **新增 `tests/unit/core/test_mappers.py`**: 覆盖 `core/_mappers.py` 全部 7 个 `row_to_*` 函数 (DB Row → 领域对象映射, 数据完整性关键路径)。
- **新增 `tests/unit/datasources/wechat/test_rust_bridge.py`**: 覆盖 `ensure_backend` / `decrypt_databases` / `backend_health` / `_parse_backend_output` (mock 子进程 + fixture DB)。
- **新增 `tests/unit/datasources/wechat/test_binary_manager.py`**: 覆盖 `download_backend` / `check_for_updates` / `uninstall_backend` / `sha256_file` / `is_backend_installed` (mock HTTP + 文件系统)。
- **新增 `tests/unit/datasources/wechat/test_wdr_backend.py`**: 覆盖 `find_wdr` / `extract_key_with_wdr` / `decrypt_with_wdr` / `decrypt_all_with_wdr` (mock 子进程)。
- **新增 `tests/unit/datasources/wechat/test_auto_setup.py`**: 覆盖 `auto_setup_wechat` 主流程状态机 (mock 全部平台调用)。
- **新增 `tests/unit/llm/test_models.py`**: 覆盖 `detect_device_tier` / `recommend_models` / `pick_best_ollama_model` / `get_device_ram_gb` / 各平台 `_vram_*` (mock `platform.system` / `subprocess`)。
- **扩充 `tests/unit/cli/test_cli_handlers.py`**: 覆盖 `cmd_doctor` / `cmd_init` / `cmd_run` / `cmd_setup` / `cmd_upgrade` / `cmd_companion` / `cmd_refresh` / `cmd_stop` / `cmd_add` / `cmd_data` / `_data_export` / `_data_reset` (capsys + tmp_path + mock)。
- **新增 `tests/unit/datasources/wechat/test_key_extractor.py`**: 覆盖 `find_weixin_pid` / `scan_process_memory` / `extract_key` 纯逻辑分支 (mock Windows API)。
- **新增 `tests/unit/test_app_run.py`**: 覆盖 `app.run_app` 装配与早期退出分支 (mock Qt / scheduler / 单实例锁)。
- **目标**: 非 UI 模块覆盖率从 ~15% 跃升至 ≥ 80%。

### Phase 3: UI/UX 现象级提升 (P1 — 用户体验)
- **接线 i18n**: 在 `app.py:create_app()` 调用 `install_translator`; 设置保存后 `reload_translator`; 用 `pyside6-lupdate` 生成 `.ts`, `pyside6-lrelease` 编译 `.qm`; 逐步用 `tr()` 包裹硬编码中文; 创建 `resources/i18n/` 目录。
- **接线 DensityMode**: 设置"外观"Tab 加密度切换 (comfortable/compact); `generate_qss` 接受 `tokens_for_density(mode)` 参数。
- **接线 Spinner**: 刷新时显示 `Spinner` 替代文本"刷新中…"; AI 助手"正在查找相关信息"时显示 `Spinner`。
- **接线 Skeleton**: `render_todos` / `render_files` / `render_sessions` 入口判断 `_is_refreshing`, 是则先渲染 3 个骨架屏。
- **接线 errorBanner**: 刷新失败时在列表顶部置顶 `errorBanner` (替代仅 Toast), 用户持续可见直至下次成功。
- **系统主题跟随**: `MainWindow.__init__` 连接 `QGuiApplication.styleHints().colorSchemeChanged`, 主题为 `system` 时自动重解析 palette 并 `_apply_theme()`。
- **a11y 覆盖率提升**: 所有 QLineEdit/QComboBox/QTabBar 加 `setAccessibleName`; 对话框加 `setAccessibleDescription`; 关键操作按钮加 `whatsThis`; 主窗口 `setTabOrder` 统一。
- **快捷键帮助**: F1 打开快捷键列表对话框; 命令面板加"显示快捷键"动作。
- **撤销机制**: `record_todo_done_by_id` / `record_todo_dismiss_by_id` 后 Toast 显示"撤销"按钮, 5 秒内点击恢复。
- **创建 `resources/fonts/` 目录**: 与 `pyproject.toml` package-data 声明一致 (或下载 Inter + HarmonyOS Sans SC 字体)。

### Phase 4: 功能完整性 (P1 — 产品力)
- **待办编辑对话框**: 复用 `OnboardingWizard` 模式, 支持修改标题/详情/优先级/截止时间; `TodoCard` 菜单加"编辑"项; `todo_action` 信号加 `edit` 动作。
- **待办删除**: `todo_action` 信号加 `delete` 动作; `trash-2.svg` 图标接线; 数据库软删除 (`status = DELETED`)。
- **待办批量操作**: 卡片支持 Ctrl+点击多选, 顶部出现批量操作栏 (完成/忽略/推迟/导出)。
- **会话 Tab 可交互**: 会话行点击打开 `ContextViewerDialog` 风格的会话详情对话框, 显示完整摘要 + 消息列表。
- **文件 Tab 增强**: 文件行加"打开"按钮 (`os.startfile`) 和"在文件夹中显示" (`subprocess` explorer /select)。
- **搜索/筛选全 Tab 覆盖**: 文件 Tab 和会话 Tab 的搜索框 `setEnabled(True)`, 支持关键词搜索。
- **AI 助手流式输出 + Markdown**: `QTextDocument` 渲染 Markdown; agent 支持 `on_chunk` 回调, 实时追加文本。
- **AI 助手工具调用卡片**: 显示 agent 调用了哪些工具 (搜索消息/查文件/查待办), 每步可展开查看参数和结果。
- **AI 助手来源卡片**: `_format_sources` 文本改为可点击的 Chip 列表, 点击跳转到对应待办/文件/消息上下文。
- **设置对话框拆分 Tab**: 新增"通知"Tab (quiet_hours + 系统通知开关 + 声音)、"外观"Tab (主题 + 密度 + 字体大小)、"快捷键"Tab (只读列表 + 重置默认)、"关于/更新"Tab (版本 + 检查更新按钮)。
- **更新检查 UI**: 设置"关于"Tab 加"检查更新"按钮, 调用 `check_for_updates`, 有更新时弹对话框提示下载安装。

### Phase 5: 工程化顶级 (P2 — 信任与可维护性)
- **强制覆盖率门禁**: `pyproject.toml` 的 `addopts` 加 `--cov-fail-under=80`; ci.yml 的 `fail_ci_if_error` 改为 `true`。
- **配置 Dependabot**: 新增 `.github/dependabot.yml`, 监控 pip + github-actions 依赖, 每周 PR。
- **hash pinning 锁文件**: 用 `pip-compile --generate-hashes` 或 `uv lock` 替换手动维护的 `requirements.lock`; 修复陈旧 "v2.0.0" 注释。
- **接入 mkdocstrings**: mkdocs.yml 启用 mkdocstrings-python, 为 `silo.core` / `silo.llm` 公开 API 自动生成参考文档。
- **修复 mkdocs 搜索语言**: `search.lang` 改为 `zh` + `en` (需 jieba 分词支持)。
- **i18n 纳入 CI**: ci.yml 增加 job 跑 `update_translations.py --compile`, 校验 .qm 与源码同步; release.yml 构建前编译翻译。
- **CHANGELOG 规范化**: 增加 `[Unreleased]` 段; 用 `git-cliff` 或 `towncrier` 从 Conventional Commits 自动生成。
- **Inno Setup 升级检测**: `silo.iss` 的 `InitializeSetup` 增加已安装版本比较, 避免降级安装。
- **治理邮箱去占位**: CODE_OF_CONDUCT.md / SECURITY.md 中的占位邮箱替换为真实邮箱。

### Phase 6: 全验证 (P0 — 与各阶段同步)
- **631+ 测试全绿**: 修复 + 新增测试后所有测试通过 (0 failed / 0 errors), skipped ≤ 4。
- **mypy strict 全绿**: 78+ 文件 0 错误。
- **ruff 全规则全绿**: 0 警告。
- **eval golden set F1=100%**: 30 条规则基线不退化。
- **覆盖率 ≥ 80%**: 非 UI 模块覆盖率达商业级门禁。

## Impact

- **Affected specs**: 无既有 spec 文档 (本项目无 `.trae/specs` 历史)。
- **Affected code** (按 Phase 分):
  - Phase 1: `pyproject.toml` / `src/silo/llm/ollama_pull.py` / `tests/unit/datasources/wechat/test_wxkey_backend.py`
  - Phase 2: 新增 9 个测试文件 + 扩充 1 个; 覆盖 `core/_mappers` / `datasources/wechat/*` / `llm/models` / `cli/*` / `app.py`
  - Phase 3: `src/silo/ui/i18n.py` / `app.py` / `main_window.py` / `list_renderer.py` / `widgets/common.py` / `themes/manager.py` / `dialogs/settings.py` / 新增 `resources/i18n/` + `resources/fonts/`
  - Phase 4: `widgets/todo_card.py` / `list_renderer.py` / `dialogs/ai_assistant.py` / `dialogs/settings.py` / `app_wiring.py` / `core/repository.py` / `core/models.py`
  - Phase 5: `pyproject.toml` / `.github/dependabot.yml` / `requirements.lock` / `mkdocs.yml` / `installer/silo.iss` / `CHANGELOG.md` / `CODE_OF_CONDUCT.md` / `SECURITY.md`
- **Affected tests**: 14 errors + 5 failures → 0; 总测试数 631 → 700+ (新增 ~70 测试)。
- **Breaking changes**: 无 (所有改动均为 bug fix + 功能增强 + 测试补充, 不破坏现有 API)。

## ADDED Requirements

### Requirement: Windows 时区数据可用性

The system SHALL provide IANA timezone data on all platforms, ensuring `ZoneInfo("Asia/Shanghai")` never raises `ZoneInfoNotFoundError`.

#### Scenario: Windows Python 3.14 无系统时区数据
- **WHEN** 应用在 Windows Python 3.14 上运行, 系统未注册 IANA 时区
- **THEN** `tzdata` pip 包提供时区数据库, `ZoneInfo("Asia/Shanghai")` 正常返回
- **AND** 所有依赖时区的代码路径 (due_date 解析 / quick_add 优先级推断 / agent 上下文日期解析) 正常工作

### Requirement: HTTPError 资源零泄漏

The system SHALL explicitly close all `urllib.error.HTTPError` response objects after reading, preventing `ResourceWarning` under `filterwarnings = ["error"]`.

#### Scenario: Ollama pull 返回 404
- **WHEN** `pull_model` 调用 Ollama `/api/pull` 端点返回 HTTP 404
- **THEN** `HTTPError` 对象的 response body 被读取用于日志
- **AND** `HTTPError` 对象被显式 `close()`, 不产生 `ResourceWarning`
- **AND** 函数返回 `False`, 调用方收到明确的失败信号

### Requirement: 测试与墙钟解耦

The system SHALL ensure timeout-based unit tests do not depend on wall-clock time, eliminating flaky failures under load.

#### Scenario: 满负载测试套件下的轮询超时测试
- **WHEN** `test_extract_key_timeout_returns_none_and_cleans` 在 631+ 测试满负载下运行
- **THEN** `time.time` 被 mock 为可控序列, `time.sleep` 被 mock 为 no-op
- **AND** 测试断言 `PollKeyData.call_count >= 2` 在任何负载下都稳定通过
- **AND** `CleanupHook` 在 finally 中必调的断言不受超时影响

### Requirement: 非 UI 模块测试覆盖率 ≥ 80%

The system SHALL maintain ≥ 80% test coverage on all non-UI modules (`core` / `llm` / `datasources` / `scheduler` / `platform` / `agent` / `app.py`), enforced by `--cov-fail-under=80` in CI.

#### Scenario: CI 覆盖率门禁
- **WHEN** CI 运行 `pytest --cov=silo --cov-fail-under=80`
- **THEN** 非 UI 模块覆盖率达 80% 以上
- **AND** 若覆盖率低于 80%, CI 失败, 阻断合并

### Requirement: i18n 完整接线

The system SHALL provide functional internationalization, with `tr()` wrapping all user-visible strings, `.ts/.qm` translation files compiled in CI, and language switching taking effect without restart.

#### Scenario: 用户在设置中切换语言
- **WHEN** 用户在设置对话框将语言从 zh-CN 切换到 en-US 并保存
- **THEN** `reload_translator` 被调用, 所有 `tr()` 包裹的文本立即切换为英文
- **AND** 无需重启应用
- **AND** 缺失翻译安全回退到源语言, 不报错

### Requirement: 待办完整生命周期管理

The system SHALL support the full todo lifecycle: create / read / update / delete / complete / dismiss / postpone / batch-operate, with undo support.

#### Scenario: 用户编辑待办
- **WHEN** 用户点击待办卡片的"更多"菜单, 选择"编辑"
- **THEN** 弹出编辑对话框, 预填当前标题/详情/优先级/截止时间
- **AND** 用户修改后保存, 数据库更新, UI 刷新
- **AND** `todo_action` 信号发射 `edit` 动作

#### Scenario: 用户撤销完成操作
- **WHEN** 用户点击"完成"按钮, 待办标记为已完成
- **THEN** Toast 显示"已完成" + "撤销"按钮
- **AND** 5 秒内点击"撤销", 待办恢复为未完成状态

### Requirement: AI 助手流式输出与工具调用透明

The system SHALL display AI assistant responses with streaming output, Markdown rendering, tool call cards, and clickable source chips.

#### Scenario: AI 助手流式回答
- **WHEN** 用户发送问题, agent 开始执行
- **THEN** 回答区域实时追加文本 (流式), 而非一次性显示
- **AND** 工具调用步骤以可展开卡片显示 (工具名 + 参数 + 结果)
- **AND** 来源以可点击 Chip 列表显示, 点击跳转到对应待办/文件/消息上下文
- **AND** Markdown 语法正确渲染 (代码块/列表/链接/加粗)

### Requirement: 设置对话框完整分页

The system SHALL provide a settings dialog with tabs: 通用 / 通知 / 外观 / 快捷键 / 隐私 / 关于, covering all configurable options.

#### Scenario: 用户调整外观设置
- **WHEN** 用户在"外观"Tab 切换主题为"跟随系统" + 密度为"紧凑" + 字体大小为"大"
- **THEN** 主题立即应用, OS 切换深浅色时自动跟随
- **AND** 密度切换后间距缩小 28%, 立即生效
- **AND** 字体大小应用到所有文本

## MODIFIED Requirements

### Requirement: 测试质量门禁

[原] 631 测试收集, 容许少量 failure/error。
[改] 700+ 测试收集, **0 failed / 0 errors**, skipped ≤ 4 (仅平台限制)。mypy strict 0 错误, ruff 0 警告, eval golden set F1=100%, 非 UI 覆盖率 ≥ 80%。

### Requirement: UI 渲染层

[原] `ListRenderer` 渲染待办/文件/会话三个 Tab, 搜索仅限待办 Tab。
[改] `ListRenderer` 渲染待办/文件/会话三个 Tab, **三个 Tab 均支持搜索/筛选**; 刷新时显示骨架屏; 刷新失败时置顶 errorBanner; 会话行可点击打开详情; 文件行可打开文件/所在文件夹。

### Requirement: 主题系统

[原] 四套主题 (MIDNIGHT/DARK/LIGHT_COOL/LIGHT_WARM), 启动时解析一次。
[改] 四套主题 + **系统主题实时跟随** (`colorSchemeChanged` 信号) + DensityMode 接线 (comfortable/compact) + 字体大小偏好。

## REMOVED Requirements

无。
