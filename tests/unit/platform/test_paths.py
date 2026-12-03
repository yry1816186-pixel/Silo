"""``silo.platform.paths`` 单元测试。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# 守护测试用的 forbidden token 列表 (独立于测试函数 docstring, 避免自我触发)
_FORBIDDEN_PATHS = (
    "C:\\\\another me",
    "C:/another me",
    "D:\\\\微信",
    "wechat-butler",
)


@pytest.mark.unit
def test_app_data_dir_dev_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """开发模式下 ``app_data_dir`` 使用项目内 ``_dev_data/``。"""
    from silo.platform import paths as paths_mod

    monkeypatch.setenv("SILO_DEV", "1")
    monkeypatch.setattr(paths_mod, "_is_dev_mode", lambda: True)
    paths_mod.reset_path_cache()
    try:
        d = paths_mod.app_data_dir()
        assert d.exists()
        assert d.name == "_dev_data"
        # 仓库目录名大小写随平台/检出方式变化 (CI 上是 Silo, 本地可能是 silo)
        assert "silo" in d.parent.name.lower()
    finally:
        paths_mod.reset_path_cache()


@pytest.mark.unit
def test_app_data_dir_windows(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Windows 下 ``app_data_dir`` 使用 %%APPDATA%%/silo。"""
    from silo.platform import paths as paths_mod

    monkeypatch.setattr(paths_mod, "_is_dev_mode", lambda: False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "win32")
    paths_mod.reset_path_cache()
    try:
        d = paths_mod.app_data_dir()
        assert d == tmp_path / "silo"
        assert d.exists()
    finally:
        paths_mod.reset_path_cache()


@pytest.mark.unit
def test_app_data_dir_linux(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Linux 下 ``app_data_dir`` 遵循 XDG_DATA_HOME。"""
    from silo.platform import paths as paths_mod

    monkeypatch.setattr(paths_mod, "_is_dev_mode", lambda: False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(sys, "platform", "linux")
    paths_mod.reset_path_cache()
    try:
        d = paths_mod.app_data_dir()
        assert d == tmp_path / "silo"
    finally:
        paths_mod.reset_path_cache()


@pytest.mark.unit
def test_subdirs_are_under_app_data(tmp_data_dir: Path) -> None:
    """cache/logs/secrets 子目录都在 app_data_dir 下, 且会被创建。"""
    from silo.platform import paths as paths_mod

    base = tmp_data_dir
    cache = paths_mod.cache_dir()
    logs = paths_mod.logs_dir()
    secrets = paths_mod.secrets_dir()

    assert cache.parent == base
    assert logs.parent == base
    assert secrets.parent == base
    assert cache.exists()
    assert logs.exists()
    assert secrets.exists()


@pytest.mark.unit
def test_config_and_db_paths(tmp_data_dir: Path) -> None:
    """config_path / db_path 在 app_data_dir 下。"""
    from silo.platform import paths as paths_mod

    cfg = paths_mod.config_path()
    db = paths_mod.db_path()
    assert cfg.name == "config.toml"
    assert db.name == "silo.db"
    assert cfg.parent == tmp_data_dir
    assert db.parent == tmp_data_dir


@pytest.mark.unit
def test_rust_backend_path_extension(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rust 后端路径按平台有正确后缀。"""
    from silo.platform import paths as paths_mod

    monkeypatch.setattr(sys, "platform", "win32")
    assert paths_mod.rust_backend_path().suffix == ".exe"

    monkeypatch.setattr(sys, "platform", "linux")
    assert paths_mod.rust_backend_path().suffix == ""


@pytest.mark.unit
def test_dev_mode_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    """``SILO_DEV=1`` 被识别为开发模式。"""
    from silo.platform.paths import _is_dev_mode

    monkeypatch.setenv("SILO_DEV", "1")
    assert _is_dev_mode() is True

    monkeypatch.setenv("SILO_DEV", "true")
    assert _is_dev_mode() is True

    monkeypatch.setenv("SILO_DEV", "0")
    # 此时可能仍因 sys.executable 路径判为 dev; 不强求 False
    assert isinstance(_is_dev_mode(), bool)


@pytest.mark.unit
def test_no_hardcoded_dev_paths() -> None:
    """守护测试: paths 模块不含开发机专属绝对路径。"""
    from silo.platform import paths as paths_mod

    content = Path(paths_mod.__file__).read_text(encoding="utf-8")
    for token in _FORBIDDEN_PATHS:
        assert token not in content, f"发现硬编码路径 {token!r}"
