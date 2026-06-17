"""Tests for the update manifest signing helper."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path("scripts/sign_manifests.py")


def _write_manifest(tmp_path: Path) -> Path:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "latest.yml").write_text("version: 4.0.0\n", encoding="utf-8")
    return dist


def _clean_env(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.pop("SILO_UPDATE_SIGNING_KEY", None)
    env["HOME"] = str(tmp_path / "home")
    env["USERPROFILE"] = str(tmp_path / "home")
    return env


def test_sign_manifests_skips_missing_key_for_local_dev(tmp_path: Path) -> None:
    """Local development may build unsigned manifests explicitly."""
    dist = _write_manifest(tmp_path)

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--dist-dir", str(dist)],
        check=False,
        capture_output=True,
        env=_clean_env(tmp_path),
        text=True,
    )

    assert proc.returncode == 0
    assert not (dist / "latest.sig").exists()


def test_sign_manifests_requires_key_in_release_mode(tmp_path: Path) -> None:
    """Release CI must fail instead of silently publishing unsigned manifests."""
    dist = _write_manifest(tmp_path)

    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--dist-dir", str(dist), "--require-key"],
        check=False,
        capture_output=True,
        env=_clean_env(tmp_path),
        text=True,
    )

    assert proc.returncode == 1
    assert "Release CI" in proc.stderr
    assert not (dist / "latest.sig").exists()
