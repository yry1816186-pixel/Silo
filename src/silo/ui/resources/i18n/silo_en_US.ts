<?xml version='1.0' encoding='utf-8'?>
<TS version="2.1" language="en_US">
<context>
    <name>Silo</name>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>

诊断: {diag}</source>
        <translation>

Diagnostics: {diag}</translation>
    </message>
    <message>
        <location filename="cli/init.py" />
        <source>
(GUI 向导不可用: {error})</source>
        <translation>
(GUI wizard unavailable: {error})</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>
F1 {f1} 低于门槛 {threshold}</source>
        <translation>
F1 {f1} below threshold {threshold}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>
⚠️ 发现问题:</source>
        <translation>
⚠️ Issues found:</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
✅ 微信配置成功 (耗时 {seconds}s)</source>
        <translation>
✅ WeChat configured successfully (took {seconds}s)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>
✓ 一切就绪</source>
        <translation>
✓ All good</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>
已取消</source>
        <translation>
Cancelled</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>
建议:</source>
        <translation>
Suggestions:</translation>
    </message>
    <message>
        <location filename="cli/init.py" />
        <source>
最小配置示例:</source>
        <translation>
Minimal config example:</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
现在运行 `silo` 即可启动。</source>
        <translation>
Now run `silo` to start.</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>
评测数据集为空</source>
        <translation>
Eval dataset is empty</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
💡 故障排查:</source>
        <translation>
💡 Troubleshooting:</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
💡 未检测到 LLM。推荐安装 Ollama 实现本地智能分析:</source>
        <translation>
💡 No LLM detected. Install Ollama for local intelligent analysis:</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>
🔄 检查更新...</source>
        <translation>
🔄 Checking for updates...</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>
🔍 环境诊断
</source>
        <translation>
🔍 Environment diagnostics
</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
🔐 正在首次解密微信数据库 (首次约 10-60 秒)...</source>
        <translation>
🔐 Decrypting WeChat database for the first time (takes about 10-60 seconds)...</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
🔧 微信数据源自动配置
</source>
        <translation>
🔧 WeChat data source auto-configuration
</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>
🧠 检测到本地 Ollama, 已自动配置为 LLM:</source>
        <translation>
🧠 Local Ollama detected, auto-configured as LLM:</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>              https://github.com/ycccccccy/wx_key/releases 手动下载)</source>
        <translation>              https://github.com/ycccccccy/wx_key/releases download manually)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>             (推荐: 运行 silo setup 自动下载, 或从</source>
        <translation>             (Recommended: run `silo setup` to auto-download, or from</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>             + wechat-dump-rs (可选加速): {path}</source>
        <translation>             + wechat-dump-rs (optional acceleration): {path}</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>     手动配置: silo config set datasources.0.backend "wechat"</source>
        <translation>     Manual config: silo config set datasources.0.backend "wechat"</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>   (会自动 PII 脱敏手机号/身份证等, 但聊天内容仍会上传)</source>
        <translation>   (Auto-sanitizes PII like phone/ID numbers, but chat content is still uploaded)</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   (数据全程本地, 绝不出本机)</source>
        <translation>   (All data stays local, never leaves this machine)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>   (约 {ram}GB 内存, 适合你的设备)</source>
        <translation>   (about {ram}GB RAM, suitable for your device)</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   model: {model}</source>
        <translation>   model: {model}</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   ⚠ 写入配置文件失败 ({error}), 密钥已在密钥链中</source>
        <translation>   ⚠ Failed to write config file ({error}), key is already in keychain</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   ⚠ 首次解密失败 ({error}), silo 启动时会自动重试</source>
        <translation>   ⚠ First decryption failed ({error}), silo will retry automatically on startup</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   ✓ 已写入 config.toml</source>
        <translation>   ✓ Written to config.toml</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   ✓ 现在运行 `silo` 即可看到你的聊天数据</source>
        <translation>   ✓ Now run `silo` to see your chat data</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   ✓ 解密完成: {decrypted}/{total} 个 db 成功{failed}</source>
        <translation>   ✓ Decryption complete: {decrypted}/{total} db succeeded{failed}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>   包含: 全部待办 / 反馈学习 / 会话权重 / 文件提醒</source>
        <translation>   Contains: all todos / feedback / session weights / file reminders</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>   在「隐私」标签页确认同意后生效。</source>
        <translation>   Takes effect after confirmation in the Privacy tab.</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   密钥: {key}... (已存 OS 密钥链)</source>
        <translation>   Key: {key}... (stored in OS keychain)</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>   数据库: {db}</source>
        <translation>   Database: {db}</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>   账号目录: {dir}</source>
        <translation>   Account directory: {dir}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>  (如需恢复, 使用上一步的备份文件)</source>
        <translation>  (To restore, use the backup file from the previous step)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>  - 先用 `silo add 明天10点交报告` 验证本地待办链路</source>
        <translation>  - First verify the local todo pipeline with `silo add tomorrow 10am submit report`</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>  - 用 `silo eval --fail-under 0.95` 回归待办提取准确性</source>
        <translation>  - Regression-check extraction accuracy with `silo eval --fail-under 0.95`</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>  - 用 `silo setup` 自动配置微信数据源</source>
        <translation>  - Auto-configure WeChat data source with `silo setup`</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  1. 确认微信已安装并至少登录过一次</source>
        <translation>  1. Ensure WeChat is installed and has been logged in at least once</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  2. 以管理员身份运行本命令 (DLL 注入需要 PROCESS_ALL_ACCESS)</source>
        <translation>  2. Run this command as administrator (DLL injection requires PROCESS_ALL_ACCESS)</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  3. 微信需在前台运行 (确保触发 db 读取)</source>
        <translation>  3. WeChat must be running in the foreground (to trigger db reads)</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  4. 在微信里点开任意聊天 (触发 setCipherKey, Hook 才能捕获 key)</source>
        <translation>  4. Open any chat in WeChat (triggers setCipherKey so the hook can capture the key)</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  5. 若 wx_key.dll 自动下载失败, 手动下载:</source>
        <translation>  5. If wx_key.dll auto-download fails, download manually:</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo              正常启动 (UI + 调度器)
</source>
        <translation>  silo              Normal start (UI + scheduler)
</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo --headless   仅后台, 无 UI
</source>
        <translation>  silo --headless   Background only, no UI
</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo --version    打印版本
</source>
        <translation>  silo --version    Print version
</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo add 明天10点交报告   快速新增待办
</source>
        <translation>  silo add tomorrow 10am submit report   Quick add todo
</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo init         一键初始化向导
</source>
        <translation>  silo init         One-click setup wizard
</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>  silo status       查看当前状态
</source>
        <translation>  silo status       View current status
</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>  {msg}</source>
        <translation>  {msg}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>  发布时间: {time}</source>
        <translation>  Released: {time}</translation>
    </message>
    <message>
        <location filename="cli/_common.py" />
        <source>  思路 Silo v{version}{pre}</source>
        <translation>  Silo v{version}{pre}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>  更新说明: {notes}</source>
        <translation>  Release notes: {notes}</translation>
    </message>
    <message>
        <location filename="cli/_common.py" />
        <source>  本地优先的智能事务助手</source>
        <translation>  Local-first intelligent task assistant</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source> ({n} 失败)</source>
        <translation> ({n} failed)</translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source> ({n} 待办)</source>
        <translation> ({n} todos)</translation>
    </message>
    <message>
        <location filename="cli/_common.py" />
        <source> (预发布)</source>
        <translation> (pre-release)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source> tokens/天</source>
        <translation> tokens/day</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source> · 截止: {hint}</source>
        <translation> · Due: {hint}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source> 元/天</source>
        <translation> yuan/day</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source> 分钟</source>
        <translation> minutes</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source> 微信 ↔ Silo 联动状态</source>
        <translation> WeChat ↔ Silo linkage status</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source> 思路 Silo 状态</source>
        <translation> Silo status</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source> 等 {n} 项</source>
        <translation> and {n} more</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>(从未)</source>
        <translation>(never)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>(手动)</source>
        <translation>(manual)</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>(数据库未初始化)</source>
        <translation>(database not initialized)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>(无)</source>
        <translation>(none)</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>(未发现)</source>
        <translation>(not found)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>(未命名)</source>
        <translation>(unnamed)</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>(未命名文件)</source>
        <translation>(unnamed file)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>(留空自动发现)</source>
        <translation>(empty for auto-discover)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>+ 微信</source>
        <translation>+ WeChat</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>+ 手动导入</source>
        <translation>+ Manual import</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>1 小时</source>
        <translation>1 hour</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>4 小时</source>
        <translation>4 hours</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;a href='https://github.com/yry1816186-pixel/Silo'&gt;🏠 项目主页&lt;/a&gt; · </source>
        <translation>&lt;a href='https://github.com/yry1816186-pixel/Silo'&gt;🏠 Home&lt;/a&gt; · </translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;a href='https://github.com/yry1816186-pixel/Silo/issues'&gt;🐛 反馈&lt;/a&gt;</source>
        <translation>&lt;a href='https://github.com/yry1816186-pixel/Silo/issues'&gt;🐛 Feedback&lt;/a&gt;</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;a href='https://github.com/yry1816186-pixel/Silo/releases'&gt;📦 下载&lt;/a&gt; · </source>
        <translation>&lt;a href='https://github.com/yry1816186-pixel/Silo/releases'&gt;📦 Download&lt;/a&gt; · </translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;h3&gt;思路 Silo&lt;/h3&gt;</source>
        <translation>&lt;h3&gt;Silo&lt;/h3&gt;</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;p style='color: gray;'&gt;本地 LLM 从你的聊天源增量提取待办、文件与会话摘要&lt;/p&gt;</source>
        <translation>&lt;p style='color: gray;'&gt;Local LLM incrementally extracts todos, files and session summaries from your chat sources&lt;/p&gt;</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;p&gt;本地优先的智能事务助手&lt;/p&gt;</source>
        <translation>&lt;p&gt;Local-first intelligent task assistant&lt;/p&gt;</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>&lt;p&gt;版本: &lt;b&gt;{version}&lt;/b&gt;&lt;/p&gt;</source>
        <translation>&lt;p&gt;Version: &lt;b&gt;{version}&lt;/b&gt;&lt;/p&gt;</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 分析不可用, 已使用基础规则提取待办</source>
        <translation>AI analysis unavailable, used basic rule-based extraction</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 助手</source>
        <translation>AI Assistant</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 助手不可用 — 点击诊断</source>
        <translation>AI Assistant unavailable — click to diagnose</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 助手打开失败</source>
        <translation>Failed to open AI Assistant</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 助手按钮</source>
        <translation>AI Assistant button</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>AI 助手需要先配置模型。</source>
        <translation>AI Assistant requires a configured model first.</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>AI 提取置信度较低, 可能是误判</source>
        <translation>Low AI extraction confidence, possibly a false positive</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>API Key (云端):</source>
        <translation>API Key (cloud):</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>F1 低于该门槛时返回失败 (如 0.80)</source>
        <translation>Fail when F1 below this threshold (e.g. 0.80)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>Host (本地服务):</source>
        <translation>Host (local service):</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>ID: {id}  ·  来源: {source}</source>
        <translation>ID: {id}  ·  Source: {source}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>IPC 检查失败: {error}</source>
        <translation>IPC check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>JSONL 评测集路径</source>
        <translation>JSONL eval dataset path</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>LLM 不可用, 已降级到规则层提取</source>
        <translation>LLM unavailable, degraded to rule-based extraction</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>LLM:         {provider}</source>
        <translation>LLM:         {provider}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>LiteLLM:     已安装</source>
        <translation>LiteLLM:      installed</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>Ollama (本地 LLM)</source>
        <translation>Ollama (local LLM)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>Ollama 不可达 ({host}): {error}。请确认 Ollama 已安装并运行 (https://ollama.com)</source>
        <translation>Ollama unreachable ({host}): {error}. Ensure Ollama is installed and running (https://ollama.com)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>Ollama 响应异常: HTTP {status}</source>
        <translation>Ollama response error: HTTP {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>Ollama 未运行, 可稍后安装</source>
        <translation>Ollama not running, can install later</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>Ollama 检查异常: {error}</source>
        <translation>Ollama check error: {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>Ollama 正在运行</source>
        <translation>Ollama is running</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>Ollama 运行中但无已装模型</source>
        <translation>Ollama running but no models installed</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>Ollama:      ✓ 可达 ({count} 个模型)</source>
        <translation>Ollama:       ✓ reachable ({count} models)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>PySide6 未安装</source>
        <translation>PySide6 not installed</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>PySide6:     已安装 ({version})</source>
        <translation>PySide6:      installed ({version})</translation>
    </message>
    <message>
        <location filename="app.py" />
        <source>Silo 上次运行时异常退出。你的数据是安全的。</source>
        <translation>Silo crashed last run. Your data is safe.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>Silo 从微信读取消息, 用 Ollama 提取待办。可稍后配置。</source>
        <translation>Silo reads messages from WeChat and extracts todos with Ollama. Can be configured later.</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>Silo 启动带起微信:     {status}</source>
        <translation>Silo launches WeChat:  {status}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>Silo 品牌图标</source>
        <translation>Silo brand icon</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>Silo 自启已装: {status}</source>
        <translation>Silo autostart installed: {status}</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>Silo 退出同步关微信:   {status}</source>
        <translation>Silo exit closes WeChat: {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>Token / 成本预算 (防超支)</source>
        <translation>Token / cost budget (prevent overspend)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>Token 上限:</source>
        <translation>Token limit:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>db 目录不存在或被锁定</source>
        <translation>db directory missing or locked</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>db 目录可读</source>
        <translation>db directory readable</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>litellm 未安装</source>
        <translation>litellm not installed</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>passphrase 验证通过</source>
        <translation>passphrase verified</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>wx_key.dll 检查失败: {error}</source>
        <translation>wx_key.dll check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>wx_key.dll:  {status} {path}</source>
        <translation>wx_key.dll:   {status} {path}</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>{k} = {v}</source>
        <translation>{k} = {v}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>{n} 人发言</source>
        <translation>{n} speakers</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>{n} 分钟前</source>
        <translation>{n} minutes ago</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>{n} 天前</source>
        <translation>{n} days ago</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>{n} 小时前</source>
        <translation>{n} hours ago</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>{n} 条消息</source>
        <translation>{n} messages</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>{n} 条结果</source>
        <translation>{n} results</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>ℹ️  关于</source>
        <translation>ℹ️  About</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>↑↓ 滚动查看 · 高亮的是触发该待办的消息</source>
        <translation>↑↓ Scroll · highlighted message triggered this todo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>↑↓ 选择   ↵ 执行   esc 关闭</source>
        <translation>↑↓ Select   ↵ Run   esc Close</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>− 删除选中</source>
        <translation>− Delete selected</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>⏰  推迟</source>
        <translation>⏰  Postpone</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>⏰ 推迟 1h</source>
        <translation>⏰ Postpone 1h</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⏳ 下载中...</source>
        <translation>⏳ Downloading...</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>● {n} 个待办</source>
        <translation>● {n} todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⚙️  通用</source>
        <translation>⚙️  General</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⚠ Ollama 未运行 (https://ollama.com/download)</source>
        <translation>⚠ Ollama not running (https://ollama.com/download)</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>⚠ 刷新失败</source>
        <translation>⚠ Refresh failed</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>⚠ 备份失败 ({error}), 继续删除? 输入 'FORCE' 强制: </source>
        <translation>⚠ Backup failed ({error}), continue? Type 'FORCE' to proceed: </translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>⚠ 已刷新, 但部分数据源异常</source>
        <translation>⚠ Refreshed, but some data sources are abnormal</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>⚠ 微信未运行 · 以下为历史数据 (不会更新)</source>
        <translation>⚠ WeChat not running · showing historical data (will not update)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⚠ 更新器不可用, 请手动前往 Releases 检查</source>
        <translation>⚠ Updater unavailable, please check Releases manually</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>⚠ 更新器依赖缺失, 请前往 Releases 手动下载:</source>
        <translation>⚠ Updater dependency missing, please download manually from Releases:</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>⚠️  警告: 即将删除所有数据!</source>
        <translation>⚠️  Warning: All data will be deleted!</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⚠️ 云端 provider 启用后, 消息内容将离开本机!</source>
        <translation>⚠️ After enabling a cloud provider, message content will leave this machine!</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>⚪ 未分类</source>
        <translation>⚪ Unclassified</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>✏️  编辑</source>
        <translation>✏️  Edit</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>✓  标记完成</source>
        <translation>✓  Mark done</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✓ {key} = {value}</source>
        <translation>✓ {key} = {value}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✓ {model} 下载完成</source>
        <translation>✓ {model} download complete</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✓ 发现新版本: {version}
  发布时间: {released_at}
  更新说明: {notes}</source>
        <translation>✓ New version found: {version}
  Released: {released_at}
  Release notes: {notes}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>✓ 完成</source>
        <translation>✓ Done</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 导入完成: +{todos} 待办, +{files} 文件 (重复已跳过)</source>
        <translation>✓ Import complete: +{todos} todos, +{files} files (duplicates skipped)</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>✓ 已{verb} '启动 Silo 时带起微信'</source>
        <translation>✓ {verb} 'launch WeChat when starting Silo'</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>✓ 已刷新</source>
        <translation>✓ Refreshed</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>✓ 已卸载联动</source>
        <translation>✓ Linkage uninstalled</translation>
    </message>
    <message>
        <location filename="cli/instance.py" />
        <source>✓ 已发送刷新指令到运行中的实例</source>
        <translation>✓ Refresh command sent to running instance</translation>
    </message>
    <message>
        <location filename="cli/instance.py" />
        <source>✓ 已发送退出指令</source>
        <translation>✓ Exit command sent</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>✓ 已处理</source>
        <translation>✓ Handled</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>✓ 已安装</source>
        <translation>✓ Installed</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>✓ 已安装联动</source>
        <translation>✓ Linkage installed</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 已导出到: {out} ({todos} 待办, {files} 文件)</source>
        <translation>✓ Exported to: {out} ({todos} todos, {files} files)</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source>✓ 已新增: {title} · 优先级: {priority}{due}</source>
        <translation>✓ Added: {title} · Priority: {priority}{due}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>✓ 已是最新版本</source>
        <translation>✓ Already up to date</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 已清除缓存: {cache}</source>
        <translation>✓ Cache cleared: {cache}</translation>
    </message>
    <message>
        <location filename="cli/run.py" />
        <source>✓ 已激活现有窗口</source>
        <translation>✓ Existing window activated</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 已自动备份到: {backup}</source>
        <translation>✓ Auto-backup created at: {backup}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✓ 已装模型: {models}</source>
        <translation>✓ Installed models: {models}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 已重置数据库: {db}</source>
        <translation>✓ Database reset: {db}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✓ 数据库不存在, 无需重置: {db}</source>
        <translation>✓ Database does not exist, no reset needed: {db}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>✓ 更新已下载: {path}</source>
        <translation>✓ Update downloaded: {path}</translation>
    </message>
    <message>
        <location filename="cli/run.py" />
        <source>✓ 检测到已有实例运行, 激活其窗口...</source>
        <translation>✓ Detected running instance, activating its window...</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>✓ 设置完成!</source>
        <translation>✓ Setup complete!</translation>
    </message>
    <message>
        <location filename="cli/init.py" />
        <source>✓ 配置已保存, 即将启动 Silo...</source>
        <translation>✓ Config saved, starting Silo...</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>✕  忽略此待办</source>
        <translation>✕  Dismiss this todo</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>✕ 忽略</source>
        <translation>✕ Dismiss</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ JSON 解析失败: {error}</source>
        <translation>✗ JSON parse failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>✗ {error}</source>
        <translation>✗ {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✗ 下载失败: {error}</source>
        <translation>✗ Download failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ 删除失败: {error}</source>
        <translation>✗ Deletion failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>✗ 卸载失败</source>
        <translation>✗ Uninstall failed</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>✗ 安装失败 (仅 Windows 支持)</source>
        <translation>✗ Install failed (Windows only)</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ 数据库不存在: {db}</source>
        <translation>✗ Database does not exist: {db}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ 文件不存在: {path}</source>
        <translation>✗ File does not exist: {path}</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✗ 无效路径: {key}</source>
        <translation>✗ Invalid path: {key}</translation>
    </message>
    <message>
        <location filename="cli/instance.py" />
        <source>✗ 无法停止: {error}</source>
        <translation>✗ Cannot stop: {error}</translation>
    </message>
    <message>
        <location filename="cli/instance.py" />
        <source>✗ 无法触发刷新: {error}</source>
        <translation>✗ Cannot trigger refresh: {error}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>✗ 未安装</source>
        <translation>✗ Not installed</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✗ 未找到配置项: {key}</source>
        <translation>✗ Config key not found: {key}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✗ 检查失败: {error}</source>
        <translation>✗ Check failed: {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>✗ 检查异常: {error}</source>
        <translation>✗ Check error: {error}</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>✗ 检查更新失败: {error}</source>
        <translation>✗ Update check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ 清除缓存失败 (可能有进程占用): {error}</source>
        <translation>✗ Failed to clear cache (may be in use): {error}</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✗ 用法: silo config set &lt;key&gt; &lt;value&gt;</source>
        <translation>✗ Usage: silo config set &lt;key&gt; &lt;value&gt;</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✗ 缺少 key</source>
        <translation>✗ Missing key</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>✗ 缺少导入文件路径</source>
        <translation>✗ Missing import file path</translation>
    </message>
    <message>
        <location filename="cli/setup.py" />
        <source>✗ 配置失败: {error}</source>
        <translation>✗ Configuration failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>✗ 配置校验失败: {error}</source>
        <translation>✗ Config validation failed: {error}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>✨ 新增 {n} 个待办</source>
        <translation>✨ Added {n} todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>⬇ 下载推荐模型</source>
        <translation>⬇ Download recommended model</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>一键自动配置微信数据源 (自动启动微信+提取密钥)</source>
        <translation>Auto-configure WeChat data source (auto-launches WeChat + extracts key)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>上一步</source>
        <translation>Previous</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>上一轮刷新还没结束</source>
        <translation>Previous refresh not yet finished</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>上次刷新 {time}</source>
        <translation>Last refresh {time}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>上次刷新时间或当前状态消息</source>
        <translation>Last refresh time or current status message</translation>
    </message>
    <message>
        <location filename="app.py" />
        <source>上次异常退出</source>
        <translation>Crashed last time</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>上次成功:    {time}</source>
        <translation>Last success: {time}</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>上次错误:    {msg}</source>
        <translation>Last error:   {msg}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>下一步</source>
        <translation>Next</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>下次自动刷新倒计时</source>
        <translation>Next auto-refresh countdown</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>下载中 {pct}% ({mb}/{total_mb} MB)</source>
        <translation>Downloading {pct}% ({mb}/{total_mb} MB)</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source>中</source>
        <translation>Medium</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>中 优先级</source>
        <translation>Medium Priority</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>中配</source>
        <translation>Mid-tier</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>主标签栏</source>
        <translation>Main tab bar</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>主题:</source>
        <translation>Theme:</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>主题已切换: {theme}</source>
        <translation>Theme switched: {theme}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>云端 LLM 效果更好, 但数据会发送到外部服务器。Silo 会自动脱敏手机/邮箱等 PII, 但消息主体仍会上传。</source>
        <translation>Cloud LLMs perform better but data is sent to external servers. Silo auto-sanitizes PII like phone/email, but message bodies are still uploaded.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>云端增强 (可选)</source>
        <translation>Cloud enhancement (optional)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>今天有哪些必须处理的事?</source>
        <translation>What must be handled today?</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>今天还没有会话</source>
        <translation>No sessions today</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>今天还没有可展示的会话摘要。</source>
        <translation>No session summaries to show today.</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>今日会话</source>
        <translation>Today's sessions</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>今日到期计数</source>
        <translation>Due today count</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>从 JSON 导入数据 (合并模式)</source>
        <translation>Import data from JSON (merge mode)</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>以下列表不会继续更新。</source>
        <translation>The list below will no longer update.</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>优先级 (默认自动推断)</source>
        <translation>Priority (auto-inferred by default)</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>优先级 {priority}</source>
        <translation>Priority {priority}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>优先级:</source>
        <translation>Priority:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>优先级: {priority}</source>
        <translation>Priority: {priority}</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>优先级标签</source>
        <translation>Priority label</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>优先级筛选下拉</source>
        <translation>Priority filter dropdown</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>会话</source>
        <translation>Sessions</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>会话: {title}</source>
        <translation>Session: {title}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>会话列表</source>
        <translation>Session list</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>会话名: {title}</source>
        <translation>Session name: {title}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>会话图标</source>
        <translation>Session icon</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source>低</source>
        <translation>Low</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>低 优先级</source>
        <translation>Low Priority</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>低配</source>
        <translation>Low-tier</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>使用当前配置的真实 LLM</source>
        <translation>Use the currently configured real LLM</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>保存</source>
        <translation>Save</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>倒计时标签</source>
        <translation>Countdown label</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>免打扰时段:</source>
        <translation>Do-not-disturb window:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>免打扰时段内, 紧急待办仍提醒</source>
        <translation>Urgent todos still notify during DND</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>全部</source>
        <translation>All</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>关</source>
        <translation>Off</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>关闭</source>
        <translation>Close</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>关闭'启动 Silo 时带起微信'</source>
        <translation>Disable 'launch WeChat when starting Silo'</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>其他待办</source>
        <translation>Other todos</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>写入配置项</source>
        <translation>Write config entry</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>出错了: {error}</source>
        <translation>Error: {error}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>分析中 {done}/{total}</source>
        <translation>Analyzing {done}/{total}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>切换主题</source>
        <translation>Switch Theme</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>切换主题 (Ctrl+T)</source>
        <translation>Switch theme (Ctrl+T)</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>切换主题按钮</source>
        <translation>Switch theme button</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>切换到会话标签页</source>
        <translation>Switch to Sessions tab</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>切换到待办标签页</source>
        <translation>Switch to Todo tab</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>切换到文件标签页</source>
        <translation>Switch to Files tab</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>列出所有配置项</source>
        <translation>List all config entries</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>刚刚</source>
        <translation>just now</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>刷新中 · 上一轮仍在进行</source>
        <translation>Refreshing · previous round still in progress</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>刷新中 · 正在读取与分析消息</source>
        <translation>Refreshing · reading and analyzing messages</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>刷新中…</source>
        <translation>Refreshing…</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>刷新仍在进行</source>
        <translation>Refresh still in progress</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>刷新失败 · {error}</source>
        <translation>Refresh failed · {error}</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>刷新次数:    {count}</source>
        <translation>Refresh count: {count}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>刷新间隔:</source>
        <translation>Refresh interval:</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>包含 LLM 测试 (需后端)</source>
        <translation>Include LLM tests (requires backend)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>卸载联动</source>
        <translation>Uninstall linkage</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>历史待办</source>
        <translation>Past todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>原文上下文 — {title}</source>
        <translation>Context — {title}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>发现微信安装, 首次刷新时自动配置</source>
        <translation>WeChat detected, will auto-configure on first refresh</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>发现新版本</source>
        <translation>New version found</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>发现新版本: {version}</source>
        <translation>New version found: {version}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>发送</source>
        <translation>Send</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>取消</source>
        <translation>Cancel</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>取消选择</source>
        <translation>Deselect</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>只跑一次刷新就退出</source>
        <translation>Run a single refresh then exit</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>可以直接问:</source>
        <translation>You can ask:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>可使用 DeepSeek/Qwen 等云端 LLM, 数据会出本机</source>
        <translation>Can use DeepSeek/Qwen cloud LLMs, data leaves this machine</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>可能消息已超过保留期限, 或会话 ID 不匹配。</source>
        <translation>The message may have exceeded retention, or the session ID does not match.</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>后端注册失败: {error}</source>
        <translation>Backend registration failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>向运行中的实例发送退出命令</source>
        <translation>Send exit command to running instance</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>否</source>
        <translation>No</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>启动 Silo 时自动拉起微信</source>
        <translation>Launch WeChat when starting Silo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>启动 silo setup 失败, 请手动运行</source>
        <translation>Failed to launch silo setup, please run it manually</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>启动微信</source>
        <translation>Launch WeChat</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>启动微信失败, 请手动启动</source>
        <translation>Failed to launch WeChat, please start it manually</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>启动时最小化到托盘</source>
        <translation>Minimize to tray on startup</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>启用 PII 脱敏 (手机/邮箱/身份证等, 仅云端生效)</source>
        <translation>Enable PII sanitization (phone/email/ID, cloud only)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>启用云端 LLM</source>
        <translation>Enable cloud LLM</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>启用云端 LLM 后, 你的消息内容将离开本机。确定继续吗?</source>
        <translation>After enabling cloud LLM, your message content will leave this machine. Continue?</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>在文件夹中显示: {name}</source>
        <translation>Show in folder: {name}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>在深色/浅色/午夜之间循环</source>
        <translation>Cycle between dark/light/midnight</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>增加日志详细度 (-v INFO, -vv DEBUG)</source>
        <translation>Increase log verbosity (-v INFO, -vv DEBUG)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>处理中</source>
        <translation>Processing</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>复制</source>
        <translation>Copy</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>多账号时指定微信账号 wxid (默认最近活跃)</source>
        <translation>Specify WeChat wxid for multi-account (default: most recent active)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>如 '明天下午3点' / '周五 10:00' (可选)</source>
        <translation>e.g. 'tomorrow 3pm' / 'Fri 10:00' (optional)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>如 23:00-07:00 (留空=关闭)</source>
        <translation>e.g. 23:00-07:00 (empty=off)</translation>
    </message>
    <message>
        <location filename="app.py" />
        <source>如需排查原因, 可查看日志文件。</source>
        <translation>Check the log file to investigate the cause.</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>存疑</source>
        <translation>Dubious</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>安装'微信启动→自动启动 Silo'联动</source>
        <translation>Install 'WeChat start → auto-start Silo' linkage</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>安装指南</source>
        <translation>Installation guide</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>完成</source>
        <translation>Done</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>宽松留白, 阅读舒适</source>
        <translation>Loose spacing, comfortable reading</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>密钥有效</source>
        <translation>Key valid</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>密钥缺失或失效</source>
        <translation>Key missing or invalid</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>对选中的待办执行批量操作</source>
        <translation>Batch action on selected todos</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>导出应用数据 (JSON, 脱敏)</source>
        <translation>Export app data (JSON, sanitized)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>导航</source>
        <translation>Navigation</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>尝试自动修复检测到的问题</source>
        <translation>Try to auto-fix detected issues</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>工具条</source>
        <translation>Toolbar</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>已刷新 · {error}</source>
        <translation>Refreshed · {error}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>已刷新 · {time}</source>
        <translation>Refreshed · {time}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>已发现微信安装</source>
        <translation>WeChat installation detected</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>已取消</source>
        <translation>Cancelled</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>已取消 (输入不是 'DELETE')</source>
        <translation>Cancelled (input was not 'DELETE')</translation>
    </message>
    <message>
        <location filename="cli/init.py" />
        <source>已取消初始化</source>
        <translation>Setup cancelled</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>已启动 silo setup, 请在弹出窗口中完成配置</source>
        <translation>silo setup launched, please complete configuration in the popup window</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>已安装</source>
        <translation>Installed</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>已新增: {title}</source>
        <translation>Added: {title}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>已注册后端:  {backends}</source>
        <translation>Registered backends: {backends}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>已跳过 · 数据源暂不可用</source>
        <translation>Skipped · data source unavailable</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>已跳过, 可稍后在设置中配置</source>
        <translation>Skipped, can be configured later in Settings</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>已选 {n} 项</source>
        <translation>{n} selected</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>已选计数</source>
        <translation>Selected count</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>已逾期 {n} 分钟</source>
        <translation>{n} minutes overdue</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>已逾期 {n} 天</source>
        <translation>{n} days overdue</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>已逾期 {n} 小时</source>
        <translation>{n} hours overdue</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>已配置</source>
        <translation>Configured</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>已配置数据源</source>
        <translation>Data source configured</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>帮我找保研相关消息</source>
        <translation>Find messages about grad school recommendation</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>平台:        {platform}</source>
        <translation>Platform:     {platform}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>应用标题</source>
        <translation>App title</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>开</source>
        <translation>On</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>开启</source>
        <translation>Enable</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>开启'启动 Silo 时带起微信'</source>
        <translation>Enable 'launch WeChat when starting Silo'</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>开始</source>
        <translation>Start</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>开始使用</source>
        <translation>Get started</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>当前没有待处理文件。</source>
        <translation>No pending files.</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>当前没有需要处理的事项。</source>
        <translation>No items to handle.</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>当前筛选下没有结果。</source>
        <translation>No results under current filter.</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待刷新</source>
        <translation>Pending refresh</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待刷新 · 点击右上角刷新</source>
        <translation>Pending refresh · click refresh in the top right</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办</source>
        <translation>Todo</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>待办:        {count} open</source>
        <translation>Todos:        {count} open</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办、文件、会话三个主标签</source>
        <translation>Todo, Files, Sessions main tabs</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办、逾期、今日、文件计数与数据源健康状态</source>
        <translation>Todo, overdue, today, file counts and data source health</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>待办任务</source>
        <translation>Todo task</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>待办内容, 如: 明天10点交报告</source>
        <translation>Todo content, e.g. tomorrow 10am submit report</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办内容不能为空</source>
        <translation>Todo content cannot be empty</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办列表</source>
        <translation>Todo list</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>待办卡片: {title}</source>
        <translation>Todo card: {title}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办已存在</source>
        <translation>Todo already exists</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>待办标题 (必填)</source>
        <translation>Todo title (required)</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>待办标题: {title}</source>
        <translation>Todo title: {title}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办计数</source>
        <translation>Todo count</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办计数、上次刷新时间与下次刷新倒计时</source>
        <translation>Todo count, last refresh time and next refresh countdown</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待办计数标签</source>
        <translation>Todo count label</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>待办详情</source>
        <translation>Todo details</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>待处理文件</source>
        <translation>Pending files</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>待处理文件:  {count}</source>
        <translation>Pending files: {count}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>待处理文件计数</source>
        <translation>Pending file count</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>微信</source>
        <translation>WeChat</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>微信启动失败</source>
        <translation>WeChat failed to start</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>微信启动带起 Silo:     {status}</source>
        <translation>WeChat launches Silo:  {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>微信启动时自动拉起 Silo (需开机自启)</source>
        <translation>Launch Silo when WeChat starts (requires autostart)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>微信客户端正在运行</source>
        <translation>WeChat client is running</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>微信已启动</source>
        <translation>WeChat started</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>微信未运行</source>
        <translation>WeChat not running</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>微信未运行 · 当前展示历史数据</source>
        <translation>WeChat not running · showing historical data</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>微信未运行, 当前展示历史数据</source>
        <translation>WeChat not running, showing historical data</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>微信联动检查失败: {error}</source>
        <translation>WeChat linkage check failed: {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>微信路径:</source>
        <translation>WeChat path:</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>微信路径:      {path}</source>
        <translation>WeChat path:   {path}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>微信运行</source>
        <translation>WeChat running</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>微信运行:    {status} ({exe})</source>
        <translation>WeChat running: {status} ({exe})</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>微信运行中:    {status}</source>
        <translation>WeChat running: {status}</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>微信退出同步退出 Silo: {status}</source>
        <translation>WeChat exit closes Silo: {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>微信退出时同步退出 Silo</source>
        <translation>Quit Silo when WeChat exits</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>快速新增待办 (不依赖微信/LLM)</source>
        <translation>Quick add todo (no WeChat/LLM required)</translation>
    </message>
    <message>
        <location filename="app.py" />
        <source>忽略</source>
        <translation>Dismiss</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>忽略文件提醒: {name}</source>
        <translation>Dismiss file reminder: {name}</translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source>思路 Silo</source>
        <translation>Silo</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>思路 Silo {version} (AGPL-3.0-or-later)</source>
        <translation>Silo {version} (AGPL-3.0-or-later)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>思路 Silo — 本地优先的智能事务助手</source>
        <translation>Silo — local-first intelligent task assistant</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>思路 Silo 主窗口标题</source>
        <translation>Silo main window title</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>思路 Silo 初始化向导</source>
        <translation>Silo setup wizard</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>思路 Silo 应用品牌标识</source>
        <translation>Silo app brand identity</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>总览指标区</source>
        <translation>Overview metrics area</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>成本上限:</source>
        <translation>Cost cap:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>我已了解云端 LLM 会发送消息到外部服务器</source>
        <translation>I understand cloud LLM sends messages to external servers</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>截止 {due}</source>
        <translation>Due {due}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>截止时间:</source>
        <translation>Due time:</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>截止时间标签</source>
        <translation>Due time label</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>手动导入</source>
        <translation>Manual import</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>手动导入支持 .json/.csv/.txt (GBK/UTF-8 自动识别)。</source>
        <translation>Manual import supports .json/.csv/.txt (GBK/UTF-8 auto-detected).</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>手动添加的待办</source>
        <translation>Manually added todo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>手动记录一条事项</source>
        <translation>Manually record a task</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>打印配置文件路径</source>
        <translation>Print config file path</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>打开 AI 助手</source>
        <translation>Open AI Assistant</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>打开 AI 助手对话框</source>
        <translation>Open AI Assistant dialog</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>打开快速新增待办对话框</source>
        <translation>Open quick add todo dialog</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>打开文件: {name}</source>
        <translation>Open file: {name}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>打开设置</source>
        <translation>Open Settings</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>打开设置对话框</source>
        <translation>Open Settings dialog</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>批量导出</source>
        <translation>Batch export</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>批量忽略</source>
        <translation>Batch dismiss</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>批量推迟 1 小时</source>
        <translation>Batch postpone 1 hour</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>批量操作工具栏</source>
        <translation>Batch action toolbar</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>批量标记完成</source>
        <translation>Batch mark done</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>指定 db_storage 目录 (默认自动发现)</source>
        <translation>Specify db_storage directory (auto-discovered by default)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>指定配置文件路径 (默认: %%APPDATA%%/silo/config.toml)</source>
        <translation>Specify config file path (default: %%APPDATA%%/silo/config.toml)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>按 Ctrl+K 打开命令面板</source>
        <translation>Press Ctrl+K to open command palette</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>按 Ctrl+R 刷新数据</source>
        <translation>Press Ctrl+R to refresh data</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>按优先级</source>
        <translation>By Priority</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>按优先级筛选</source>
        <translation>Filter by priority</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>按优先级筛选待办: 全部/高/中/低</source>
        <translation>Filter todos by priority: All/High/Medium/Low</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>按截止</source>
        <translation>By Due Date</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>按时间</source>
        <translation>By Time</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>排序方式</source>
        <translation>Sort order</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>排序方式: 按优先级/时间/截止</source>
        <translation>Sort order: by priority/time/due date</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>排序方式下拉</source>
        <translation>Sort order dropdown</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>提示: `silo add 明天10点交报告` 可在无微信/无模型时直接记录待办。</source>
        <translation>Tip: `silo add tomorrow 10am submit report` records a todo without WeChat or a model.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>搜索待办</source>
        <translation>Search todos</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>搜索待办标题、内容、来源</source>
        <translation>Search todo title, content, source</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>搜索框</source>
        <translation>Search box</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>搜索框、优先级筛选与排序方式</source>
        <translation>Search box, priority filter and sort order</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>撤销</source>
        <translation>Undo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>操作</source>
        <translation>Action</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>数据全程本机, 绝不出本机</source>
        <translation>All data stays on this machine, never leaves</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>数据库:      (尚未创建, 首次运行后生成)</source>
        <translation>Database:     (not yet created, generated on first run)</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>数据库:      {path}</source>
        <translation>Database:     {path}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>数据库:      ✓ 完整 ({db})</source>
        <translation>Database:     ✓ intact ({db})</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>数据库可访问</source>
        <translation>Database accessible</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>数据库完整性检查失败: {error}</source>
        <translation>Database integrity check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>数据库检查失败: {error}</source>
        <translation>Database check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>数据源:      {count} 个</source>
        <translation>Data sources: {count}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>数据源健康状态</source>
        <translation>Data source health</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>数据源提示:  {msg}</source>
        <translation>Data source:  {msg}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>数据源重连</source>
        <translation>Reconnect data source</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>数据源重连 — 思路 Silo</source>
        <translation>Reconnect data source — Silo</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>数据目录:    {path}</source>
        <translation>Data dir:     {path}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>数据管理</source>
        <translation>Data management</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>数据集:   {dataset}</source>
        <translation>Dataset:    {dataset}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件</source>
        <translation>Files</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>文件列表</source>
        <translation>File list</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件卡片: {name}</source>
        <translation>File card: {name}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件名: {name}</source>
        <translation>File name: {name}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件图标</source>
        <translation>File icon</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件已标记处理</source>
        <translation>File marked as handled</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>文件提醒已忽略</source>
        <translation>File reminder dismissed</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>新值 (自动按类型转换)</source>
        <translation>New value (auto-converted by type)</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>新增 {n} 个待办</source>
        <translation>Added {n} todos</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>新增待办</source>
        <translation>Add Todo</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>新增待办失败</source>
        <translation>Failed to add todo</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>新增待办按钮</source>
        <translation>Add Todo button</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>新版本 {version} 已发布。
是否前往下载页?</source>
        <translation>New version {version} is available.
Go to download page?</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>无关联消息</source>
        <translation>No associated message</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>无推荐</source>
        <translation>No recommendation</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>无法确定推荐模型。</source>
        <translation>Cannot determine a recommended model.</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>无界面模式 (仅调度器)</source>
        <translation>Headless mode (scheduler only)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>日志文件路径 (默认: %%APPDATA%%/silo/logs/silo.log)</source>
        <translation>Log file path (default: %%APPDATA%%/silo/logs/silo.log)</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>明天</source>
        <translation>Tomorrow</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>昨天 {time}</source>
        <translation>Yesterday {time}</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>是</source>
        <translation>Yes</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>是 (IPC 正常)</source>
        <translation>Yes (IPC OK)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>显式截止时间, 如: 周五 18:00</source>
        <translation>Explicit due time, e.g. Fri 18:00</translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source>显示主窗口</source>
        <translation>Show main window</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>暂无待办</source>
        <translation>No todos yet</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>暂无待处理文件</source>
        <translation>No pending files</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>更多操作 (复制 / 推迟 / 忽略)</source>
        <translation>More actions (copy / postpone / dismiss)</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>更多操作: {title}</source>
        <translation>More actions: {title}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>最近谁发了文件?</source>
        <translation>Who sent files recently?</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>未发现</source>
        <translation>Not found</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>未发现微信, 可稍后配置</source>
        <translation>WeChat not found, can be configured later</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>未发现微信, 请确认已安装并登录</source>
        <translation>WeChat not found, please ensure it is installed and logged in</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>未命名文件</source>
        <translation>Unnamed file</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>未安装</source>
        <translation>Not installed</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>未找到原文</source>
        <translation>Context not found</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>未找到微信, 请手动启动</source>
        <translation>WeChat not found, please start it manually</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>未知</source>
        <translation>Unknown</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>未知子命令: {sub}</source>
        <translation>Unknown subcommand: {sub}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>未知错误</source>
        <translation>Unknown error</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>未能自动修复, 请手动处理</source>
        <translation>Auto-fix failed, please handle manually</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>未配置</source>
        <translation>Not configured</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>未配置数据源</source>
        <translation>No data source configured</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>本周有哪些截止事项?</source>
        <translation>What's due this week?</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>本地优先 (推荐)</source>
        <translation>Local-first (recommended)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>本地优先的智能事务助手</source>
        <translation>Local-first intelligent task assistant</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>来源</source>
        <translation>Source</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>来源 {idx}</source>
        <translation>Source {idx}</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>来源 {source}</source>
        <translation>Source {source}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>来源:</source>
        <translation>Source:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>来源: {source}</source>
        <translation>Source: {source}</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>来源元信息</source>
        <translation>Source metadata</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>查看原文上下文: {title}</source>
        <translation>View context: {title}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>查看当前数据源、LLM、调度器状态</source>
        <translation>View current data source, LLM, scheduler status</translation>
    </message>
    <message>
        <location filename="app.py" />
        <source>查看日志</source>
        <translation>View log</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>查看日志, 错误: {err}</source>
        <translation>View log, error: {err}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>查看联动状态</source>
        <translation>View linkage status</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>标签栏容器</source>
        <translation>Tab bar container</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>标记完成: {title}</source>
        <translation>Mark done: {title}</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>标记已处理: {name}</source>
        <translation>Mark handled: {name}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>标题:</source>
        <translation>Title:</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>检查并应用应用更新</source>
        <translation>Check and apply application updates</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>检测中…</source>
        <translation>Detecting…</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>检测失败: {error}</source>
        <translation>Detection failed: {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>检测数据源健康状态, 提供一键修复</source>
        <translation>Detect data source health, provide one-click fix</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>模型来源</source>
        <translation>Model source</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>模型选择</source>
        <translation>Model selection</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>正在下载 {name} ({params})...</source>
        <translation>Downloading {name} ({params})...</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>正在启动微信…</source>
        <translation>Starting WeChat…</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>正在扫描…</source>
        <translation>Scanning…</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>正在查找相关信息</source>
        <translation>Searching for relevant info</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>正在检查更新...</source>
        <translation>Checking for updates...</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>没有匹配的待办</source>
        <translation>No matching todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>没有可用的数据源。请在设置里配置微信或手动导入后刷新。</source>
        <translation>No data source available. Configure WeChat in Settings or import manually, then refresh.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>消息</source>
        <translation>Message</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>消息 · 文件 · 待办</source>
        <translation>Messages · Files · Todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>清空</source>
        <translation>Clear</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>清空当前对话</source>
        <translation>Clear current conversation</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>清除筛选</source>
        <translation>Clear filter</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>清除解密缓存</source>
        <translation>Clear decryption cache</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>点击 ⚙️ 调整更多设置</source>
        <translation>Click ⚙️ to adjust more settings</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>点分隔路径</source>
        <translation>Dot-separated path</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>点分隔路径 (如 llm.provider)</source>
        <translation>Dot-separated path (e.g. llm.provider)</translation>
    </message>
    <message>
        <location filename="cli/status.py" />
        <source>版本:        {version}</source>
        <translation>Version:      {version}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>状态栏</source>
        <translation>Status bar</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>状态消息标签</source>
        <translation>Status message label</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source>用法: silo add 明天10点交报告</source>
        <translation>Usage: silo add tomorrow 10am submit report</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>用法: silo companion {status|install|uninstall|on|off}</source>
        <translation>Usage: silo companion {status|install|uninstall|on|off}</translation>
    </message>
    <message>
        <location filename="cli/config_cmd.py" />
        <source>用法: silo config {get|set|list|path}</source>
        <translation>Usage: silo config {get|set|list|path}</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>用法: silo data {clear-cache|export|import|reset}</source>
        <translation>Usage: silo data {clear-cache|export|import|reset}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>界面密度:</source>
        <translation>UI density:</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>真实 LLM</source>
        <translation>Real LLM</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>磁盘可用:    {gb:.1f} GB</source>
        <translation>Disk free:    {gb:.1f} GB</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>磁盘可用空间不足 ({gb:.1f} GB &lt; 1 GB)</source>
        <translation>Insufficient disk space ({gb:.1f} GB &lt; 1 GB)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>磁盘检查失败: {error}</source>
        <translation>Disk check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>示例:
</source>
        <translation>Examples:
</translation>
    </message>
    <message>
        <location filename="cli/upgrade.py" />
        <source>立即下载并安装? [y/N] </source>
        <translation>Download and install now? [y/N] </translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source>立即刷新</source>
        <translation>Refresh Now</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>立即刷新 (Ctrl+R)</source>
        <translation>Refresh Now (Ctrl+R)</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>立即刷新按钮</source>
        <translation>Refresh Now button</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>立即刷新数据 (Ctrl+R)</source>
        <translation>Refresh data now (Ctrl+R)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>管理微信 ↔ Silo 联动启动</source>
        <translation>Manage WeChat ↔ Silo linkage</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>紧凑间距, 信息密集 (适合小屏)</source>
        <translation>Tight spacing, dense info (for small screens)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>编辑待办</source>
        <translation>Edit todo</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>置信度标签</source>
        <translation>Confidence label</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>联动自启:    {status}</source>
        <translation>Linkage autostart: {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>聚焦搜索框</source>
        <translation>Focus search box</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>自动配置</source>
        <translation>Auto-configure</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>补充说明</source>
        <translation>Additional notes</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>要导入的 JSON 文件路径</source>
        <translation>JSON file path to import</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>规则兜底基线</source>
        <translation>Rule-based baseline</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>解密后端:    ✓ 纯 Python (内置, v3.0.1 算法)</source>
        <translation>Decryptor:    ✓ pure Python (built-in, v3.0.1 algorithm)</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>解密后端检查失败: {error}</source>
        <translation>Decryptor check failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>触发运行中的 Silo 实例立即刷新</source>
        <translation>Trigger running Silo instance to refresh immediately</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>设置</source>
        <translation>Settings</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>设置 — 思路 Silo</source>
        <translation>Settings — Silo</translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source>设置...</source>
        <translation>Settings...</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>设置完成</source>
        <translation>Setup complete</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>设置对话框打开失败</source>
        <translation>Failed to open Settings dialog</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>设置已保存并即时生效</source>
        <translation>Settings saved and applied immediately</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>设置按钮</source>
        <translation>Settings button</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>评测数据集不存在: {dataset}</source>
        <translation>Eval dataset does not exist: {dataset}</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>评测模式: {mode}</source>
        <translation>Eval mode: {mode}</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>诊断对话框打开失败</source>
        <translation>Failed to open diagnostics dialog</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>诊断环境与依赖是否满足运行条件</source>
        <translation>Diagnose whether environment and dependencies meet runtime requirements</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>询问消息、文件或待办</source>
        <translation>Ask about messages, files or todos</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>该待办没有关联原始消息, 无法查看上下文。</source>
        <translation>This todo has no associated original message; context cannot be viewed.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>详情 (可选)</source>
        <translation>Details (optional)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/todo_edit.py" />
        <source>详情:</source>
        <translation>Details:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>语言:</source>
        <translation>Language:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>请关闭其他占用 db 的进程 (如另一个 Silo 实例)</source>
        <translation>Please close other processes holding the db (e.g. another Silo instance)</translation>
    </message>
    <message>
        <location filename="cli/init.py" />
        <source>请在桌面环境运行 `silo` 启动向导, 或手动编辑配置:</source>
        <translation>Run `silo` in a desktop environment to start the wizard, or edit the config manually:</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>读取配置项</source>
        <translation>Read config entry</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>跳过</source>
        <translation>Skip</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>跳过交互式确认 (用于脚本)</source>
        <translation>Skip interactive confirmation (for scripts)</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>跳过慢测试</source>
        <translation>Skip slow tests</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>跳过自动备份 (默认会备份)</source>
        <translation>Skip auto-backup (backup is default)</translation>
    </message>
    <message>
        <location filename="cli/data.py" />
        <source>输入 'DELETE' 确认彻底删除: </source>
        <translation>Type 'DELETE' to confirm permanent deletion: </translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>输入命令或搜索…</source>
        <translation>Type a command or search…</translation>
    </message>
    <message>
        <location filename="cli/dev.py" />
        <source>运行: {cmd}</source>
        <translation>Running: {cmd}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>运行实例:    {status}</source>
        <translation>Running instance: {status}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>运行待办提取 golden set 评测</source>
        <translation>Run todo extraction golden set eval</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>运行测试套件</source>
        <translation>Run test suite</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>还剩 {n} 分钟</source>
        <translation>{n} minutes left</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>还剩 {n} 天</source>
        <translation>{n} days left</translation>
    </message>
    <message>
        <location filename="ui/widgets/fmt.py" />
        <source>还剩 {n} 小时</source>
        <translation>{n} hours left</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>这条待办是你手动添加的, 没有关联的聊天原文。</source>
        <translation>This todo was added manually and has no associated chat context.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>连接参数</source>
        <translation>Connection parameters</translation>
    </message>
    <message>
        <location filename="platform/tray.py" />
        <source>退出 Silo</source>
        <translation>Quit Silo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>退出 Silo 时同步关闭微信</source>
        <translation>Close WeChat when quitting Silo</translation>
    </message>
    <message>
        <location filename="cli/companion.py" />
        <source>退出监控运行:  {status}</source>
        <translation>Watcher running: {status}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>选择导入文件所在目录</source>
        <translation>Select import file directory</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>选择或输入模型:</source>
        <translation>Select or type model:</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>选择数据如何被处理。本地优先是推荐选项。</source>
        <translation>Choose how data is processed. Local-first is recommended.</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>逾期 / 紧急</source>
        <translation>Overdue / Urgent</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>逾期计数</source>
        <translation>Overdue count</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>配置加载失败: {error}</source>
        <translation>Config load failed: {error}</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>配置数据源</source>
        <translation>Configure data source</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>配置文件:    已加载</source>
        <translation>Config file:  loaded</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>配置校验失败: {error}</source>
        <translation>Config validation failed: {error}</translation>
    </message>
    <message>
        <location filename="cli/doctor.py" />
        <source>配置的模型 '{model}' 未在 Ollama 中找到, 可用: {available}</source>
        <translation>Configured model '{model}' not found in Ollama, available: {available}</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>配置管理</source>
        <translation>Configuration management</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>配置错误</source>
        <translation>Configuration error</translation>
    </message>
    <message>
        <location filename="ui/dialogs/command_palette.py" />
        <source>重新拉取消息并分析</source>
        <translation>Re-fetch messages and analyze</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>重新运行 silo setup</source>
        <translation>Re-run silo setup</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>重置应用数据 (危险! 自动备份后删除)</source>
        <translation>Reset app data (dangerous! backs up then deletes)</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>重连</source>
        <translation>Reconnect</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>重连向导打开失败</source>
        <translation>Failed to open reconnect wizard</translation>
    </message>
    <message>
        <location filename="ui/dialogs/wizard.py" />
        <source>隐私偏好</source>
        <translation>Privacy preferences</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>首次回看时长:</source>
        <translation>First look-back duration:</translation>
    </message>
    <message>
        <location filename="cli/parser.py" />
        <source>首次运行: 启动初始化向导</source>
        <translation>First run: start setup wizard</translation>
    </message>
    <message>
        <location filename="cli/todo.py" />
        <source>高</source>
        <translation>High</translation>
    </message>
    <message>
        <location filename="ui/main_window.py" />
        <source>高 优先级</source>
        <translation>High Priority</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>高配</source>
        <translation>High-tier</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>默认关闭, 避免误关正在使用的微信。</source>
        <translation>Off by default to avoid closing WeChat in use.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>💡 拉取推荐模型 (终端运行):</source>
        <translation>💡 Pull recommended model (run in terminal):</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>💡 添加微信后建议运行 `silo setup` 自动提取密钥; </source>
        <translation>💡 After adding WeChat, run `silo setup` to auto-extract the key; </translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>💡 联动让你的微信和 Silo 总是一起出现: 点开任意一个, 另一个自动跟上。</source>
        <translation>💡 Linkage keeps WeChat and Silo together: open either and the other follows.</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>💬  微信联动</source>
        <translation>💬  WeChat linkage</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>💬  查看原文</source>
        <translation>💬  View context</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>💬 原文</source>
        <translation>💬 Context</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>💬 获取上下文</source>
        <translation>💬 Get context</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>💻 设备: {ram}GB 内存 ({tier})</source>
        <translation>💻 Device: {ram}GB RAM ({tier})</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>📁 文件夹</source>
        <translation>📁 Folder</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>📂 打开</source>
        <translation>📂 Open</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>📋  复制标题</source>
        <translation>📋  Copy title</translation>
    </message>
    <message>
        <location filename="ui/dialogs/context_viewer.py" />
        <source>📋 复制全部</source>
        <translation>📋 Copy all</translation>
    </message>
    <message>
        <location filename="ui/list_renderer.py" />
        <source>📋 导出</source>
        <translation>📋 Export</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>📋 查看待办</source>
        <translation>📋 View todo</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>📎 查找文件</source>
        <translation>📎 Find files</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>📦 {model} (已安装)</source>
        <translation>📦 {model} (installed)</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>🔄 检查更新</source>
        <translation>🔄 Check for updates</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>🔄 重新检测</source>
        <translation>🔄 Re-detect</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>🔌  数据源</source>
        <translation>🔌  Data source</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>🔍 搜索消息</source>
        <translation>🔍 Search messages</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>🔒  隐私</source>
        <translation>🔒  Privacy</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>🔒 本地推理, 数据全程不出本机</source>
        <translation>🔒 Local inference, data never leaves this machine</translation>
    </message>
    <message>
        <location filename="ui/dialogs/reconnect_wizard.py" />
        <source>🔧 一键修复</source>
        <translation>🔧 One-click fix</translation>
    </message>
    <message>
        <location filename="ui/dialogs/ai_assistant.py" />
        <source>🔧 调用 {name}</source>
        <translation>🔧 Call {name}</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>🔴 高</source>
        <translation>🔴 High</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>🗑  删除</source>
        <translation>🗑  Delete</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>🟡 中</source>
        <translation>🟡 Medium</translation>
    </message>
    <message>
        <location filename="ui/widgets/todo_card.py" />
        <source>🟢 低</source>
        <translation>🟢 Low</translation>
    </message>
    <message>
        <location filename="ui/dialogs/settings.py" />
        <source>🧠  LLM</source>
        <translation>🧠  LLM</translation>
    </message>
</context>
</TS>