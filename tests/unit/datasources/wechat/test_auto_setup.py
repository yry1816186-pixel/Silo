"""``silo.datasources.wechat.auto_setup`` 测试。

测试策略: 完全 mock 子进程 / discovery / key_extractor / secret_store / config,
不依赖真实微信、Windows 注册表、或 wx_key.dll。

覆盖:
- _find_weixin_exe: 注册表命中 / 默认路径命中 / 都没有返回 None
- _is_wechat_running: 进程在 / 进程不在 / 非 Windows / subprocess 异常
- _start_wechat: 成功 / Popen 异常
- _wait_wechat_ready: 进程立即稳定 / 进程出现后 8s / 进程消失重置 / 超时
- _check_existing_valid_key: config 有有效 key / config 有无效 key /
  keyring 有 key / 都没有 / 验证异常
- _extract_key_from_memory: wxkey 下载 + extract 成功 / extract 异常返回 None /
  wxkey 不可用跳过下载
- auto_setup_wechat: db_dir 不存在目录无 db 文件 /
  显式 db_dir 完整成功路径 /
  discovery 无账号失败 /
  discovery 多账号 wxid 匹配 /
  discovery 多账号 wxid 不匹配回退 /
  微信未运行无 exe 失败 /
  微信未运行启动失败 /
  微信未运行启动后超时失败 /
  已有 key 复用 /
  key 提取失败 /
  keyring 存储失败非致命仍成功
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import auto_setup as asetup
from silo.datasources.wechat.auto_setup import (
    SetupResult,
    _check_existing_valid_key,
    _extract_key_from_memory,
    _find_weixin_exe,
    _is_wechat_running,
    _start_wechat,
    _wait_wechat_ready,
    auto_setup_wechat,
)

PASSPHRASE = "a1b2c3d4" * 8  # 64 hex


# ---------------------------------------------------------------------------
# _find_weixin_exe
# ---------------------------------------------------------------------------


def _fake_completed(returncode: int = 0, stdout: str = "", stderr: str = "") -> MagicMock:
    r = MagicMock(spec=subprocess.CompletedProcess)
    r.returncode = returncode
    r.stdout = stdout
    r.stderr = stderr
    return r


@pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows 路径解析")
class TestFindWeixinExe:
    def test_registry_hit_returns_existing_exe(self, tmp_path: Path) -> None:
        exe_dir = tmp_path / "Weixin"
        exe_dir.mkdir()
        (exe_dir / "Weixin.exe").write_bytes(b"\x00")
        out = "    InstallPath    REG_SZ    " + str(exe_dir).replace("/", "\\") + "\n"
        with (
            patch.object(asetup.subprocess, "run", return_value=_fake_completed(0, out)),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            result = _find_weixin_exe()
        assert result is not None
        assert result.name == "Weixin.exe"

    def test_registry_no_match_and_no_default_paths_returns_none(self) -> None:
        # 注册表不命中, 默认路径也都不存在 (Path.exists 全部返回 False, 避免命中本机真实安装)
        with (
            patch.object(asetup.subprocess, "run", return_value=_fake_completed(0, "garbage")),
            patch.object(asetup.sys, "platform", "win32"),
            patch.object(asetup.os, "environ", {"LOCALAPPDATA": "X:/nonexistent"}),
            patch.object(asetup.Path, "exists", return_value=False),
        ):
            assert _find_weixin_exe() is None

    def test_registry_returncode_nonzero_falls_to_default_then_none(self) -> None:
        # 注册表失败 + 默认路径不存在 → None
        with (
            patch.object(asetup.subprocess, "run", return_value=_fake_completed(1, "")),
            patch.object(asetup.sys, "platform", "win32"),
            patch.object(asetup.os, "environ", {"LOCALAPPDATA": "X:/nonexistent"}),
            patch.object(asetup.Path, "exists", return_value=False),
        ):
            assert _find_weixin_exe() is None

    def test_registry_query_exception_returns_none(self) -> None:
        with (
            patch.object(asetup.subprocess, "run", side_effect=OSError("reg missing")),
            patch.object(asetup.sys, "platform", "win32"),
            patch.object(asetup.os, "environ", {"LOCALAPPDATA": "X:/nonexistent"}),
            patch.object(asetup.Path, "exists", return_value=False),
        ):
            assert _find_weixin_exe() is None

    def test_non_windows_returns_none(self) -> None:
        with patch.object(asetup.sys, "platform", "linux"):
            assert _find_weixin_exe() is None


# ---------------------------------------------------------------------------
# _is_wechat_running
# ---------------------------------------------------------------------------


class TestIsWechatRunning:
    def test_non_windows_returns_false(self) -> None:
        with patch.object(asetup.sys, "platform", "linux"):
            assert _is_wechat_running() is False

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_running_true(self) -> None:
        with (
            patch.object(
                asetup.subprocess, "run", return_value=_fake_completed(0, "Weixin.exe,123,Console")
            ),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _is_wechat_running() is True

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_running_false_no_match(self) -> None:
        with (
            patch.object(
                asetup.subprocess, "run", return_value=_fake_completed(0, "INFO: No tasks")
            ),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _is_wechat_running() is False

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_subprocess_exception_returns_false(self) -> None:
        with (
            patch.object(asetup.subprocess, "run", side_effect=OSError("boom")),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _is_wechat_running() is False


# ---------------------------------------------------------------------------
# _start_wechat
# ---------------------------------------------------------------------------


class TestStartWechat:
    def test_success_returns_true(self, tmp_path: Path) -> None:
        with patch.object(asetup.subprocess, "Popen", return_value=MagicMock()):
            assert _start_wechat(tmp_path / "Weixin.exe") is True

    def test_exception_returns_false(self, tmp_path: Path) -> None:
        with patch.object(asetup.subprocess, "Popen", side_effect=OSError("denied")):
            assert _start_wechat(tmp_path / "Weixin.exe") is False


# ---------------------------------------------------------------------------
# _wait_wechat_ready
# ---------------------------------------------------------------------------


class TestWaitWechatReady:
    """_wait_wechat_ready 的 while 循环每次迭代调 time.time() 2 次:
    (1) 循环条件 ``while time.time() < deadline``;
    (2) 若 running 且已 seen, 则 ``time.time() - seen_since >= 8``。
    首次见到进程时还会多调 1 次 (赋 seen_since)。用计数器模拟, 避免 StopIteration。
    """

    @staticmethod
    def _make_time(seq: list[float]) -> MagicMock:
        """从给定序列依次返回, 耗尽后恒返回最后一项 (防 StopIteration)。"""
        counter = {"i": 0}

        def _t() -> float:
            i = counter["i"]
            counter["i"] = min(i + 1, len(seq) - 1)
            return seq[i]

        m = MagicMock()
        m.side_effect = _t
        return m

    def test_immediately_stable_returns_true(self) -> None:
        # call#1 deadline=0+60; loop1 cond t=0<60; running=True not seen → seen_since=0;
        # loop2 cond t=9<60; running=True seen → 9-0>=8 → return True
        times = [0.0, 0.0, 0.0, 9.0, 9.0]
        with (
            patch.object(asetup.time, "time", self._make_time(times)),
            patch.object(asetup.time, "sleep", return_value=None),
            patch.object(asetup, "_is_wechat_running", return_value=True),
        ):
            assert _wait_wechat_ready(timeout=60) is True

    def test_timeout_seen_returns_true(self) -> None:
        # loop1 cond t=0<60 running True not seen → seen_since=0;
        # loop2 cond t=5<60 running True seen 5-0=5<8 (not ready) → sleep;
        # loop3 cond t=61>=60 exit → return seen=True
        times = [0.0, 0.0, 0.0, 5.0, 5.0, 61.0]
        with (
            patch.object(asetup.time, "time", self._make_time(times)),
            patch.object(asetup.time, "sleep", return_value=None),
            patch.object(asetup, "_is_wechat_running", return_value=True),
        ):
            assert _wait_wechat_ready(timeout=60) is True

    def test_process_disappears_resets_seen(self) -> None:
        # loop1 cond t=0 running True not seen → seen=True seen_since=0;
        # loop2 cond t=5 running False → seen reset False;
        # loop3 cond t=70>=60 exit → return seen(False)
        times = [0.0, 0.0, 0.0, 5.0, 70.0]
        running_seq = iter([True, False, False])

        def _running() -> bool:
            return next(running_seq)

        with (
            patch.object(asetup.time, "time", self._make_time(times)),
            patch.object(asetup.time, "sleep", return_value=None),
            patch.object(asetup, "_is_wechat_running", side_effect=_running),
        ):
            assert _wait_wechat_ready(timeout=60) is False

    def test_never_seen_timeout_returns_false(self) -> None:
        # loop1 cond t=0 running False → sleep; loop2 cond t=61>=60 exit → return seen(False)
        times = [0.0, 0.0, 61.0]
        with (
            patch.object(asetup.time, "time", self._make_time(times)),
            patch.object(asetup.time, "sleep", return_value=None),
            patch.object(asetup, "_is_wechat_running", return_value=False),
        ):
            assert _wait_wechat_ready(timeout=60) is False


# ---------------------------------------------------------------------------
# _check_existing_valid_key
# ---------------------------------------------------------------------------


def _make_settings_with_passphrase(passphrase: str | None) -> MagicMock:
    settings = MagicMock()
    entry = MagicMock()
    entry.backend = "wechat"
    entry.passphrase_hex = passphrase
    settings.datasources = [entry]
    return settings


class TestCheckExistingValidKey:
    def test_no_existing_key_returns_none(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase("")
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _check_existing_valid_key(str(tmp_path), "x.db") is None

    def test_config_has_valid_key_returns_it(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase(PASSPHRASE)
        verify_result = MagicMock()
        verify_result.verified = 2
        verify_result.total = 2
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.datasources.wechat.key_provider.verify_passphrase_against_dbs") as vf,
        ):
            vf.return_value = (verify_result, None)
            vf.parse_passphrase = lambda x: x  # type: ignore[attr-defined]
            with patch(
                "silo.datasources.wechat.key_provider.parse_passphrase", return_value=PASSPHRASE
            ):
                result = _check_existing_valid_key(str(tmp_path), "x.db")
        assert result == PASSPHRASE

    def test_config_has_invalid_key_returns_none(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase(PASSPHRASE)
        verify_result = MagicMock()
        verify_result.verified = 0
        verify_result.total = 2
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch(
                "silo.datasources.wechat.key_provider.verify_passphrase_against_dbs",
                return_value=(verify_result, None),
            ),
            patch("silo.datasources.wechat.key_provider.parse_passphrase", return_value=PASSPHRASE),
        ):
            assert _check_existing_valid_key(str(tmp_path), "x.db") is None

    def test_keyring_has_key_when_config_empty(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase("")
        verify_result = MagicMock()
        verify_result.verified = 1
        verify_result.total = 1
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.platform.secret_store.load_wechat_passphrase", return_value=PASSPHRASE),
            patch(
                "silo.datasources.wechat.key_provider.verify_passphrase_against_dbs",
                return_value=(verify_result, None),
            ),
            patch("silo.datasources.wechat.key_provider.parse_passphrase", return_value=PASSPHRASE),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _check_existing_valid_key(str(tmp_path), "x.db") == PASSPHRASE

    def test_keyring_exception_returns_none(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase("")
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch(
                "silo.platform.secret_store.load_wechat_passphrase",
                side_effect=RuntimeError("no keyring"),
            ),
            patch.object(asetup.sys, "platform", "win32"),
        ):
            assert _check_existing_valid_key(str(tmp_path), "x.db") is None

    def test_verify_exception_returns_none(self, tmp_path: Path) -> None:
        settings = _make_settings_with_passphrase(PASSPHRASE)
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.datasources.wechat.key_provider.parse_passphrase", return_value=PASSPHRASE),
            patch(
                "silo.datasources.wechat.key_provider.verify_passphrase_against_dbs",
                side_effect=RuntimeError("db corrupt"),
            ),
        ):
            assert _check_existing_valid_key(str(tmp_path), "x.db") is None


# ---------------------------------------------------------------------------
# _extract_key_from_memory
# ---------------------------------------------------------------------------


class TestExtractKeyFromMemory:
    def test_downloads_wxkey_then_extracts(self) -> None:
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wxkey_backend.download_wxkey") as dl,
            patch("silo.datasources.wechat.key_extractor.extract_key", return_value=PASSPHRASE),
        ):
            result = _extract_key_from_memory("x.db")
        assert result == PASSPHRASE
        dl.assert_called_once()

    def test_skips_download_when_available(self) -> None:
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=True),
            patch("silo.datasources.wechat.wxkey_backend.download_wxkey") as dl,
            patch("silo.datasources.wechat.key_extractor.extract_key", return_value=PASSPHRASE),
        ):
            result = _extract_key_from_memory("x.db")
        assert result == PASSPHRASE
        dl.assert_not_called()

    def test_download_failure_falls_through_to_extract(self) -> None:
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch(
                "silo.datasources.wechat.wxkey_backend.download_wxkey",
                side_effect=RuntimeError("net"),
            ),
            patch("silo.datasources.wechat.key_extractor.extract_key", return_value=PASSPHRASE),
        ):
            assert _extract_key_from_memory("x.db") == PASSPHRASE

    def test_extract_exception_returns_none(self) -> None:
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=True),
            patch(
                "silo.datasources.wechat.key_extractor.extract_key",
                side_effect=RuntimeError("boom"),
            ),
        ):
            assert _extract_key_from_memory("x.db") is None

    def test_extract_returns_none_propagates(self) -> None:
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=True),
            patch("silo.datasources.wechat.key_extractor.extract_key", return_value=None),
        ):
            assert _extract_key_from_memory("x.db") is None

    def test_progress_called_during_download(self) -> None:
        progress = MagicMock()
        with (
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wxkey_backend.download_wxkey"),
            patch("silo.datasources.wechat.key_extractor.extract_key", return_value=PASSPHRASE),
        ):
            _extract_key_from_memory("x.db", progress=progress)
        progress.assert_any_call("首次运行: 正在下载 wx_key.dll (密钥提取工具)...")


# ---------------------------------------------------------------------------
# auto_setup_wechat — 失败分支
# ---------------------------------------------------------------------------


def _make_account(wxid: str, db_dir: Path, last_modified: float = 1000.0) -> MagicMock:
    acc = MagicMock()
    acc.wxid = wxid
    acc.db_storage_dir = db_dir
    acc.last_modified = last_modified
    return acc


class TestAutoSetupWechatFailures:
    def test_explicit_db_dir_with_no_db_files_fails(self, tmp_path: Path) -> None:
        empty = tmp_path / "empty"
        empty.mkdir()
        result = auto_setup_wechat(db_dir=str(empty))
        assert result.ok is False
        assert "没有 .db 文件" in result.error
        assert result.elapsed_seconds >= 0.0

    def test_db_dir_is_file_not_dir_no_db_files(self, tmp_path: Path) -> None:
        f = tmp_path / "notdir"
        f.write_text("x")
        result = auto_setup_wechat(db_dir=str(f))
        assert result.ok is False
        assert "没有 .db 文件" in result.error

    def test_discovery_no_account_fails(self, tmp_path: Path) -> None:
        inst = MagicMock()
        inst.primary_account = None
        with patch("silo.datasources.wechat.discovery.discover", return_value=inst):
            result = auto_setup_wechat()
        assert result.ok is False
        assert "未找到微信数据目录" in result.error

    def test_wechat_not_running_no_exe_fails(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=False),
            patch.object(asetup, "_find_weixin_exe", return_value=None),
        ):
            result = auto_setup_wechat()
        assert result.ok is False
        assert "Weixin.exe" in result.error

    def test_wechat_not_running_start_fails(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        exe = tmp_path / "Weixin.exe"
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=False),
            patch.object(asetup, "_find_weixin_exe", return_value=exe),
            patch.object(asetup, "_start_wechat", return_value=False),
        ):
            result = auto_setup_wechat()
        assert result.ok is False
        assert result.error == "启动微信失败"

    def test_wechat_not_running_wait_timeout_fails(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        exe = tmp_path / "Weixin.exe"
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=False),
            patch.object(asetup, "_find_weixin_exe", return_value=exe),
            patch.object(asetup, "_start_wechat", return_value=True),
            patch.object(asetup, "_wait_wechat_ready", return_value=False),
        ):
            result = auto_setup_wechat(timeout=10)
        assert result.ok is False
        assert "未在超时内就绪" in result.error
        assert result.wechat_started is True

    def test_key_extraction_fails(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=None),
            patch.object(asetup, "_extract_key_from_memory", return_value=None),
        ):
            result = auto_setup_wechat()
        assert result.ok is False
        assert "密钥提取失败" in result.error


# ---------------------------------------------------------------------------
# auto_setup_wechat — 成功路径
# ---------------------------------------------------------------------------


class TestAutoSetupWechatSuccess:
    def test_full_success_with_existing_key(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat()
        assert result.ok is True
        assert result.key_hex == PASSPHRASE
        assert result.wxid == "wxid_1"
        assert "提取密钥" in result.steps_completed
        assert result.elapsed_seconds >= 0.0

    def test_success_keyring_storage_fails_non_fatal(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "msg.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=None),
            patch.object(asetup, "_extract_key_from_memory", return_value=PASSPHRASE),
            patch(
                "silo.platform.secret_store.store_wechat_passphrase",
                side_effect=RuntimeError("no keyring"),
            ),
        ):
            result = auto_setup_wechat()
        assert result.ok is True
        assert result.key_hex == PASSPHRASE

    def test_success_with_explicit_db_dir_skips_discovery(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        with (
            patch("silo.datasources.wechat.discovery.discover") as dsc,
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(db_dir=str(db_dir))
        assert result.ok is True
        assert result.db_dir == str(db_dir)
        dsc.assert_not_called()

    def test_success_starts_wechat_when_not_running(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        exe = tmp_path / "Weixin.exe"
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=False),
            patch.object(asetup, "_find_weixin_exe", return_value=exe),
            patch.object(asetup, "_start_wechat", return_value=True),
            patch.object(asetup, "_wait_wechat_ready", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(timeout=5)
        assert result.ok is True
        assert result.wechat_started is True
        assert "微信就绪" in result.steps_completed


# ---------------------------------------------------------------------------
# auto_setup_wechat — 多账号选择
# ---------------------------------------------------------------------------


class TestAutoSetupWechatMultiAccount:
    def test_multi_account_wxid_match_selects_it(self, tmp_path: Path) -> None:
        db1 = tmp_path / "db1"
        db1.mkdir()
        (db1 / "contact.db").write_bytes(b"\x00")
        db2 = tmp_path / "db2"
        db2.mkdir()
        (db2 / "contact.db").write_bytes(b"\x00")
        # primary 是 wxid_1 (last_modified 更大)
        acc1 = _make_account("wxid_1", db1, last_modified=2000.0)
        acc2 = _make_account("wxid_2", db2, last_modified=1000.0)
        inst = MagicMock()
        inst.primary_account = acc1
        inst.accounts = [acc1, acc2]
        captured: dict[str, str] = {}

        def fake_check(db_dir: str, verify_db: str, *, progress=None) -> str | None:
            captured["db_dir"] = db_dir
            return PASSPHRASE

        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", side_effect=fake_check),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(wxid="wxid_2")
        assert result.ok is True
        assert result.wxid == "wxid_2"
        assert captured["db_dir"] == str(db2)

    def test_multi_account_wxid_not_found_uses_primary(self, tmp_path: Path) -> None:
        db1 = tmp_path / "db1"
        db1.mkdir()
        (db1 / "contact.db").write_bytes(b"\x00")
        db2 = tmp_path / "db2"
        db2.mkdir()
        (db2 / "contact.db").write_bytes(b"\x00")
        acc1 = _make_account("wxid_1", db1, last_modified=2000.0)
        acc2 = _make_account("wxid_2", db2, last_modified=1000.0)
        inst = MagicMock()
        inst.primary_account = acc1
        inst.accounts = [acc1, acc2]
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(wxid="nonexistent")
        assert result.ok is True
        assert result.wxid == "wxid_1"

    def test_multi_account_no_wxid_logs_info_uses_primary(self, tmp_path: Path) -> None:
        db1 = tmp_path / "db1"
        db1.mkdir()
        (db1 / "contact.db").write_bytes(b"\x00")
        db2 = tmp_path / "db2"
        db2.mkdir()
        (db2 / "contact.db").write_bytes(b"\x00")
        acc1 = _make_account("wxid_1", db1, last_modified=2000.0)
        acc2 = _make_account("wxid_2", db2, last_modified=1000.0)
        inst = MagicMock()
        inst.primary_account = acc1
        inst.accounts = [acc1, acc2]
        progress_msgs: list[str] = []
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(progress=progress_msgs.append)
        assert result.ok is True
        assert result.wxid == "wxid_1"
        assert any("个微信账号" in m for m in progress_msgs)


# ---------------------------------------------------------------------------
# progress callback + SetupResult
# ---------------------------------------------------------------------------


class TestProgressCallback:
    def test_progress_called_throughout(self, tmp_path: Path) -> None:
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]
        msgs: list[str] = []
        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            auto_setup_wechat(progress=msgs.append)
        assert any("数据目录" in m for m in msgs)
        assert any("微信已就绪" in m for m in msgs)
        assert any("自动配置完成" in m for m in msgs)


class TestSetupResult:
    def test_defaults(self) -> None:
        r = SetupResult()
        assert r.ok is False
        assert r.key_hex == ""
        assert r.steps_completed == []
        assert r.elapsed_seconds == 0.0
        assert r.wechat_started is False

    def test_progress_callback_exception_is_swallowed(self, tmp_path: Path) -> None:
        # progress 抛异常不应影响主流程
        db_dir = tmp_path / "db"
        db_dir.mkdir()
        (db_dir / "contact.db").write_bytes(b"\x00")
        acc = _make_account("wxid_1", db_dir)
        inst = MagicMock()
        inst.primary_account = acc
        inst.accounts = [acc]

        def bad_progress(msg: str) -> None:
            raise RuntimeError("progress broke")

        with (
            patch("silo.datasources.wechat.discovery.discover", return_value=inst),
            patch.object(asetup, "_is_wechat_running", return_value=True),
            patch.object(asetup, "_check_existing_valid_key", return_value=PASSPHRASE),
            patch("silo.platform.secret_store.store_wechat_passphrase", return_value=True),
        ):
            result = auto_setup_wechat(progress=bad_progress)
        assert result.ok is True
