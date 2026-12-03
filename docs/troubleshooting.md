# 故障排查

## 安装与启动

### `silo` 命令找不到

如果用 `pip install -e .` 安装后 `silo` 命令不可用:

```powershell
# 确认虚拟环境已激活
.\.venv\Scripts\Activate.ps1

# 或直接用 python -m
python -m silo
```

### PySide6 导入失败

```powershell
pip install PySide6 --force-reinstall
```

如仍失败, 可能是系统缺少 Visual C++ 运行时:
```powershell
winget install Microsoft.VCRedist.2015+.x64
```

### `silo doctor` 报问题

运行环境诊断:
```powershell
silo doctor
```

它会检查 Python / 配置 / 数据源后端 / Rust 后端 / LiteLLM / PySide6。

## 数据源

### 聊天客户端数据源: 解密失败

1. **Rust 后端未安装**: 运行 `python scripts/download_rust_backend.py`
2. **密钥不正确**: 用 `wx_key` 或类似工具重新提取密钥
3. **数据库被占用**: 关闭目标客户端后重试

### 增量抓取无新消息

- 检查刷新间隔(默认 60 分钟, 可能还没到下次刷新)
- 手动触发: 右键窗口 → 立即刷新, 或 `silo refresh`
- 检查 `silo status` 的 `上次成功` 时间

## LLM

### Ollama 不可达

```powershell
# 确认服务运行
ollama serve

# 确认模型已拉取
ollama list
```

Silo 会自动降级为纯规则模式(LLM 不可用时仍能工作, 只是待办识别准度降低)。

### LLM 响应慢

- 降低 `max_messages_per_call`(默认 80)
- 用更小的模型(如 `qwen2.5:3b` 替代 `7b`)
- 增大 `timeout_seconds`(默认 120)
- 考虑切换到云端 provider(延迟更低)

### 云端 provider 报 401

- 检查 API key 是否正确
- 检查账户余额
- 检查模型名是否在该 provider 支持的列表内

## 性能

### 内存占用高

- Ollama 模型会占内存(7B 模型约 5GB)
- Silo 本身约 100-200MB(PySide6 + Python)
- 如内存紧张, 用更小的模型或切换云端

### CPU 占用高

- 刷新间隔太短? 增大 `refresh_interval_minutes`
- LLM 推理是 CPU 密集型, 正常现象
- 用云端 provider 可降低本地 CPU

## 数据

### 数据库损坏

```powershell
silo data reset
```

这会删除应用数据库(待办/会话/权重等), 但不影响原始数据源。

### 如何备份

应用数据在 `%APPDATA%/silo/`:
- `silo.db` — 应用数据库
- `config.toml` — 配置
- `secrets/` — 密钥(敏感)

备份整个目录即可。

### 如何完全清除

```powershell
silo data reset
silo data clear-cache
# 然后删除 %APPDATA%/silo/
```

## UI

### 窗口不显示

- 检查系统托盘(可能已最小化到托盘)
- 检查是否有另一个实例运行(`silo` 默认单实例)
- 查日志: `%APPDATA%/silo/logs/`

### 主题切换无效

- 重启应用
- 检查 `config.toml` 的 `ui.theme` 值

## 获取帮助

- 📖 [完整文档](https://yry1816186-pixel.github.io/Silo)
- 🐛 [报告 Bug](https://github.com/yry1816186-pixel/Silo/issues/new?template=bug_report.md)
- 💬 [参与讨论](https://github.com/yry1816186-pixel/Silo/discussions)
- 📧 [安全问题](mailto:security@silo-assistant.dev)
