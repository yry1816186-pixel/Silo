"""思路 Silo — pytest 全局配置。

提供共享 fixture 与自动 monkeypatch:
- 确保 ``SILO_DEV=1`` 以使用项目内 ``_dev_data/`` (不污染用户目录)
- 临时禁用单实例锁
- Qt 测试用 ``qapp`` / ``qtbot`` (来自 pytest-qt)
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

# 确保 src/ 在 path 里 (允许未安装直接跑测试)
_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# 全程开发模式 (使用项目内 _dev_data, 不动用户目录)
os.environ.setdefault("SILO_DEV", "1")


# ---------------------------------------------------------------------------
# 标记注册 (与 pyproject.toml [tool.pytest.ini_options].markers 一致)
# ---------------------------------------------------------------------------
pytest_markers = (
    "unit: 单元测试 (纯逻辑)",
    "integration: 集成测试",
    "llm: 需要 LLM 后端的测试 (默认 skip)",
    "ui: 需要 Qt 环境的 UI 测试",
    "slow: 较慢的测试",
    "windows: 仅 Windows 平台",
    "benchmark: 性能基准测试 (延迟阈值守护)",
    "sha_check: 测试 SHA256 校验本身 (escape 默认放行 fixture)",
)


def pytest_configure(config: pytest.Config) -> None:
    """注册标记与 ini 选项。"""
    for mark in pytest_markers:
        config.addinivalue_line("markers", mark)


# ---------------------------------------------------------------------------
# LLM 测试默认跳过 (需 --run-llm 显式开启)
# ---------------------------------------------------------------------------


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """自动给 ``llm`` 标记的测试加 skip, 除非 ``--run-llm``。

    注意: 不能用 ``"llm" in item.keywords``, 因为 NodeKeywords 会把
    测试路径里的目录名 (如 ``tests/unit/llm/``) 也算作 keyword,
    导致该目录下所有测试 (包括 test_pii/test_budget 等纯单元测试) 被误 skip。
    正确做法: 用 :meth:`get_closest_marker` 只匹配显式 ``@pytest.mark.llm``。
    """
    run_llm = config.getoption("--run-llm") or False
    skip_llm = pytest.mark.skip(reason="需要 --run-llm 才跑 LLM 测试")
    for item in items:
        if item.get_closest_marker("llm") is not None and not run_llm:
            item.add_marker(skip_llm)


def pytest_addoption(parser: pytest.Parser) -> None:
    """添加 ``--run-llm`` 选项。"""
    parser.addoption(
        "--run-llm",
        action="store_true",
        default=False,
        help="启用 LLM 测试 (默认 skip)",
    )


# ---------------------------------------------------------------------------
# 共享 fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def tmp_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """提供一个临时数据目录, 并 monkeypatch 底层路径函数指向它。

    patch 策略: 替换 ``_os_app_data_dir`` (非 dev 模式分支) 和 ``_is_dev_mode``
    (强制走非 dev 分支), 让真实的 ``app_data_dir/cache_dir/...`` 函数链正常工作
    (包括 mkdir), 而不是替换顶层函数丢失副作用。

    用法::

        def test_something(tmp_data_dir):
            # app_data_dir() 现在返回 tmp_data_dir, 且 cache_dir() 会创建子目录
            ...
    """
    from silo.platform import paths as paths_mod

    monkeypatch.setattr(paths_mod, "_is_dev_mode", lambda: False, raising=False)
    monkeypatch.setattr(paths_mod, "_os_app_data_dir", lambda: tmp_path, raising=False)
    # 清 lru_cache 让新 patch 生效
    paths_mod.reset_path_cache()

    yield tmp_path

    paths_mod.reset_path_cache()


@pytest.fixture()
def clean_silo_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """清理所有 Silo 环境变量, 确保测试隔离。"""
    for k in list(os.environ):
        if k.startswith("SILO_") or k.startswith("OLLAMA_"):
            monkeypatch.delenv(k, raising=False)
    yield


# ---- Repository fixture (跨所有测试可用) ----


@pytest.fixture()
def repo(tmp_path):
    """提供一个干净的 :class:`Repository` (临时 db)。"""
    from contextlib import suppress

    from silo.core.repository import Repository

    db = tmp_path / "test.db"
    r = Repository(db)
    yield r
    r.close()
    # 清理 wal/shm
    for suffix in ("-wal", "-shm", "-journal"):
        with suppress(FileNotFoundError):
            (db.with_suffix(db.suffix + suffix)).unlink()
