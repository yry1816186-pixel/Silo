[简体中文](README.md) · [English](README_EN.md)

<div align="center">

# 思路 Silo

**Local-first Intelligent Task Assistant**

Let a local LLM read your message streams, automatically extract to-dos, files,
and conversation summaries, and keep a lightweight desktop reminder always on.
All data stays on your machine (unless you explicitly enable cloud).

[![CI](https://img.shields.io/github/actions/workflow/status/yry1816186-pixel/Silo/ci.yml?branch=main&label=CI&logo=github)](docs/actions)
[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![Code style: ruff](https://img.shields.io/badge/code%20style-ruff-261230.svg)](https://docs.astral.sh/ruff/)
[![Coverage](https://img.shields.io/badge/coverage-target%20%3E%3D80%25-green.svg)](tests/)

[Features](#-features) ·
[Quick Start](#-quick-start) ·
[Architecture](#-architecture) ·
[LLM Providers](#-llm-providers) ·
[Documentation](#-documentation) ·
[Contributing](#-contributing) ·
[Roadmap](#-roadmap)

</div>

---

## 🌟 What is it?

**Silo** is an intelligent assistant that runs on your computer. It will:

1. **Incrementally read** the data sources you authorize (built-in support for
   local chat client data, with optional manual file import)
2. Use a **local LLM** (Ollama) to reason **on your own machine**, extracting
   to-dos you actually need to handle, files to process, and conversation
   summaries
3. Keep a **lightweight floating window + system tray** resident on your
   desktop, proactively reminding you of important items
4. **Learn from feedback** — when you click "ignore" or "done", it adjusts
   weights and understands you better the more you use it

**Core principles: Privacy First, local inference, never sends messages.**

## ✨ Features

| Feature | Description |
|---------|-------------|
| 🔒 **Privacy First** | Fully local by default. LLM inference happens on your machine; message content is never sent to any server |
| 🧠 **Local LLM** | Auto-detects Ollama with one-click guided model pull; optional cloud APIs (DeepSeek/Qwen/GLM/Kimi) |
| 🎯 **Smart Extraction** | Rule-based pre-filtering + LLM semantic judgment dual-layer mechanism, importance scoring to filter noise; prefers false negatives over false positives |
| 📋 **Todo Management** | Auto dedup, aging, priority tagging; supports done / ignore / view source |
| 📎 **File Reminders** | Auto-detects group files / received files, prompts you to handle them |
| 🪟 **Desktop Resident** | PySide6 floating window + system tray + native notifications; dark / light / midnight themes |
| 🔄 **Feedback Learning** | Patterns you ignore / complete are remembered and down-weighted, getting more precise over time |
| 🧩 **Pluggable Data Sources** | Abstract `DataSource` interface, built-in chat client + manual import, future extensibility for email / IM |
| 🤝 **WeChat Companion Launch** | Launching Silo automatically starts WeChat, or WeChat starting automatically brings up Silo; one-click `silo setup` auto-discovers + extracts keys |
| 🌙 **Do Not Disturb** | Configure a "23:00-07:00" period to mute reminders (urgent items can break through), no interruptions at night |
| 📦 **Out of the Box** | Windows installer and portable builds provided, auto-update, China mirror acceleration supported |

## 🚀 Quick Start

### Option 1: Download the installer (recommended for regular users)

Go to [Releases](https://github.com/yry1816186-pixel/Silo/releases) to download
the latest version:

- **`Silo-Setup-vx.y.z.exe`** — Installer (recommended, with auto-update)
- **`Silo-Portable-x.y.z.zip`** — Portable (unzip and run)

> 🇨🇳 Slow GitHub access from China? The Releases page also provides Alibaba
> Cloud / USTC mirror download links.

### Option 2: Run from source (developers)

```powershell
# 1. Clone
git clone https://github.com/yry1816186-pixel/Silo.git
cd silo

# 2. Create a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install (including dev dependencies)
pip install -e ".[dev]"

# 4. One-click WeChat auto-config (requires admin privileges + WeChat logged in)
#    Auto: download wx_key.dll → inject WeChat Hook to extract key → detect Ollama → first decryption
python -m silo setup

# 5. Launch (auto-starts WeChat on launch, see "WeChat Companion Launch")
python -m silo
```

> ⚠️ **`silo setup` requires administrator privileges**: wx_key.dll hooks the
> WeChat process via DLL injection, requiring `PROCESS_ALL_ACCESS`. Right-click
> PowerShell → "Run as administrator". The first setup will auto-download
> [wx_key.dll](https://github.com/ycccccccy/wx_key/releases)
> (~50MB, with China mirror acceleration).
>
> 💡 **LLM auto-config**: If [Ollama](https://ollama.com) is installed locally,
> setup will auto-detect and configure it as the LLM provider (data stays fully
> local). It also works without Ollama — setup will prompt installation
> instructions.
>
> 💡 **WeChat companion**: "Launch Silo auto-starts WeChat" is enabled by
> default. For the reverse (WeChat starting brings up Silo), run
> `python -m silo companion install`. Check companion status with
> `python -m silo companion status`.

See the [Quick Start documentation](docs/getting-started.md) for details.

## 🏗 Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        PySide6 UI                           │
│  Floating Window · Main Window · Settings · Init Wizard ·   │
│  Tray · Notifications                                       │
└────────────────────────┬────────────────────────────────────┘
                         │ Qt signals/slots (thread-safe)
┌────────────────────────▼────────────────────────────────────┐
│                     Scheduler (scheduler)                   │
│  Scheduled refresh · Event trigger · Manual trigger · FSM   │
└────────────────────────┬────────────────────────────────────┘
                         │
          ┌──────────────┴──────────────┐
          ▼                             ▼
┌──────────────────┐          ┌─────────────────────┐
│  DataSource × N  │          │      LLM Layer      │
│ (pluggable data  │          │  LiteLLM unified    │
│  sources)        │          │  abstraction        │
│                  │          │                     │
│ • Chat client    │          │ • Local Ollama      │
│ • Manual import  │          │ • DeepSeek (opt.)   │
│ • Email (planned)│          │ • Qwen / GLM / Kimi │
│ • IM (planned)   │          │   (opt., explicit)  │
└────────┬─────────┘          └──────────┬──────────┘
         │                               │
         ▼                               ▼
┌─────────────────────────────────────────────────────────────┐
│              Core (domain core, pure logic)                 │
│  Models · Repository(SQLite) · Importance · Feedback        │
└─────────────────────────────────────────────────────────────┘
```

**Key design principles:**
- **Core layer has zero UI dependencies** — all business logic is independently
  testable
- **Pluggable data sources** — the chat client is just one backend, isolated
  via the `DataSource` abstract interface
- **Decryption layer separated from decryption code** — key derivation
  algorithm is built-in, but the actual memory scanning / offsets are provided
  by an upstream Rust project (this repo contains no decryption code, reducing
  legal risk)
- **LLM via LiteLLM unified abstraction** — switch providers with zero code
  changes

See the [Architecture documentation](docs/architecture.md) for details.

## 🧠 LLM Providers

| Type | Provider | Privacy | Notes |
|------|----------|---------|-------|
| **Local** (default) | Ollama | ✅ Fully on-device | Auto-detects local service, one-click guided pull of `qwen2.5` |
| Local | LM Studio | ✅ Fully on-device | OpenAI-compatible endpoint |
| **Cloud** (optional) | DeepSeek | ⚠️ Data leaves device | Best value, forces a confirmation dialog when enabled |
| Cloud | Qwen / Tongyi Qianwen | ⚠️ Data leaves device | Alibaba DashScope |
| Cloud | GLM / Zhipu | ⚠️ Data leaves device | Z.AI |
| Cloud | Moonshot / Kimi | ⚠️ Data leaves device | Long-context advantage |

> Before enabling any cloud provider, the app will **force a dialog** reminding
> you that "message content will leave this machine", requiring your explicit
> confirmation.

## 📖 Documentation

- [Quick Start](docs/getting-started.md)
- [Architecture Design](docs/architecture.md)
- [LLM Provider Configuration](docs/llm-providers.md)
- [Data Sources](docs/data-sources/)
- [Troubleshooting](docs/troubleshooting.md)
- [Changelog](CHANGELOG.md)

## 🤝 Contributing

Contributions welcome! Please read the [Contributing Guide](CONTRIBUTING.md)
first.

- 🐛 [Report a Bug](https://github.com/yry1816186-pixel/Silo/issues/new?template=bug_report.md)
- ✨ [Request a Feature](https://github.com/yry1816186-pixel/Silo/issues/new?template=feature_request.md)
- 💬 [Join Discussions](https://github.com/yry1816186-pixel/Silo/discussions)

Install pre-commit hooks before development:
```powershell
pip install -e ".[dev]"
pre-commit install
```

## 🗺 Roadmap

- [x] Phase 0 — Engineering skeleton, CI/CD, quality gates
- [x] Phase R0 — Rescue fixes (Qt cross-thread / IPC RCE / master key leak / supply-chain fail-closed)
- [x] Phase R1 — Domain refactor (ScoringConfig / DueDateParser / FeedbackLearner v2 / substring bug fix)
- [x] Phase R2 — LLM layer rebuild (LLMGateway error classification + retry + streaming + token budget / PII redaction / prompt versioning / golden set eval)
- [x] Phase R3 — Data source pluginization (entry_points discovery / WeChat auto-discovery + version detection + key wizard / manual mtime cache)
- [x] Phase R4 — UI completion (system tray / native notifications / settings dialog / init wizard / context viewer / ReminderService)
- [x] Phase R5 — Platform & distribution (client auto-update / crash reporting / keyring keychain / CLI enhancements)
- [x] Phase R6 — Quality / docs / release (E2E tests / version 2.0.0 / CHANGELOG)
- [x] **Phase F (v3.0.0) — Usability overhaul**:
  Fixed `silo setup` hang / key extraction import breakage / collect_db_salts
  type bug / notification thread safety / updater signature always-True /
  settings PII + budget decorator controls;
  added **WeChat ↔ Silo companion launch** / **Do Not Disturb** / settings
  hot-reload / Rust SHA manifest dynamic pull
- [x] **Phase G (v3.0.1) — Decryption pipeline fix**:
  Rewrote `db_decryptor.py` SQLCipher 4 page assembly algorithm (byte-aligned
  with the wechat-dump-rs reference implementation, preserving the reserve
  region, verified by 9 round-trip tests);
  fixed `backend.py` health_check triple bug; also fixed settings.py NameError
  / companion.py mutable default values and other real bugs; ruff fully green
  (94 historical lints cleared)
- [x] **Phase H (v3.0.2) — End-to-end working (wx_key.dll integration)**:
  Dropped wechat-dump-rs (brute-force scan + DMCA), switched to
  [ycccccccy/wx_key](https://github.com/ycccccccy/wx_key)'s **DLL injection
  Hook** approach to extract the key (intercepts WeChat's own `setCipherKey`
  call, millisecond-level 100% accurate);
  first `silo setup` auto-downloads wx_key.dll + detects Ollama for auto-config
  + triggers first decryption;
  verified 21/21 db pass on real devices, decrypted 10726 contacts + 390
  message tables
- [x] **Phase I (v3.0.3) — Zero-CLI experience (double-click to use)**:
  Double-clicking the desktop icon auto-completes all initialization (no
  `silo setup` needed); launching Silo brings up WeChat, exiting Silo closes
  WeChat (graceful exit + force fallback); reuses valid existing key to skip
  re-extraction

**Future plans:**
- Email data source (IMAP) / Telegram / more IM integrations
- macOS / Linux native notifications + installers
- Mobile companion app
- LLM streaming output + multi-model concurrency
- Custom reminder rules (user-configured thresholds / quiet hours)

## ⚖️ Legal & Disclaimer

- This project is open-sourced under **AGPL-3.0**
- This tool is only for analyzing **your own** data. Please comply with
  applicable laws and regulations
- **Regarding encrypted data reading**: This repo includes SQLCipher 4 standard
  cryptographic **decryption primitives** (PBKDF2-HMAC-SHA512 key derivation +
  AES-256-CBC + HMAC-SHA512, in `key_provider.py` + `db_decryptor.py`), used
  to decrypt the user's own WeChat database. The decryption algorithm is
  **byte-aligned** with the open-source reference implementation
  [wechat-dump-rs](https://github.com/0xlane/wechat-dump-rs/blob/master/wxdump/src/lib.rs)
- **Regarding key extraction**: The master key is obtained via
  [wx_key](https://github.com/ycccccccy/wx_key) (MIT licensed) DLL injection
  Hook. This repo **does not distribute** wx_key.dll; it is auto-downloaded
  from its official GitHub release on first `silo setup`. This project only
  provides the ctypes bridge call (`wxkey_backend.py`) and does not contain
  the DLL source code
- See [SECURITY.md](SECURITY.md) and the [Disclaimer](docs/legal.md) for
  details

## 📄 License

[GNU Affero General Public License v3.0 or later](LICENSE)
