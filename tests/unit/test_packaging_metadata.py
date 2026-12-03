"""Packaging metadata guards."""

from __future__ import annotations

import tomllib
from pathlib import Path


def test_ui_resources_declared_as_package_data() -> None:
    """Wheel builds must include runtime SVG resources."""
    data = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    patterns = set(data["tool"]["setuptools"]["package-data"]["silo.ui.resources"])

    assert "icons/*.svg" in patterns
    assert "illustrations/*.svg" in patterns


def test_silo_entry_point_is_console_script() -> None:
    """The `silo` command must keep stdout/stderr visible for CLI subcommands."""
    data = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert data["project"]["scripts"]["silo"] == "silo.__main__:main"
    assert "silo" not in data["project"].get("gui-scripts", {})


def test_pyinstaller_spec_collects_ui_resources() -> None:
    """Windows installers must bundle the same UI resources as wheels."""
    spec = Path("installer/silo.spec").read_text(encoding="utf-8")

    assert "collect_data_files" in spec
    assert '"silo.ui.resources"' in spec
    assert 'collect_submodules("silo")' in spec
