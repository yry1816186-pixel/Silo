# 贡献指南

首先,**感谢你愿意为思路 Silo 贡献力量**!🎉

无论你是想报告 Bug、提议功能、改进文档,还是提交代码,都非常欢迎。

## 📋 快速清单

提交代码前,请确认:

- [ ] 已阅读 [架构文档](docs/architecture.md),理解项目分层
- [ ] 代码通过 `ruff check .` 和 `ruff format --check .`
- [ ] 代码通过 `mypy` 类型检查(strict 模式)
- [ ] 新增/修改的逻辑有对应测试,整体覆盖率不低于 80%
- [ ] commit message 遵循 [Conventional Commits](https://www.conventionalcommits.org/)
- [ ] 如果是新增功能,先在 [Discussions](https://github.com/yry1816186-pixel/Silo/discussions) 讨论过

## 🛠 开发环境搭建

```powershell
# 1. Fork & 克隆
git clone https://github.com/<your-username>/silo.git
cd silo

# 2. 虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows
# source .venv/bin/activate    # macOS/Linux

# 3. 安装(含开发依赖)
pip install -e ".[dev]"

# 4. 安装 pre-commit hooks
pre-commit install

# 5. 跑一次完整检查
ruff check .
ruff format --check .
mypy
pytest
```

## 🧪 测试

测试分层:

| 目录 | 范围 | 标记 |
|------|------|------|
| `tests/unit/` | 纯逻辑单测 | `@pytest.mark.unit` |
| `tests/integration/` | 多模块联动 | `@pytest.mark.integration` |
| `tests/llm/` | LLM 评测(需后端) | `@pytest.mark.llm`(默认 skip) |
| `tests/ui/` | Qt UI | `@pytest.mark.ui` |

```powershell
# 只跑单测(最快)
pytest tests/unit -m unit

# 跑除 LLM 外的所有
pytest -m "not llm"

# 看覆盖率
pytest --cov=silo --cov-report=html
start htmlcov\index.html
```

## 🎨 代码风格

- **Linter / Formatter**:[Ruff](https://docs.astral.sh/ruff/),配置在 `pyproject.toml`
- **类型检查**:Mypy strict,不允许 `Any`(除第三方无 stub)
- **行宽**:100 字符
- **命名**:`snake_case` 函数与变量,`PascalCase` 类,`UPPER_SNAKE` 常量
- **导入**:Ruff isort 自动排序,`silo` 作为 first-party
- **文档字符串**:Google 风格,公开 API 必须有

## 📝 Commit Message 规范

遵循 [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <subject>

<body>

<footer>
```

**type**:`feat` / `fix` / `docs` / `style` / `refactor` / `test` / `chore` / `perf` / `build` / `ci`
**scope**:`core` / `datasources` / `llm` / `scheduler` / `platform` / `ui` / `docs` / `ci`(可选)

示例:
```
feat(llm): 接入 DeepSeek 云端 provider

- LiteLLM 统一抽象,启用时弹窗确认数据出本机
- 配置项 `llm.provider = "deepseek"`
- 新增 12 个评测用例

Closes #42
```

## 🔄 PR 流程

1. 从 `main` 切出分支:`feat/your-feature` 或 `fix/issue-42`
2. 保持小而聚焦的提交(每个 commit 独立可编译)
3. 如果 PR 解决了某个 issue,在描述中写 `Closes #N`
4. CI 全绿后请求 review
5. Squash merge 到 `main`

## 🏗 架构约定(重要)

- **Core 层不得 import UI 层**(`silo.core` 不能依赖 `silo.ui`)
- **UI 层通过 Qt 信号槽与后端通信**,禁止后台线程直接操作 UI
- **数据源通过 `DataSource` 抽象接口**接入,新增数据源实现该接口即可
- **解密相关代码不进本仓库**,通过上游 Rust 二进制 + 本地密钥派生算法
- **所有路径通过 `platform.paths` 解析**,禁止硬编码绝对路径

## 🐛 报告 Bug

使用 [Bug Report 模板](.github/ISSUE_TEMPLATE/bug_report.md),请包含:

- 操作系统版本
- Silo 版本(`python -m silo --version`)
- 复现步骤
- 期望行为 vs 实际行为
- 日志(脱敏后)

## 💡 提议功能

先在 [Discussions](https://github.com/yry1816186-pixel/Silo/discussions) 的 "Ideas" 区发帖讨论,
达成共识后再开 issue。这样避免重复劳动。

## ⚖️ 行为准则

参与本项目即代表你同意遵守 [Contributor Covenant 行为准则](CODE_OF_CONDUCT.md)。
请保持友善、尊重、包容。

## ❓ 有疑问?

- 💬 [GitHub Discussions](https://github.com/yry1816186-pixel/Silo/discussions)
- 📧 私密安全问题:[SECURITY.md](SECURITY.md)
