"""LLM 抽象层 (基于 LiteLLM)。

- :mod:`provider` — Provider 抽象 + LiteLLM 适配
- :mod:`local` — 本地 Ollama / LM Studio 自动检测
- :mod:`cloud` — 可选云端 provider (DeepSeek/Qwen/GLM/Kimi)
- :mod:`analyzer` — 待办/文件提取分析器
- :mod:`prompts` — 系统提示词

核心理念: 本地优先 (privacy-first)。云端 provider 启用时强制用户确认。
"""

from __future__ import annotations

__all__: list[str] = []
