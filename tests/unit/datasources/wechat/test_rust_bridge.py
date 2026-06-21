"""``silo.datasources.wechat.rust_bridge`` 测试。

测试策略: 完全 mock subprocess / binary_manager / wdr_backend / db_decryptor,
不依赖真实 Rust 后端二进制或微信 db。

覆盖:
- ensure_backend: 后端已存在 / 需下载 / 下载失败
- decrypt_databases: wdr 成功 / wdr 失败降级 Python / wdr 异常降级 /
  Python 成功 / Python 全失败且后端未安装 / 输入不存在 /
  Rust 后端 subprocess 成功 / 超时 / OSError / 部分表失败 /
  JSON 解析失败启发式 / incremental=False
- backend_health: 健康 / 不健康 / wdr 可用 / find_wdr 异常容错
- _parse_backend_output: 正常 JSON / 无效 JSON 启发式 / 缺失字段 /
  部分错误 / 非 OK stderr 回退 / errors 截断
- DecryptResult.error_summary 属性全分支
- backend_version 委托
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import rust_bridge as rb
from silo.datasources.wechat.rust_bridge import (
    BackendError,
    BackendNotInstalledError,
    DecryptResult,
    _parse_backend_output,
    backend_health,
    backend_version,
    decrypt_databases,
    ensure_backend,
)

PASSPHRASE = "a1b2c3d4" * 8  # 64 hex


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _make_stats(
    *,
    total: int = 0,
    decrypted: int = 0,
    failed: int = 0,
    errors: list[str] | None = None,
) -> MagicMock:
    """构造一个模拟的 DecryptStats 对象。"""
    m = MagicMock()
    m.total = total
    m.decrypted = decrypted
    m.failed = failed
    m.errors = errors or []
    return m


def _make_completed_process(
    *,
    stdout: str = "",
    stderr: str = "",
    returncode: int = 0,
) -> MagicMock:
    """构造一个模拟的 subprocess.CompletedProcess。"""
    m = MagicMock()
    m.stdout = stdout
    m.stderr = stderr
    m.returncode = returncode
    return m


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_constants() -> None:
    """关键常量值合理。"""
    assert rb.DECRYPT_TIMEOUT == 600


# ---------------------------------------------------------------------------
# ensure_backend
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_ensure_backend_already_installed(tmp_path: Path) -> None:
    """后端已安装时直接返回路径, 不触发下载。"""
    fake_path = tmp_path / "silo-backend.exe"
    fake_path.write_bytes(b"fake")

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "rust_backend_path", return_value=fake_path),
        patch.object(
            rb.binary_manager, "download_backend", side_effect=AssertionError("不该下载")
        ) as dl,
    ):
        result = ensure_backend()

    assert result == fake_path
    dl.assert_not_called()


@pytest.mark.unit
def test_ensure_backend_download_success(tmp_path: Path) -> None:
    """后端未安装时触发下载, 下载成功返回路径。"""
    fake_path = tmp_path / "silo-backend.exe"

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
        patch.object(rb.binary_manager, "download_backend", return_value=fake_path),
    ):
        result = ensure_backend()

    assert result == fake_path


@pytest.mark.unit
def test_ensure_backend_download_failure() -> None:
    """下载失败 (RuntimeError) 时抛 BackendNotInstalledError。"""
    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
        patch.object(rb.binary_manager, "download_backend", side_effect=RuntimeError("网络错误")),
    ):
        with pytest.raises(BackendNotInstalledError, match="Rust 后端下载失败"):
            ensure_backend()


# ---------------------------------------------------------------------------
# decrypt_databases — wdr 路径
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_decrypt_databases_wdr_success(tmp_path: Path) -> None:
    """wdr 可用且解密成功时返回 ok=True。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=True),
        patch("silo.datasources.wechat.wdr_backend.decrypt_with_wdr", return_value=True),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.output_dir == str(output_dir)
    assert result.decrypted_count == 1
    assert result.failed_count == 0
    assert output_dir.exists()


@pytest.mark.unit
def test_decrypt_databases_wdr_fails_python_succeeds(tmp_path: Path) -> None:
    """wdr 解密失败时降级到纯 Python, Python 成功。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"

    stats = _make_stats(total=3, decrypted=3, failed=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=True),
        patch("silo.datasources.wechat.wdr_backend.decrypt_with_wdr", return_value=False),
        patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir", return_value=stats),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.decrypted_count == 3
    assert result.failed_count == 0


@pytest.mark.unit
def test_decrypt_databases_wdr_exception_falls_through(tmp_path: Path) -> None:
    """wdr 检测抛异常时降级到纯 Python (容错)。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"

    stats = _make_stats(total=2, decrypted=2, failed=0)

    with (
        patch(
            "silo.datasources.wechat.wdr_backend.is_wdr_available",
            side_effect=RuntimeError("wdr 检测异常"),
        ),
        patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir", return_value=stats),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.decrypted_count == 2


# ---------------------------------------------------------------------------
# decrypt_databases — 纯 Python 路径
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_decrypt_databases_python_success(tmp_path: Path) -> None:
    """wdr 不可用, 纯 Python 解密成功 (含部分失败)。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"

    stats = _make_stats(total=5, decrypted=4, failed=1, errors=["one db corrupt"])

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir", return_value=stats),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.decrypted_count == 4
    assert result.failed_count == 1
    assert result.errors == ["one db corrupt"]


@pytest.mark.unit
def test_decrypt_databases_python_all_fail(tmp_path: Path) -> None:
    """纯 Python 全部失败 (total>0, decrypted=0) → ok=False, 返回 Python 错误。

    此分支提前返回, 不会走到 Rust 后端检测 (即使后端未安装)。
    """
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"

    stats = _make_stats(total=3, decrypted=0, failed=3, errors=["密钥错误"])

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir", return_value=stats),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is False
    assert result.decrypted_count == 0
    assert result.failed_count == 3
    assert result.errors == ["密钥错误"]


@pytest.mark.unit
def test_decrypt_databases_input_not_exist_no_backend(tmp_path: Path) -> None:
    """db_dir 不存在: 纯 Python 找不到 db (total=0), 后端也未安装 → ok=False。"""
    db_dir = tmp_path / "nonexistent"
    output_dir = tmp_path / "out"

    stats = _make_stats(total=0, decrypted=0, failed=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir", return_value=stats),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is False
    assert result.errors is not None
    assert "Rust 后端未安装" in result.errors[0]


# ---------------------------------------------------------------------------
# decrypt_databases — Rust 后端 subprocess 路径
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_decrypt_databases_rust_backend_success(tmp_path: Path) -> None:
    """纯 Python 异常, 降级到 Rust 后端 subprocess, 返回成功 JSON。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    stdout = json.dumps({"decrypted": 5, "failed": 0, "errors": []})
    cp = _make_completed_process(stdout=stdout, stderr="", returncode=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 解密异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(rb.subprocess, "run", return_value=cp) as run_mock,
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.decrypted_count == 5
    assert result.failed_count == 0
    # 安全: passphrase 通过 stdin 传递, 不出现在 argv
    call = run_mock.call_args
    assert call.kwargs["input"] == PASSPHRASE + "\n"
    cmd = call.args[0]
    assert "--passphrase-stdin" in cmd
    assert PASSPHRASE not in cmd


@pytest.mark.unit
def test_decrypt_databases_rust_backend_no_incremental(tmp_path: Path) -> None:
    """incremental=False 时命令不含 --incremental。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    cp = _make_completed_process(stdout='{"decrypted": 1, "failed": 0}', returncode=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(rb.subprocess, "run", return_value=cp) as run_mock,
    ):
        decrypt_databases(db_dir, PASSPHRASE, output_dir, incremental=False)

    cmd = run_mock.call_args.args[0]
    assert "--incremental" not in cmd


@pytest.mark.unit
def test_decrypt_databases_rust_backend_timeout(tmp_path: Path) -> None:
    """Rust 后端 subprocess 超时 → ok=False, 含超时信息。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(
            rb.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(cmd=["fake"], timeout=5),
        ),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir, timeout=5)

    assert result.ok is False
    assert result.errors is not None
    assert "超时" in result.errors[0]


@pytest.mark.unit
def test_decrypt_databases_rust_backend_oserror(tmp_path: Path) -> None:
    """Rust 后端 subprocess OSError → 抛 BackendError。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(rb.subprocess, "run", side_effect=OSError("权限不足")),
    ):
        with pytest.raises(BackendError, match="执行后端失败"):
            decrypt_databases(db_dir, PASSPHRASE, output_dir)


@pytest.mark.unit
def test_decrypt_databases_rust_backend_partial_failure(tmp_path: Path) -> None:
    """Rust 后端返回部分表失败 (returncode=0 但 failed>0)。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    stdout = json.dumps(
        {"decrypted": 3, "failed": 2, "errors": ["msg_0.db 解密失败", "msg_1.db 解密失败"]}
    )
    cp = _make_completed_process(stdout=stdout, stderr="", returncode=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(rb.subprocess, "run", return_value=cp),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True  # returncode=0
    assert result.decrypted_count == 3
    assert result.failed_count == 2
    assert result.errors is not None
    assert len(result.errors) == 2


@pytest.mark.unit
def test_decrypt_databases_rust_backend_json_parse_fail(tmp_path: Path) -> None:
    """Rust 后端输出非 JSON (老版本二进制), 启发式解析 OK/FAIL 行。"""
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    output_dir = tmp_path / "out"
    backend_path = tmp_path / "silo-backend.exe"
    backend_path.write_bytes(b"fake")

    stdout = "OK: msg_0.db\nOK!: msg_1.db\nFAIL: msg_2.db\nERROR: corrupt"
    cp = _make_completed_process(stdout=stdout, stderr="", returncode=0)

    with (
        patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
        patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
            side_effect=RuntimeError("Python 异常"),
        ),
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(rb, "ensure_backend", return_value=backend_path),
        patch.object(rb.subprocess, "run", return_value=cp),
    ):
        result = decrypt_databases(db_dir, PASSPHRASE, output_dir)

    assert result.ok is True
    assert result.decrypted_count == 2  # 2 个 OK
    assert result.failed_count == 2  # 1 个 FAIL + 1 个 ERROR
    assert result.errors is not None
    assert len(result.errors) == 2


# ---------------------------------------------------------------------------
# _parse_backend_output
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_parse_backend_output_valid_json() -> None:
    """正常 JSON 输出, returncode=0。"""
    stdout = json.dumps({"decrypted": 5, "failed": 1, "errors": ["err1"]})
    result = _parse_backend_output(stdout, "", returncode=0, output_dir="out")

    assert result.ok is True
    assert result.decrypted_count == 5
    assert result.failed_count == 1
    assert result.errors == ["err1"]
    assert result.stdout == stdout


@pytest.mark.unit
def test_parse_backend_output_invalid_json_heuristic() -> None:
    """非 JSON 输出, 启发式解析 OK/FAIL 行。"""
    stdout = "OK: a.db\nOK!: b.db\nFAIL: c.db\nERROR: d.db"
    result = _parse_backend_output(stdout, "", returncode=0, output_dir="out")

    assert result.ok is True
    assert result.decrypted_count == 2
    assert result.failed_count == 2
    assert len(result.errors) == 2


@pytest.mark.unit
def test_parse_backend_output_missing_fields() -> None:
    """JSON 缺失 decrypted/failed 字段时默认为 0。"""
    stdout = json.dumps({"message": "done"})
    result = _parse_backend_output(stdout, "", returncode=0, output_dir="out")

    assert result.ok is True
    assert result.decrypted_count == 0
    assert result.failed_count == 0
    assert result.errors is None


@pytest.mark.unit
def test_parse_backend_output_non_ok_stderr_fallback() -> None:
    """returncode != 0 且无 JSON 输出时, 从 stderr 提取错误。"""
    stderr = "line1\nline2\nline3"
    result = _parse_backend_output("", stderr, returncode=1, output_dir="out")

    assert result.ok is False
    assert result.errors is not None
    assert "line1" in result.errors
    assert "line2" in result.errors
    assert "line3" in result.errors


@pytest.mark.unit
def test_parse_backend_output_non_ok_json_with_errors() -> None:
    """returncode != 0 但有 JSON 输出, errors 字段被解析。"""
    stdout = json.dumps({"decrypted": 0, "failed": 3, "errors": ["e1", "e2"]})
    result = _parse_backend_output(stdout, "some stderr", returncode=1, output_dir="out")

    assert result.ok is False
    assert result.failed_count == 3
    assert result.errors == ["e1", "e2"]


@pytest.mark.unit
def test_parse_backend_output_errors_truncated_to_20() -> None:
    """errors 列表超过 20 条时只取前 20。"""
    errors = [f"err_{i}" for i in range(30)]
    stdout = json.dumps({"decrypted": 0, "failed": 30, "errors": errors})
    result = _parse_backend_output(stdout, "", returncode=1, output_dir="out")

    assert len(result.errors) == 20


# ---------------------------------------------------------------------------
# backend_health / backend_version
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_backend_health_installed(tmp_path: Path) -> None:
    """后端已安装时健康检查返回完整信息。"""
    fake_path = tmp_path / "silo-backend.exe"
    fake_path.write_bytes(b"fake")

    mock_platform = MagicMock()
    mock_platform.key = "windows-x86_64"

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=True),
        patch.object(
            rb.binary_manager, "get_installed_version", return_value="silo-backend v0.3.0"
        ),
        patch.object(rb, "rust_backend_path", return_value=fake_path),
        patch.object(rb.binary_manager, "detect_platform", return_value=mock_platform),
        patch("silo.datasources.wechat.wdr_backend.find_wdr", return_value=None),
    ):
        health = backend_health()

    assert health["installed"] is True
    assert health["version"] == "silo-backend v0.3.0"
    assert health["path"] == str(fake_path)
    assert health["platform"] == "windows-x86_64"
    assert health["pinned_version"] == rb.binary_manager.PINNED_VERSION
    assert health["wdr_available"] is False
    assert health["wdr_path"] is None


@pytest.mark.unit
def test_backend_health_not_installed() -> None:
    """后端未安装时健康检查返回 installed=False。"""
    mock_platform = MagicMock()
    mock_platform.key = "linux-x86_64"

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
        patch.object(rb.binary_manager, "detect_platform", return_value=mock_platform),
        patch("silo.datasources.wechat.wdr_backend.find_wdr", return_value=None),
    ):
        health = backend_health()

    assert health["installed"] is False
    assert health["version"] is None
    assert health["path"] is None
    assert health["wdr_available"] is False


@pytest.mark.unit
def test_backend_health_wdr_available(tmp_path: Path) -> None:
    """wdr 可用时健康检查返回 wdr_available=True。"""
    wdr_path = tmp_path / "wechat-dump-rs.exe"
    wdr_path.write_bytes(b"fake")

    mock_platform = MagicMock()
    mock_platform.key = "windows-x86_64"

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
        patch.object(rb.binary_manager, "detect_platform", return_value=mock_platform),
        patch("silo.datasources.wechat.wdr_backend.find_wdr", return_value=wdr_path),
    ):
        health = backend_health()

    assert health["wdr_available"] is True
    assert health["wdr_path"] == str(wdr_path)


@pytest.mark.unit
def test_backend_health_find_wdr_exception() -> None:
    """find_wdr 抛异常时 wdr_available=False (容错, 模拟超时/异常场景)。"""
    mock_platform = MagicMock()
    mock_platform.key = "windows-x86_64"

    with (
        patch.object(rb.binary_manager, "is_backend_installed", return_value=False),
        patch.object(rb.binary_manager, "detect_platform", return_value=mock_platform),
        patch("silo.datasources.wechat.wdr_backend.find_wdr", side_effect=RuntimeError("boom")),
    ):
        health = backend_health()

    assert health["wdr_available"] is False
    assert health["wdr_path"] is None


@pytest.mark.unit
def test_backend_version() -> None:
    """backend_version 委托给 binary_manager.get_installed_version。"""
    with patch.object(rb.binary_manager, "get_installed_version", return_value="v1.2.3"):
        assert backend_version() == "v1.2.3"


# ---------------------------------------------------------------------------
# DecryptResult.error_summary
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_error_summary_ok_returns_empty() -> None:
    """ok=True 时 error_summary 为空字符串。"""
    r = DecryptResult(ok=True)
    assert r.error_summary == ""


@pytest.mark.unit
def test_error_summary_stderr_takes_priority() -> None:
    """ok=False 且有 stderr 时返回 stderr 第一行。"""
    r = DecryptResult(ok=False, stderr="first line\nsecond line")
    assert r.error_summary == "first line"


@pytest.mark.unit
def test_error_summary_errors_when_no_stderr() -> None:
    """ok=False 无 stderr 有 errors 时返回 errors[0]。"""
    r = DecryptResult(ok=False, errors=["my error", "second"])
    assert r.error_summary == "my error"


@pytest.mark.unit
def test_error_summary_unknown_when_nothing() -> None:
    """ok=False 无 stderr 无 errors 时返回 '未知错误'。"""
    r = DecryptResult(ok=False)
    assert r.error_summary == "未知错误"


@pytest.mark.unit
def test_error_summary_truncates_to_200() -> None:
    """error_summary 截断到 200 字符。"""
    long_err = "x" * 300
    r = DecryptResult(ok=False, stderr=long_err)
    assert len(r.error_summary) == 200
