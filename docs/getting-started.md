# 快速开始

## 系统要求

- **Windows 10/11** (64 位)
- **Python 3.11+** (从源码运行时需要)
- **Ollama** (用于本地 LLM 推理, 可选但推荐)

## 方式一:安装版 (推荐)

1. 下载最新的 `Silo-Setup-vx.y.z.exe`
2. 双击运行, 按向导安装
3. 启动 Silo (桌面快捷方式或开始菜单)
4. 首次运行会进入初始化向导

## 方式二:便携版

1. 下载 `Silo-Portable-x.y.z.zip`
2. 解压到任意目录
3. 双击 `silo.exe`

> 便携版数据保存在程序目录下, 删除即卸载。

## 方式三:从源码 (开发者)

```powershell
# 1. 克隆仓库
git clone https://github.com/yry1816186-pixel/Silo.git
cd silo

# 2. 创建虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. 安装 (含开发依赖)
pip install -e ".[dev]"

# 4. 首次运行 — 初始化向导
python -m silo init

# 5. 启动
python -m silo
```

## 初始化向导

首次运行 `silo init` 会引导你:

1. **选择数据源** — 聊天客户端 / 手动导入
2. **配置数据源** — (聊天客户端) 提取密钥 + 下载 Rust 后端
3. **配置 LLM** — 本地 Ollama(推荐) / 云端 API
4. **设置刷新间隔** — 默认每小时

## 配置 Ollama (本地 LLM)

```powershell
# 安装 Ollama (如未安装)
winget install Ollama.Ollama

# 拉取推荐模型 (约 4.7GB)
ollama pull qwen2.5:7b-instruct-q4_K_M

# 启动 Ollama 服务
ollama serve
```

然后在 Silo 设置中选择 LLM → 本地 Ollama。

## 配置云端 LLM (可选)

如果本地机器性能不足, 可选启用云端 API:

1. 注册一个云端 provider (DeepSeek / Qwen / GLM / Kimi)
2. 获取 API key
3. 在 Silo 设置 → LLM → 选择对应 provider, 填入 key

> ⚠️ **启用云端后, 消息内容将离开本机**。Silo 会在启用前强制弹窗提醒。

## 命令行用法

```powershell
silo              # 正常启动 (UI + 调度器)
silo --headless   # 仅后台, 无 UI
silo init         # 初始化向导
silo status       # 查看当前状态
silo doctor       # 环境诊断
silo refresh      # 触发运行中实例刷新
silo data clear-cache  # 清除解密缓存
silo --version    # 打印版本
```

## 下一步

- [架构设计](architecture.md) — 了解 Silo 如何工作
- [LLM 提供方](llm-providers.md) — 详细配置 LLM
- [故障排查](troubleshooting.md) — 解决常见问题
