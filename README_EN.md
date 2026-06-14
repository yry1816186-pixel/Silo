<div align="center">

# 思路 Silo

**A Local-First Intelligent Task Assistant**

Let a local LLM read your message streams, automatically extract to-dos, files,
and conversation summaries, and keep a lightweight desktop reminder.

All data stays on your machine (unless you explicitly enable cloud).

[![CI](https://img.shields.io/github/actions/workflow/status/yry1816186-pixel/Silo/ci.yml?branch=main&label=CI&logo=github)](docs/actions)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)

[Features](#-features) ·
[Quick Start](#-quick-start) ·
[Architecture](#-architecture) ·
[LLM Providers](#-llm-providers) ·
[Contributing](#-contributing)

</div>

---

## 🌟 What is it?

**Silo** is an intelligent assistant that runs on your computer. It:

1. **Incrementally reads** data sources you authorize (built-in support for a
   local chat client; manual file import is also available)
2. Uses a **local LLM** (via Ollama) to reason **on your own machine**,
   extracting to-dos, files to handle, and conversation summaries
3. Shows a **lightweight floating window + system tray** with proactive
   reminders for important items
4. **Learns from feedback** — click "ignore" or "done" and it adjusts weights,
   getting smarter the more you use it

**Core principles: privacy-first, local inference, never sends messages.**

## ✨ Features

- 🔒 **Privacy-first** — fully local by default. LLM inference happens on your
  machine; message content is never sent to any server
- 🧠 **Local LLM** — auto-detects Ollama, one-click model pull; optional cloud
  APIs (DeepSeek/Qwen/GLM/Kimi)
- 🎯 **Smart extraction** — rule layer pre-filter + LLM semantic judgement,
  importance scoring to cut noise; prefers false negatives over false positives
- 📋 **Todo management** — auto dedup, aging, priority tagging; mark done /
  ignore / view source
- 📎 **File reminders** — auto-detects group/received files, prompts handling
- 🪟 **Desktop resident** — PySide6 floating window + system tray + native
  notifications; dark/light/midnight themes
- 🔄 **Feedback learning** — patterns you ignore/complete are remembered and
  down-weighted
- 🧩 **Pluggable data sources** — `DataSource` abstraction; built-in chat
  client + manual import; future email/IM extensibility
- 📦 **Out of the box** — Windows installer & portable builds, auto-update,
  China-mirror acceleration

## 🚀 Quick Start

### Option A: Download installer (recommended)

See [Releases](https://github.com/yry1816186-pixel/Silo/releases):
- `Silo-Setup-x.y.z.exe` — installer (with auto-update)
- `Silo-Portable-x.y.z.zip` — portable (unzip & run)

### Option B: From source (developers)

```powershell
git clone https://github.com/yry1816186-pixel/Silo.git
cd silo
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m silo init    # first-run wizard
python -m silo         # start
```

## 🏗 Architecture

See [architecture docs](docs/architecture.md). Key design:

- **Core layer has zero UI dependencies** — all business logic independently testable
- **Pluggable data sources** — chat client is one backend behind the `DataSource` interface
- **Decryption logic separated from decryption code** — key derivation built-in;
  memory scanning / offsets come from an upstream Rust project (this repo ships
  no decryption code, reducing legal risk)
- **LLM via LiteLLM** — switch providers with zero code changes

## 🧠 LLM Providers

| Type | Provider | Privacy | Notes |
|------|----------|---------|-------|
| **Local** (default) | Ollama | ✅ on-device | auto-detect, one-click pull |
| Local | LM Studio | ✅ on-device | OpenAI-compatible endpoint |
| **Cloud** (optional) | DeepSeek | ⚠️ leaves device | best value |
| Cloud | Qwen | ⚠️ leaves device | Alibaba DashScope |
| Cloud | GLM | ⚠️ leaves device | Z.AI |
| Cloud | Moonshot/Kimi | ⚠️ leaves device | long context |

Enabling any cloud provider requires an explicit confirmation dialog.

## 🤝 Contributing

Contributions welcome! See [CONTRIBUTING.md](CONTRIBUTING.md). Install hooks:
```powershell
pip install -e ".[dev]"
pre-commit install
```

## 🗺 Roadmap

- [x] Phase 0 — skeleton, CI/CD, quality gates
- [ ] Phase 1 — Core layer
- [ ] Phase 2 — Data source backends
- [ ] Phase 3 — LLM layer
- [ ] Phase 4 — Scheduler & platform
- [ ] Phase 5 — PySide6 UI
- [ ] Phase 6 — Distribution

## ⚖️ Legal

- Licensed under **AGPL-3.0-or-later**
- Use only to analyze **your own** data; comply with applicable laws
- This repo contains **no** code to bypass software encryption; data reading
  relies on upstream open-source tooling

> 中文版请见 [README.md](README.md)
