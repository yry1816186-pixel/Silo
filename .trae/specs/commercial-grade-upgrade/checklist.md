# Checklist — 顶级商业化全方位升级验证

## Phase 1: 零失误修复

- [ ] `pyproject.toml` 的 `dependencies` 包含 `tzdata; sys_platform == "win32"` (平台条件依赖)
- [ ] `ZoneInfo("Asia/Shanghai")` 在 Windows Python 3.14 上正常返回, 不抛 `ZoneInfoNotFoundError`
- [ ] `tests/unit/core/test_due_date.py` 14 个测试全过 (原 14 errors → 0)
- [ ] `tests/unit/core/test_quick_add.py` 全过 (原 2 failures → 0)
- [ ] `tests/unit/agent/test_tools.py::test_get_message_context_parses_month_day` 通过 (原 1 failure → 0)
- [ ] `src/silo/llm/ollama_pull.py` 的 `except urllib.error.HTTPError` 分支调用 `e.close()` (try/finally 保护)
- [ ] `tests/unit/llm/test_ollama_pull.py::test_pull_model_returns_false_on_http_error` 通过, 无 `ResourceWarning` / `PytestUnraisableExceptionWarning`
- [ ] `tests/unit/datasources/wechat/test_wxkey_backend.py::test_extract_key_timeout_returns_none_and_cleans` mock `time.time`, 与墙钟解耦
- [ ] 该测试在满负载 (`pytest -q` 全量) 下连续 3 次运行均稳定通过

## Phase 2: 测试覆盖率跃升

- [ ] `tests/unit/core/test_mappers.py` 存在, 覆盖 `core/_mappers.py` 全部 7 个 `row_to_*` 函数, 覆盖率 ≥ 90%
- [ ] `tests/unit/datasources/wechat/test_rust_bridge.py` 存在, 覆盖 `rust_bridge.py` ≥ 80%
- [ ] `tests/unit/datasources/wechat/test_binary_manager.py` 存在, 覆盖 `binary_manager.py` ≥ 80%
- [ ] `tests/unit/datasources/wechat/test_wdr_backend.py` 存在, 覆盖 `wdr_backend.py` ≥ 80%
- [ ] `tests/unit/datasources/wechat/test_auto_setup.py` 存在, 覆盖 `auto_setup.py` ≥ 70%
- [ ] `tests/unit/llm/test_models.py` 存在, 覆盖 `llm/models.py` ≥ 80%
- [ ] `tests/unit/cli/test_cli_handlers.py` 扩充, 覆盖 `cli/` 包 ≥ 70%
- [ ] `tests/unit/datasources/wechat/test_key_extractor.py` 存在, 覆盖 `key_extractor.py` ≥ 60%
- [ ] `tests/unit/test_app_run.py` 存在, 覆盖 `app.py` ≥ 60%
- [ ] 非 UI 模块整体覆盖率 ≥ 80%

## Phase 3: UI/UX 现象级提升

- [ ] `src/silo/ui/resources/i18n/` 目录存在, 含 `zh-CN.ts` / `en-US.ts` / `.qm` 编译文件
- [ ] `app.py:create_app()` 调用 `install_translator(app, settings.language)`
- [ ] 设置保存后调用 `reload_translator`, 语言切换无需重启即时生效
- [ ] `main_window.py` / `list_renderer.py` / `dialogs/*.py` / `widgets/*.py` 中用户可见文本用 `tr()` 包裹
- [ ] 设置"外观"Tab 有密度切换 (comfortable/compact), `generate_qss` 接受 `tokens_for_density(mode)` 参数
- [ ] `MainWindow.__init__` 连接 `QGuiApplication.styleHints().colorSchemeChanged`, 系统主题实时跟随
- [ ] 刷新时显示 `Spinner` 替代文本"刷新中…"
- [ ] AI 助手"正在查找相关信息"时显示 `Spinner`
- [ ] `render_todos` / `render_files` / `render_sessions` 在 `_is_refreshing` 时先渲染 3 个骨架屏
- [ ] 刷新失败时列表顶部置顶 `errorBanner`, 持续可见直至下次成功
- [ ] 所有 QLineEdit/QComboBox/QTabBar 有 `setAccessibleName`
- [ ] 对话框有 `setAccessibleDescription`
- [ ] 关键操作按钮有 `whatsThis`
- [ ] 主窗口 `setTabOrder` 统一
- [ ] F1 打开快捷键列表对话框
- [ ] 命令面板有"显示快捷键"动作
- [ ] `record_todo_done_by_id` / `record_todo_dismiss_by_id` 后 Toast 显示"撤销"按钮, 5 秒内点击恢复
- [ ] `src/silo/ui/resources/fonts/` 目录存在, 含 Inter + HarmonyOS Sans SC 字体

## Phase 4: 功能完整性

- [ ] `TodoEditDialog` 存在, 支持修改标题/详情/优先级/截止时间
- [ ] `TodoCard` 菜单有"编辑"项, `todo_action` 信号支持 `edit` 动作
- [ ] `todo_action` 信号支持 `delete` 动作, `trash-2.svg` 图标接线
- [ ] `Repository` 有软删除方法 (`status = DELETED`)
- [ ] 卡片支持 Ctrl+点击多选, 顶部出现批量操作栏 (完成/忽略/推迟/导出)
- [ ] 会话行点击打开会话详情对话框, 显示完整摘要 + 消息列表
- [ ] 文件行有"打开"按钮 (`os.startfile`) 和"在文件夹中显示" (`subprocess` explorer /select)
- [ ] 文件 Tab 和会话 Tab 的搜索框 `setEnabled(True)`, 支持关键词搜索
- [ ] AI 助手回答区域实时追加文本 (流式), `QTextDocument` 渲染 Markdown
- [ ] `agent.engine.AgentEngine.run` 支持 `on_chunk` 回调
- [ ] AI 助手显示工具调用步骤卡片 (工具名 + 参数 + 结果, 可展开)
- [ ] AI 助手来源以可点击 Chip 列表显示, 点击跳转到对应待办/文件/消息上下文
- [ ] 设置对话框有"通知"Tab (quiet_hours + 系统通知开关 + 声音)
- [ ] 设置对话框有"外观"Tab (主题 + 密度 + 字体大小)
- [ ] 设置对话框有"快捷键"Tab (只读列表 + 重置默认)
- [ ] 设置对话框有"关于/更新"Tab (版本 + 检查更新按钮)
- [ ] "检查更新"按钮调用 `check_for_updates`, 有更新时弹对话框提示下载安装

## Phase 5: 工程化顶级

- [ ] `pyproject.toml` 的 `addopts` 包含 `--cov-fail-under=80`
- [ ] ci.yml 的 `fail_ci_if_error` 为 `true`
- [ ] `.github/dependabot.yml` 存在, 监控 pip + github-actions 依赖
- [ ] `requirements.lock` 使用 hash pinning (`pip-compile --generate-hashes` 或 `uv lock`), 陈旧 "v2.0.0" 注释已修复
- [ ] mkdocs.yml 启用 mkdocstrings-python, `silo.core` / `silo.llm` 公开 API 有自动生成参考文档
- [ ] mkdocs.yml `search.lang` 为 `zh` + `en`
- [ ] ci.yml 有 job 跑 `update_translations.py --compile`, 校验 .qm 与源码同步
- [ ] release.yml 构建前编译翻译
- [ ] CHANGELOG.md 有 `[Unreleased]` 段
- [ ] `installer/silo.iss` 的 `InitializeSetup` 有已安装版本比较, 避免降级安装
- [ ] `CODE_OF_CONDUCT.md` / `SECURITY.md` 中的占位邮箱替换为真实邮箱

## Phase 6: 全验证 (三重质量门 + 覆盖率门禁)

- [ ] `pytest -q` 全量: `0 failed / 0 errors`, skipped ≤ 4, 覆盖率 ≥ 80%
- [ ] `pytest -q` 连续 2 次运行均 `0 failed / 0 errors`, 无 flaky
- [ ] `ruff check src tests`: 0 警告
- [ ] `ruff format --check src tests`: 0 差异
- [ ] `mypy src/silo`: 0 错误 (78+ 文件 strict)
- [ ] `python -m silo eval` (规则基线): golden set F1=100% / P=100% / R=100%
- [ ] `CHANGELOG.md` 记录本次全方位升级 (零失误修复 + 覆盖率跃升 + UI 现象级 + 功能完整 + 工程顶级)
