# Tasks

## Phase 1: 零失误修复 (P0 — 阻断发布)

- [x] Task 1: 新增 `tzdata` 运行时依赖, 消除 Windows Python 3.14 时区数据缺失
  - [x] SubTask 1.1: 在 `pyproject.toml` 的 `dependencies` 列表中新增 `tzdata; sys_platform == "win32"` (平台条件依赖, Unix 上不安装)
  - [x] SubTask 1.2: 运行 `pip install -e ".[dev]"` 安装新依赖, 验证 `ZoneInfo("Asia/Shanghai")` 在 Windows 上正常返回
  - [x] SubTask 1.3: 运行 `tests/unit/core/test_due_date.py` (14 errors → 0)、`tests/unit/core/test_quick_add.py` (2 failures → 0)、`tests/unit/agent/test_tools.py::test_get_message_context_parses_month_day` (1 failure → 0), 全部通过

- [x] Task 2: 修复 `ollama_pull.py` HTTPError 资源泄漏, 消除 ResourceWarning
  - [x] SubTask 2.1: 在 `src/silo/llm/ollama_pull.py` 的 `pull_model` 函数 `except urllib.error.HTTPError` 分支, 改为 `try/finally` 确保 `e.close()` 必调 (用 `contextlib.suppress(Exception)` 包裹 close 防止二次异常)
  - [x] SubTask 2.2: 运行 `tests/unit/llm/test_ollama_pull.py::test_pull_model_returns_false_on_http_error`, 验证不再产生 `ResourceWarning` / `PytestUnraisableExceptionWarning`

- [x] Task 3: 消除 `test_wxkey_backend` flaky 测试, 与墙钟解耦
  - [x] SubTask 3.1: 修改 `tests/unit/datasources/wechat/test_wxkey_backend.py::test_extract_key_timeout_returns_none_and_cleans`, 增加 `patch.object(wk.time, "time", side_effect=...)` mock `time.time` 返回可控序列 (如 `[0.0, 0.0, 0.1, 0.6, 0.6]` 模拟超时), 使 deadline 判断与墙钟无关
  - [x] SubTask 3.2: 验证测试在满负载 (`pytest -q` 全量) 下连续 3 次运行均稳定通过

## Phase 2: 测试覆盖率跃升 (P0 — 质量门禁)

- [ ] Task 4: 新增 `tests/unit/core/test_mappers.py` — 覆盖 `core/_mappers.py` 全部 7 个 `row_to_*` 函数
  - [ ] SubTask 4.1: 为 `row_to_todo` / `row_to_contact` / `row_to_session` / `row_to_file` / `row_to_weight` / `row_to_feedback` / `row_to_run` 各写 2-3 个测试 (正常值 / None / 边界)
  - [ ] SubTask 4.2: 验证 `core/_mappers.py` 覆盖率达 90%+

- [ ] Task 5: 新增 `tests/unit/datasources/wechat/test_rust_bridge.py` — 覆盖 Rust 解密桥接
  - [ ] SubTask 5.1: mock 子进程调用, 测试 `ensure_backend` / `decrypt_databases` / `backend_health` / `_parse_backend_output` 的正常与错误分支
  - [ ] SubTask 5.2: 验证 `rust_bridge.py` 覆盖率达 80%+

- [ ] Task 6: 新增 `tests/unit/datasources/wechat/test_binary_manager.py` — 覆盖二进制管理
  - [ ] SubTask 6.1: mock HTTP + 文件系统, 测试 `download_backend` / `check_for_updates` / `uninstall_backend` / `sha256_file` / `is_backend_installed` / `get_installed_version`
  - [ ] SubTask 6.2: 验证 `binary_manager.py` 覆盖率达 80%+

- [ ] Task 7: 新增 `tests/unit/datasources/wechat/test_wdr_backend.py` — 覆盖 WDR 备用解密
  - [ ] SubTask 7.1: mock 子进程, 测试 `find_wdr` / `extract_key_with_wdr` / `decrypt_with_wdr` / `decrypt_all_with_wdr`
  - [ ] SubTask 7.2: 验证 `wdr_backend.py` 覆盖率达 80%+

- [ ] Task 8: 新增 `tests/unit/datasources/wechat/test_auto_setup.py` — 覆盖自动配置流程
  - [ ] SubTask 8.1: mock 全部平台调用, 测试 `auto_setup_wechat` 主流程状态机 (未运行→启动→等待→提取→校验) + `_check_existing_valid_key` / `_start_wechat` / `_wait_wechat_ready` / `_find_weixin_exe`
  - [ ] SubTask 8.2: 验证 `auto_setup.py` 覆盖率达 70%+

- [ ] Task 9: 新增 `tests/unit/llm/test_models.py` — 覆盖设备探测与模型推荐
  - [ ] SubTask 9.1: mock `platform.system` / `subprocess`, 测试 `detect_device_tier` / `recommend_models` / `pick_best_ollama_model` / `get_device_ram_gb` / 各平台 `_vram_*` / `get_models_for_provider` / `format_ollama_pull_cmd`
  - [ ] SubTask 9.2: 验证 `llm/models.py` 覆盖率达 80%+

- [ ] Task 10: 扩充 `tests/unit/cli/test_cli_handlers.py` — 覆盖 CLI handler 层
  - [ ] SubTask 10.1: 用 `capsys` + `tmp_path` + mock 依赖, 测试 `cmd_doctor` / `cmd_init` / `cmd_run` / `cmd_setup` / `cmd_upgrade` / `cmd_companion` / `cmd_refresh` / `cmd_stop` / `cmd_add` / `cmd_data` / `_data_export` / `_data_reset`
  - [ ] SubTask 10.2: 验证 `cli/` 包整体覆盖率达 70%+

- [ ] Task 11: 新增 `tests/unit/datasources/wechat/test_key_extractor.py` — 覆盖密钥提取纯逻辑
  - [ ] SubTask 11.1: mock Windows API 句柄, 测试 `find_weixin_pid` / `scan_process_memory` / `extract_key` / `_collect_salts_for_verify` 的纯逻辑分支
  - [ ] SubTask 11.2: 验证 `key_extractor.py` 覆盖率达 60%+

- [ ] Task 12: 新增 `tests/unit/test_app_run.py` — 覆盖 `app.run_app` 主入口
  - [ ] SubTask 12.1: mock Qt / scheduler / 单实例锁, 测试 `run_app` 装配与早期退出分支
  - [ ] SubTask 12.2: 验证 `app.py` 覆盖率达 60%+

## Phase 3: UI/UX 现象级提升 (P1 — 用户体验)

- [ ] Task 13: 接线 i18n 系统
  - [ ] SubTask 13.1: 创建 `src/silo/ui/resources/i18n/` 目录, 用 `pyside6-lupdate` 生成 `zh-CN.ts` / `en-US.ts` 翻译源文件
  - [ ] SubTask 13.2: 在 `app.py:create_app()` 调用 `install_translator(app, settings.language)`; 设置保存后调用 `reload_translator`
  - [ ] SubTask 13.3: 逐步用 `tr()` 包裹 `main_window.py` / `list_renderer.py` / `dialogs/*.py` / `widgets/*.py` 中的硬编码中文 (优先用户可见文本)
  - [ ] SubTask 13.4: 用 `pyside6-lrelease` 编译 `.qm` 文件, 验证语言切换无需重启即时生效

- [ ] Task 14: 接线 DensityMode + 系统主题跟随
  - [ ] SubTask 14.1: 在设置"外观"Tab 加密度切换 (comfortable/compact); `generate_qss` 接受 `tokens_for_density(mode)` 参数
  - [ ] SubTask 14.2: `MainWindow.__init__` 连接 `QGuiApplication.styleHints().colorSchemeChanged`, 主题为 `system` 时自动重解析 palette 并 `_apply_theme()`

- [ ] Task 15: 接线 Spinner + Skeleton + errorBanner
  - [ ] SubTask 15.1: 刷新时显示 `Spinner` 替代文本"刷新中…"; AI 助手"正在查找相关信息"时显示 `Spinner`
  - [ ] SubTask 15.2: `render_todos` / `render_files` / `render_sessions` 入口判断 `_is_refreshing`, 是则先渲染 3 个骨架屏
  - [ ] SubTask 15.3: 刷新失败时在列表顶部置顶 `errorBanner` (替代仅 Toast), 用户持续可见直至下次成功

- [ ] Task 16: a11y 覆盖率提升 + 快捷键帮助 + 撤销机制
  - [ ] SubTask 16.1: 所有 QLineEdit/QComboBox/QTabBar 加 `setAccessibleName`; 对话框加 `setAccessibleDescription`; 关键操作按钮加 `whatsThis`; 主窗口 `setTabOrder` 统一
  - [ ] SubTask 16.2: F1 打开快捷键列表对话框; 命令面板加"显示快捷键"动作
  - [ ] SubTask 16.3: `record_todo_done_by_id` / `record_todo_dismiss_by_id` 后 Toast 显示"撤销"按钮, 5 秒内点击恢复

- [ ] Task 17: 创建 `resources/fonts/` 目录 + 字体下载
  - [ ] SubTask 17.1: 创建 `src/silo/ui/resources/fonts/` 目录 (或 `.gitkeep`)
  - [ ] SubTask 17.2: 下载 Inter (Latin) + HarmonyOS Sans SC (CJK) 字体放入该目录, 或更新 `fetch_icons.py` 脚本支持字体下载

## Phase 4: 功能完整性 (P1 — 产品力)

- [ ] Task 18: 待办编辑 + 删除 + 批量操作
  - [ ] SubTask 18.1: 新增 `TodoEditDialog` (复用 `OnboardingWizard` 模式), 支持修改标题/详情/优先级/截止时间; `TodoCard` 菜单加"编辑"项; `todo_action` 信号加 `edit` 动作
  - [ ] SubTask 18.2: `todo_action` 信号加 `delete` 动作; `trash-2.svg` 图标接线; `Repository` 加软删除方法 (`status = DELETED`)
  - [ ] SubTask 18.3: 卡片支持 Ctrl+点击多选, 顶部出现批量操作栏 (完成/忽略/推迟/导出)

- [ ] Task 19: 会话 Tab 可交互 + 文件 Tab 增强
  - [ ] SubTask 19.1: 会话行点击打开 `ContextViewerDialog` 风格的会话详情对话框, 显示完整摘要 + 消息列表
  - [ ] SubTask 19.2: 文件行加"打开"按钮 (`os.startfile`) 和"在文件夹中显示" (`subprocess` explorer /select)
  - [ ] SubTask 19.3: 文件 Tab 和会话 Tab 的搜索框 `setEnabled(True)`, 支持关键词搜索

- [ ] Task 20: AI 助手流式输出 + Markdown + 工具调用卡片 + 来源卡片
  - [ ] SubTask 20.1: `QTextDocument` 渲染 Markdown; `agent.engine.AgentEngine.run` 支持 `on_chunk` 回调, 实时追加文本
  - [ ] SubTask 20.2: 显示 agent 调用了哪些工具 (搜索消息/查文件/查待办), 每步可展开查看参数和结果
  - [ ] SubTask 20.3: `_format_sources` 文本改为可点击的 Chip 列表, 点击跳转到对应待办/文件/消息上下文

- [ ] Task 21: 设置对话框拆分 Tab + 更新检查 UI
  - [ ] SubTask 21.1: 新增"通知"Tab (quiet_hours + 系统通知开关 + 声音)、"外观"Tab (主题 + 密度 + 字体大小)、"快捷键"Tab (只读列表 + 重置默认)、"关于/更新"Tab (版本 + 检查更新按钮)
  - [ ] SubTask 21.2: 设置"关于"Tab 加"检查更新"按钮, 调用 `check_for_updates`, 有更新时弹对话框提示下载安装

## Phase 5: 工程化顶级 (P2 — 信任与可维护性)

- [ ] Task 22: 强制覆盖率门禁 + Dependabot + hash pinning
  - [ ] SubTask 22.1: `pyproject.toml` 的 `addopts` 加 `--cov-fail-under=80`; ci.yml 的 `fail_ci_if_error` 改为 `true`
  - [ ] SubTask 22.2: 新增 `.github/dependabot.yml`, 监控 pip + github-actions 依赖, 每周 PR
  - [ ] SubTask 22.3: 用 `pip-compile --generate-hashes` 或 `uv lock` 替换手动维护的 `requirements.lock`; 修复陈旧 "v2.0.0" 注释

- [ ] Task 23: mkdocstrings + 搜索语言 + i18n CI + CHANGELOG 规范化
  - [ ] SubTask 23.1: mkdocs.yml 启用 mkdocstrings-python, 为 `silo.core` / `silo.llm` 公开 API 自动生成参考文档
  - [ ] SubTask 23.2: mkdocs.yml `search.lang` 改为 `zh` + `en` (需 jieba 分词支持)
  - [ ] SubTask 23.3: ci.yml 增加 job 跑 `update_translations.py --compile`, 校验 .qm 与源码同步; release.yml 构建前编译翻译
  - [ ] SubTask 23.4: CHANGELOG.md 增加 `[Unreleased]` 段; 评估 `git-cliff` 或 `towncrier` 从 Conventional Commits 自动生成

- [ ] Task 24: Inno Setup 升级检测 + 治理邮箱去占位
  - [ ] SubTask 24.1: `installer/silo.iss` 的 `InitializeSetup` 增加已安装版本比较, 避免降级安装
  - [ ] SubTask 24.2: `CODE_OF_CONDUCT.md` / `SECURITY.md` 中的占位邮箱 (`conduct@silo-assistant.dev` / `security@silo-assistant.dev`) 替换为真实邮箱

## Phase 6: 全验证 (P0 — 与各阶段同步)

- [ ] Task 25: 全量回归验证
  - [ ] SubTask 25.1: 运行 `pytest -q` 全量, 确认 `0 failed / 0 errors`, skipped ≤ 4, 覆盖率 ≥ 80%
  - [ ] SubTask 25.2: 运行 `ruff check src tests` + `ruff format --check src tests`, 确认 0 警告
  - [ ] SubTask 25.3: 运行 `mypy src/silo`, 确认 0 错误
  - [ ] SubTask 25.4: 运行 `python -m silo eval` (规则基线), 确认 golden set F1=100%
  - [ ] SubTask 25.5: 重复运行 `pytest -q` 连续 2 次, 确认无 flaky
  - [ ] SubTask 25.6: 更新 `CHANGELOG.md`, 记录本次全方位升级

# Task Dependencies

## Phase 1 (并行)
- Task 1, 2, 3 可并行 (独立修复点)

## Phase 2 (依赖 Phase 1)
- Task 4-12 可并行 (独立测试文件)
- 依赖: Task 1 (tzdata 修复后 due_date / quick_add 测试才能跑)

## Phase 3 (依赖 Phase 2)
- Task 13 (i18n) 独立
- Task 14 (DensityMode + 主题) 依赖 Task 13 (i18n, 外观 Tab 文本)
- Task 15 (Spinner + Skeleton + errorBanner) 独立
- Task 16 (a11y + 快捷键 + 撤销) 独立
- Task 17 (fonts 目录) 独立

## Phase 4 (依赖 Phase 3)
- Task 18 (待办编辑/删除/批量) 独立
- Task 19 (会话/文件 Tab) 独立
- Task 20 (AI 助手) 独立
- Task 21 (设置分页 + 更新检查) 依赖 Task 14 (外观 Tab) + Task 13 (i18n)

## Phase 5 (依赖 Phase 2)
- Task 22 (覆盖率门禁) 依赖 Task 4-12 (测试补充完成才能开门禁)
- Task 23 (文档 + CI) 独立
- Task 24 (安装器 + 邮箱) 独立

## Phase 6 (依赖全部)
- Task 25 依赖 Task 1-24 全部完成
