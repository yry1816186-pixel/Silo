"""``silo.datasources.wechat.wdr_backend`` 测试。

测试策略: 完全 mock subprocess.run / 文件系统, 不依赖真实 wechat-dump-rs.exe / 微信运行。
验证:
- find_wdr 查找逻辑 (找到 / 未找到 / 多候选 / 跳过目录)
- extract_key_with_wdr: subprocess -k → 解析 64hex key (stdout / stderr / 超时 / 异常)
- decrypt_with_wdr: 遍历 db 目录逐个解密 (成功 / 失败 / 部分成功 / 异常 / 输出缺失)
- decrypt_all_with_wdr: -a 自动模式 (成功 / 返回码非 0 / 无路径 / 路径不存在 / 超时)
- is_wdr_available 状态判定
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import wdr_backend as wdr

# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _make_completed(
    *,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess[str]:
    """构造一个 fake CompletedProcess (模拟 subprocess.run 返回值)。"""
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


# ---------------------------------------------------------------------------
# find_wdr / is_wdr_available
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_find_wdr_none_when_absent(tmp_path: Path) -> None:
    """所有候选路径都不存在时返回 None, is_wdr_available 为 False。"""
    with (
        patch("silo.platform.paths.rust_backend_dir", return_value=tmp_path / "backends"),
        patch("silo.platform.paths.app_data_dir", return_value=tmp_path),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WDR_PATH": ""}, clear=False),
        patch.object(wdr.shutil, "which", return_value=None),
    ):
        assert wdr.find_wdr() is None
        assert wdr.is_wdr_available() is False


@pytest.mark.unit
def test_find_wdr_in_backends_dir(tmp_path: Path) -> None:
    """wechat-dump-rs 在 backends 目录时能找到, is_wdr_available 为 True。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    exe = backends / "wechat-dump-rs.exe"
    exe.write_bytes(b"fake")
    with (
        patch("silo.platform.paths.rust_backend_dir", return_value=backends),
        patch("silo.platform.paths.app_data_dir", return_value=tmp_path),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WDR_PATH": ""}, clear=False),
        patch.object(wdr.shutil, "which", return_value=None),
    ):
        found = wdr.find_wdr()
        assert found == exe
        assert wdr.is_wdr_available() is True


@pytest.mark.unit
def test_find_wdr_via_env_path(tmp_path: Path) -> None:
    """WDR_PATH 环境变量指定的路径能找到 wechat-dump-rs。"""
    custom = tmp_path / "custom"
    custom.mkdir()
    exe = custom / "WDR.exe"
    exe.write_bytes(b"fake")
    with (
        patch("silo.platform.paths.rust_backend_dir", return_value=tmp_path / "empty_backends"),
        patch("silo.platform.paths.app_data_dir", return_value=tmp_path / "empty_appdata"),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WDR_PATH": str(exe)}, clear=False),
        patch.object(wdr.shutil, "which", return_value=None),
    ):
        found = wdr.find_wdr()
        assert found == exe


@pytest.mark.unit
def test_find_wdr_via_path(tmp_path: Path) -> None:
    """通过 PATH (shutil.which) 找到 wechat-dump-rs。"""
    exe = tmp_path / "bin" / "wechat-dump-rs"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"fake")
    with (
        patch("silo.platform.paths.rust_backend_dir", return_value=tmp_path / "empty_backends"),
        patch("silo.platform.paths.app_data_dir", return_value=tmp_path / "empty_appdata"),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WDR_PATH": ""}, clear=False),
        patch.object(wdr.shutil, "which", return_value=str(exe)),
    ):
        found = wdr.find_wdr()
        assert found == exe


@pytest.mark.unit
def test_find_wdr_skips_directories(tmp_path: Path) -> None:
    """候选路径是目录时不匹配 (要求 is_file)。"""
    dir_candidate = tmp_path / "wechat-dump-rs.exe"
    dir_candidate.mkdir()
    with patch.object(wdr, "_candidate_paths", return_value=[dir_candidate]):
        assert wdr.find_wdr() is None


# ---------------------------------------------------------------------------
# extract_key_with_wdr
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_success(tmp_path: Path) -> None:
    """成功路径: subprocess -k 返回包含 64hex key 的 stdout。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    test_key = "a1b2c3d4e5f67890" * 4  # 64 hex
    fake_proc = _make_completed(returncode=0, stdout=f"key: {test_key}\n")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        result = wdr.extract_key_with_wdr(timeout=5)
    assert result == test_key.lower()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_wdr_not_found() -> None:
    """wechat-dump-rs 未安装时返回 None。"""
    with (
        patch.object(wdr, "find_wdr", return_value=None),
        patch.object(wdr.subprocess, "run", side_effect=AssertionError("不该调用")),
    ):
        assert wdr.extract_key_with_wdr(timeout=5) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_returncode_nonzero(tmp_path: Path) -> None:
    """子进程返回码非 0 (微信未运行等) 时返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    fake_proc = _make_completed(returncode=1, stdout="", stderr="微信未运行")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        assert wdr.extract_key_with_wdr(timeout=5) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_no_key_in_output(tmp_path: Path) -> None:
    """输出中无 64hex key 时返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    fake_proc = _make_completed(returncode=0, stdout="some output without key", stderr="")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        assert wdr.extract_key_with_wdr(timeout=5) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_from_stderr(tmp_path: Path) -> None:
    """key 在 stderr 中也能被解析 (combined stdout+stderr)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    test_key = "deadbeef" * 8  # 64 hex
    fake_proc = _make_completed(returncode=0, stdout="", stderr=f"extracted: {test_key}")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        result = wdr.extract_key_with_wdr(timeout=5)
    assert result == test_key.lower()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_timeout(tmp_path: Path) -> None:
    """子进程超时返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(
            wdr.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="wdr", timeout=5)
        ),
    ):
        assert wdr.extract_key_with_wdr(timeout=5) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_oserror(tmp_path: Path) -> None:
    """子进程 OSError 返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=OSError("permission denied")),
    ):
        assert wdr.extract_key_with_wdr(timeout=5) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_extract_key_progress_callback(tmp_path: Path) -> None:
    """进度回调被调用。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    test_key = "abcdef0123456789" * 4  # 64 hex
    fake_proc = _make_completed(returncode=0, stdout=test_key, stderr="")
    progress = MagicMock()
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        result = wdr.extract_key_with_wdr(timeout=5, progress=progress)
    assert result == test_key.lower()
    assert progress.call_count >= 1


# ---------------------------------------------------------------------------
# decrypt_with_wdr
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_success(tmp_path: Path) -> None:
    """成功解密: db 文件存在, 子进程成功, 输出文件生成。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg0.db").write_bytes(b"encrypted")
    (db_dir / "msg1.db").write_bytes(b"encrypted")
    output_dir = tmp_path / "output"
    key_hex = "a1b2c3d4" * 8

    def _fake_run(cmd, **kwargs):
        out_path = Path(cmd[6])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"decrypted")
        return _make_completed(returncode=0, stdout="ok", stderr="")

    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=_fake_run),
    ):
        result = wdr.decrypt_with_wdr(db_dir, output_dir, key_hex, timeout=10)
    assert result is True
    assert (output_dir / "msg0.db").exists()
    assert (output_dir / "msg1.db").exists()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_no_db_files(tmp_path: Path) -> None:
    """db 目录为空时返回 False (无 db 可解密)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=AssertionError("不该调用")),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_db_dir_not_exists(tmp_path: Path) -> None:
    """db 目录不存在时返回 False (无 db 可解密)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "nonexistent_db"
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=AssertionError("不该调用")),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_wdr_not_found(tmp_path: Path) -> None:
    """wechat-dump-rs 未安装时返回 False。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg.db").write_bytes(b"x")
    with (
        patch.object(wdr, "find_wdr", return_value=None),
        patch.object(wdr.subprocess, "run", side_effect=AssertionError("不该调用")),
    ):
        assert wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10) is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_subprocess_fails(tmp_path: Path) -> None:
    """子进程返回码非 0 时该 db 计为失败, 整体返回 False。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg.db").write_bytes(b"x")
    fake_proc = _make_completed(returncode=1, stdout="", stderr="decrypt failed")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_output_file_missing(tmp_path: Path) -> None:
    """子进程返回 0 但输出文件未生成时计为失败。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg.db").write_bytes(b"x")
    fake_proc = _make_completed(returncode=0, stdout="ok", stderr="")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_subprocess_exception(tmp_path: Path) -> None:
    """子进程抛异常时该 db 跳过, 整体返回 False。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg.db").write_bytes(b"x")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=OSError("boom")),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is False


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_partial_success(tmp_path: Path) -> None:
    """部分 db 成功部分失败时返回 True (至少一个成功)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "ok.db").write_bytes(b"x")
    (db_dir / "fail.db").write_bytes(b"x")
    call_count = {"n": 0}

    def _fake_run(cmd, **kwargs):
        call_count["n"] += 1
        if call_count["n"] == 1:
            out_path = Path(cmd[6])
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(b"decrypted")
            return _make_completed(returncode=0, stdout="", stderr="")
        return _make_completed(returncode=1, stdout="", stderr="fail")

    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=_fake_run),
    ):
        result = wdr.decrypt_with_wdr(db_dir, tmp_path / "out", "a" * 64, timeout=10)
    assert result is True
    assert call_count["n"] == 2


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_skips_wal_shm_journal(tmp_path: Path) -> None:
    """-wal/-shm/-journal 文件不被解密 (rglob *.db 不匹配)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    (db_dir / "msg.db").write_bytes(b"x")
    (db_dir / "msg.db-wal").write_bytes(b"x")
    (db_dir / "msg.db-shm").write_bytes(b"x")
    (db_dir / "msg.db-journal").write_bytes(b"x")
    output_dir = tmp_path / "out"

    def _fake_run(cmd, **kwargs):
        out_path = Path(cmd[6])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"decrypted")
        return _make_completed(returncode=0, stdout="", stderr="")

    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=_fake_run),
    ):
        result = wdr.decrypt_with_wdr(db_dir, output_dir, "a" * 64, timeout=10)
    assert result is True
    assert (output_dir / "msg.db").exists()
    assert not (output_dir / "msg.db-wal").exists()


# ---------------------------------------------------------------------------
# decrypt_all_with_wdr
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_success(tmp_path: Path) -> None:
    """-a 模式成功: 输出含 output to 路径且路径存在。

    用无空格的 fake 路径 (源码正则 [^\\s]+ 不支持含空格路径),
    再 mock Path.exists 让函数认为路径存在。
    """
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    out_dir = Path("C:/wdr_test_output")
    fake_proc = _make_completed(
        returncode=0,
        stdout=f"decryption complete\noutput to: {out_dir}\n",
        stderr="",
    )
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
        patch.object(Path, "exists", return_value=True),
    ):
        result = wdr.decrypt_all_with_wdr(timeout=10)
    assert result == out_dir


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_wdr_not_found() -> None:
    """wechat-dump-rs 未安装时返回 None。"""
    with (
        patch.object(wdr, "find_wdr", return_value=None),
        patch.object(wdr.subprocess, "run", side_effect=AssertionError("不该调用")),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_returncode_nonzero(tmp_path: Path) -> None:
    """子进程返回码非 0 时返回 None (部分失败 / 无数据库)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    fake_proc = _make_completed(returncode=2, stdout="", stderr="error")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_no_output_path(tmp_path: Path) -> None:
    """输出中无可解析路径时返回 None (无数据库等)。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    fake_proc = _make_completed(returncode=0, stdout="done but no path here", stderr="")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_output_path_not_exists(tmp_path: Path) -> None:
    """解析到路径但路径不存在时返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    missing = tmp_path / "nonexistent"
    fake_proc = _make_completed(
        returncode=0,
        stdout=f"output to: {missing}",
        stderr="",
    )
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_timeout(tmp_path: Path) -> None:
    """子进程超时返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(
            wdr.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd="wdr", timeout=10)
        ),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_oserror(tmp_path: Path) -> None:
    """子进程 OSError 返回 None。"""
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", side_effect=OSError("boom")),
    ):
        assert wdr.decrypt_all_with_wdr(timeout=10) is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wechat-dump-rs 仅 Windows")
def test_decrypt_all_progress_callback(tmp_path: Path) -> None:
    """进度回调被调用。

    用无空格的 fake 路径 (源码正则 [^\\s]+ 不支持含空格路径),
    再 mock Path.exists 让函数认为路径存在。
    """
    exe = tmp_path / "wdr.exe"
    exe.write_bytes(b"fake")
    out_dir = Path("C:/wdr_test_output")
    fake_proc = _make_completed(
        returncode=0,
        stdout=f"output to: {out_dir}",
        stderr="",
    )
    progress = MagicMock()
    with (
        patch.object(wdr, "find_wdr", return_value=exe),
        patch.object(wdr.subprocess, "run", return_value=fake_proc),
        patch.object(Path, "exists", return_value=True),
    ):
        result = wdr.decrypt_all_with_wdr(timeout=10, progress=progress)
    assert result == out_dir
    assert progress.call_count >= 1
