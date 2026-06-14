# LLM 提供方

Silo 通过 [LiteLLM](https://github.com/BerriAI/litellm) 统一支持 140+ LLM provider,
切换 provider 零代码改动。

## 本地 LLM (推荐, 隐私优先)

### Ollama

**推荐首选**。本地运行,数据不出本机。

```powershell
# 安装
winget install Ollama.Ollama

# 拉取模型 (约 4.7GB)
ollama pull qwen2.5:7b-instruct-q4_K_M

# 启动服务
ollama serve
```

Silo 设置 → LLM → 选择 **本地 Ollama**, 模型填 `qwen2.5:7b-instruct-q4_K_M`。

**推荐模型**:
- `qwen2.5:7b-instruct-q4_K_M` (4.7GB, 推荐, 中文好)
- `qwen2.5:3b-instruct` (2GB, 显存不足时降级)
- `qwen2.5:14b-instruct-q4_K_M` (8GB, 更准但更慢)

### LM Studio

GUI 工具, 适合喜欢图形界面管理模型的用户。

1. 安装 [LM Studio](https://lmstudio.ai/)
2. 下载模型
3. 启动 Local Server (默认 `localhost:1234`)
4. Silo 设置 → LLM → **本地 LM Studio**

## 云端 LLM (可选, 数据出本机)

> ⚠️ 启用任何云端 provider 前, Silo 会**强制弹窗**提醒"数据将离开本机"。

### DeepSeek

性价比最高。

- 注册: https://platform.deepseek.com/
- 模型: `deepseek-chat` 或 `deepseek-reasoner`
- 配置: 填入 API key, 模型名

### 通义千问 (Qwen / DashScope)

阿里云出品, 中文能力强。

- 注册: https://dashscope.aliyun.com/
- 模型: `qwen-max` / `qwen-plus` / `qwen-turbo`

### 智谱 GLM (Z.AI)

- 注册: https://z.ai/
- 模型: `glm-4` / `glm-4-flash`

### Moonshot (Kimi)

长上下文优势。

- 注册: https://platform.moonshot.cn/
- 模型: `moonshot-v1-8k` / `moonshot-v1-32k` / `moonshot-v1-128k`

## 配置示例

### 配置文件 (TOML)

```toml
[llm]
provider = "ollama"  # 或 "deepseek" / "qwen" / "glm" / "moonshot"
model = "qwen2.5:7b-instruct-q4_K_M"
host = "http://localhost:11434"
temperature = 0.2
timeout_seconds = 120
max_messages_per_call = 80

# 云端 provider 额外字段:
# api_key = "sk-..."  (建议用 `silo` 设置界面填, 不写入文件)
# cloud_confirmed = true  (启用云端时自动设)
```

### 通过 API 切换

```python
from silo.core.config import LLMConfig, LLMProvider
from silo.llm.provider import create_provider

cfg = LLMConfig(provider=LLMProvider.OLLAMA, model="qwen2.5")
provider = create_provider(cfg)
```

## 隐私对比

| 类型 | 数据流向 | 延迟 | 成本 | 准确度 |
|------|---------|------|------|--------|
| 本地 Ollama | ✅ 全程本机 | 中(依赖硬件) | 免费(电费) | 中-高 |
| 本地 LM Studio | ✅ 全程本机 | 中 | 免费 | 中-高 |
| 云端 DeepSeek | ⚠️ 出本机 | 低 | 极低 | 高 |
| 云端 Qwen | ⚠️ 出本机 | 低 | 低 | 高 |
| 云端 GLM | ⚠️ 出本机 | 低 | 低 | 高 |

## 故障排查

详见 [故障排查](troubleshooting.md)。
