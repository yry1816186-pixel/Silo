# Changelog

All notable changes to **思路 Silo** are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added — Phase 0 (工程骨架)

- 项目元数据 `pyproject.toml` (PEP 621),锁定运行时与开发依赖
- 双语 README(`README.md` 中文 / `README_EN.md` 英文)
- AGPL-3.0-or-later 许可证
- 完整 `.gitignore`(敏感数据、Python、IDE、打包产物)
- 跨编辑器 `.editorconfig`
- Ruff(lint + format)+ Mypy(strict)+ Pytest 配置,集成进 `pyproject.toml`
- Pre-commit hooks 配置
- GitHub Actions CI workflow(Windows 矩阵 + 测试 + lint + 类型检查)
- Issue 模板(Bug / Feature / Question)+ PR 模板
- 社区文件:`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`SECURITY.md`
- 源码目录骨架(`src/silo/`)+ 各子包占位 `__init__.py` 与模块接口
- 测试目录骨架 + `conftest.py` + 冒烟测试

### 计划中

- Phase 1 — Core 层(配置/模型/存储/重要度评分/反馈学习)
- Phase 2 — 数据源后端(聊天客户端 + 手动导入)
- Phase 3 — LLM 层(LiteLLM 统一抽象 + 本地/云端 provider)
- Phase 4 — 调度与平台(托盘/通知/自启/单实例 IPC)
- Phase 5 — PySide6 UI(主窗口/悬浮窗/卡片/对话框/主题)
- Phase 6 — 分发(PyInstaller + Inno Setup + 自动更新 + 文档站)

## 版本约定

- **主版本号**:`1.x` 表示本地优先助手基本盘;`2.x` 留给架构性变更
- **次版本号**:新增功能(向前兼容)
- **修订号**:Bug 修复与微小改进(向前兼容)
- **预发布后缀**:`a0`(alpha)/`b0`(beta)/`rc0`(release candidate)
