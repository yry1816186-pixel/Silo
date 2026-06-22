"""覆盖率补充测试 (platform 模块纯逻辑 + 跨平台分支)。

覆盖 paths / secret_store / autostart / single_instance / crash_reporter /
notifications / companion / updater 的纯逻辑与 mock-able 分支。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# paths.py — _os_app_data_dir 跨平台分支 + _restrict_permissions + live_path
# ---------------------------------------------------------------------------


class TestOsAppDataDir:
    def test_windows_with_appdata(self, monkeypatch, tmp_path) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "win32")
        monkeypatch.setenv("APPDATA", str(tmp_path))
        result = paths._os_app_data_dir()
        assert result == tmp_path / "silo"

    def test_windows_no_appdata_fallback(self, monkeypatch, tmp_path) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "win32")
        monkeypatch.delenv("APPDATA", raising=False)
        result = paths._os_app_data_dir()
        assert "silo" in str(result)

    def test_macos(self, monkeypatch) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "darwin")
        result = paths._os_app_data_dir()
        assert "Library" in str(result)
        assert "silo" in str(result)

    def test_linux_with_xdg(self, monkeypatch, tmp_path) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "linux")
        monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
        result = paths._os_app_data_dir()
        assert result == tmp_path / "silo"

    def test_linux_no_xdg(self, monkeypatch) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "linux")
        monkeypatch.delenv("XDG_DATA_HOME", raising=False)
        result = paths._os_app_data_dir()
        assert ".local" in str(result)


class TestRestrictPermissions:
    def test_posix_chmod(self, monkeypatch, tmp_path) -> None:
        from silo.platform import paths

        d = tmp_path / "secret"
        d.mkdir()
        monkeypatch.setattr(paths.sys, "platform", "linux")
        paths._restrict_permissions(d)  # 不抛

    def test_oserror_swallowed(self, monkeypatch, tmp_path) -> None:
        from silo.platform import paths

        d = tmp_path / "x"
        monkeypatch.setattr(paths.sys, "platform", "linux")
        monkeypatch.setattr(Path, "chmod", MagicMock(side_effect=OSError("denied")))
        paths._restrict_permissions(d)  # 不抛


class TestRustBackendPath:
    def test_windows_exe(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "win32")
        result = paths.rust_backend_path()
        assert result.name == "silo-backend.exe"

    def test_macos_no_ext(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "darwin")
        result = paths.rust_backend_path()
        assert result.name == "silo-backend"

    def test_linux_no_ext(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import paths

        monkeypatch.setattr(paths.sys, "platform", "linux")
        result = paths.rust_backend_path()
        assert result.name == "silo-backend"


class TestLivePathDelegation:
    def test_live_path_returns_none_when_same_module(self) -> None:
        from silo.platform import paths

        # _live_module 返回 None 或自身时, _live_path 返回 None
        assert paths._live_path("app_data_dir") is None or isinstance(
            paths._live_path("app_data_dir"), Path
        )

    def test_reset_live_path_cache_returns_bool(self) -> None:
        from silo.platform import paths

        result = paths._reset_live_path_cache()
        assert isinstance(result, bool)


class TestSecretsDir:
    def test_secrets_dir_created(self, tmp_data_dir) -> None:
        from silo.platform import paths

        s = paths.secrets_dir()
        assert s.exists()
        assert s.name == "secrets"


# ---------------------------------------------------------------------------
# secret_store.py — keyring 不可用降级 + 各 key 类型
# ---------------------------------------------------------------------------


class TestSecretStoreDegraded:
    def test_store_wechat_passphrase_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.store_wechat_passphrase("/db/dir", "abc123") is False

    def test_load_wechat_passphrase_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.load_wechat_passphrase("/db") is None

    def test_delete_wechat_passphrase_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.delete_wechat_passphrase("/db") is False

    def test_store_llm_api_key_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.store_llm_api_key("deepseek", "sk-xxx") is False

    def test_load_llm_api_key_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.load_llm_api_key("deepseek") is None

    def test_delete_llm_api_key_no_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", False)
        assert secret_store.delete_llm_api_key("deepseek") is False


class TestSecretStoreKeyringAvailable:
    def test_store_load_wechat_with_mock_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        store: dict = {}
        mock_kr = MagicMock()
        mock_kr.set_password = lambda s, u, pw: store.__setitem__((s, u), pw)
        mock_kr.get_password = lambda s, u: store.get((s, u))
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)

        assert secret_store.store_wechat_passphrase("/db", "pass123") is True
        assert secret_store.load_wechat_passphrase("/db") == "pass123"

    def test_delete_wechat_with_mock_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        store = {("silo-assistant", secret_store._key_for_wechat("/db")): "old"}
        mock_kr = MagicMock()
        mock_kr.get_password = lambda s, u: store.get((s, u))
        mock_kr.delete_password = lambda s, u: store.pop((s, u), None)
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)

        assert secret_store.delete_wechat_passphrase("/db") is True

    def test_store_load_llm_api_with_mock_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        store: dict = {}
        mock_kr = MagicMock()
        mock_kr.set_password = lambda s, u, pw: store.__setitem__((s, u), pw)
        mock_kr.get_password = lambda s, u: store.get((s, u))
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)

        assert secret_store.store_llm_api_key("openai", "sk-test") is True
        assert secret_store.load_llm_api_key("openai") == "sk-test"

    def test_delete_llm_api_with_mock_keyring(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        store = {("silo-assistant", secret_store._key_for_llm("openai")): "sk-old"}
        mock_kr = MagicMock()
        mock_kr.get_password = lambda s, u: store.get((s, u))
        mock_kr.delete_password = lambda s, u: store.pop((s, u), None)
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)

        assert secret_store.delete_llm_api_key("openai") is True

    def test_store_exception_returns_false(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        mock_kr = MagicMock()
        mock_kr.set_password = MagicMock(side_effect=RuntimeError("locked"))
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)
        assert secret_store.store_llm_api_key("x", "y") is False

    def test_load_exception_returns_none(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        mock_kr = MagicMock()
        mock_kr.get_password = MagicMock(side_effect=RuntimeError("locked"))
        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(secret_store, "keyring", mock_kr)
        assert secret_store.load_llm_api_key("x") is None

    def test_delete_password_delete_error(self, monkeypatch, tmp_data_dir) -> None:
        """delete_password 抛 PasswordDeleteError → 返回 False。

        用真实 keyring 模块 (保持 keyring.errors.PasswordDeleteError 可解析),
        只 patch delete_password 函数本身。
        """
        import keyring
        import keyring.errors

        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        monkeypatch.setattr(
            keyring,
            "delete_password",
            MagicMock(side_effect=keyring.errors.PasswordDeleteError("x")),
        )
        assert secret_store.delete_llm_api_key("x") is False

    def test_delete_exception_returns_false(self, monkeypatch, tmp_data_dir) -> None:
        from silo.platform import secret_store

        monkeypatch.setattr(secret_store, "_KEYRING_AVAILABLE", True)
        # patch secret_store.keyring.delete_password 让 except Exception 捕获
        mock_kr = MagicMock()
        mock_kr.delete_password = MagicMock(side_effect=RuntimeError("locked"))
        mock_kr.errors.PasswordDeleteError = type("PE", (Exception,), {})  # 真实异常类
        monkeypatch.setattr(secret_store, "keyring", mock_kr)
        assert secret_store.delete_llm_api_key("x") is False

    def test_key_helpers(self) -> None:
        from silo.platform import secret_store

        assert secret_store._key_for_wechat("/db").startswith("wechat-")
        assert secret_store._key_for_llm("openai") == "llm-openai"
        # db_dir 不同 → key 不同
        assert secret_store._key_for_wechat("/db1") != secret_store._key_for_wechat("/db2")


# ---------------------------------------------------------------------------
# crash_reporter.py
# ---------------------------------------------------------------------------


class TestCrashReporter:
    def test_format_crash_report_contains_info(self) -> None:
        from silo.platform import crash_reporter

        try:
            raise ValueError("测试崩溃")
        except ValueError:
            import sys

            etype, eval_, tb = sys.exc_info()
            report = crash_reporter._format_crash_report(etype, eval_, tb)  # type: ignore[arg-type]
        assert "崩溃报告" in report
        assert "ValueError" in report
        assert "测试崩溃" in report

    def test_save_crash_log_no_dir_returns_none(self) -> None:
        from silo.platform import crash_reporter

        crash_reporter._CRASH_LOG_DIR = None
        assert crash_reporter._save_crash_log("report") is None

    def test_save_crash_log_writes_file(self, tmp_path) -> None:
        from silo.platform import crash_reporter

        crash_reporter.set_crash_log_dir(tmp_path)
        path = crash_reporter._save_crash_log("test content")
        assert path is not None
        assert path.exists()
        assert "test content" in path.read_text(encoding="utf-8")

    def test_save_crash_log_oserror(self, tmp_path, monkeypatch) -> None:
        from silo.platform import crash_reporter

        crash_reporter.set_crash_log_dir(tmp_path)
        monkeypatch.setattr(Path, "write_text", MagicMock(side_effect=OSError("denied")))
        assert crash_reporter._save_crash_log("x") is None

    def test_set_crash_log_dir_creates_dir(self, tmp_path) -> None:
        from silo.platform import crash_reporter

        d = tmp_path / "crash_logs"
        crash_reporter.set_crash_log_dir(d)
        assert d.exists()

    def test_crash_excepthook_no_crash(self, tmp_path) -> None:
        from silo.platform import crash_reporter

        crash_reporter.set_crash_log_dir(tmp_path)
        try:
            raise RuntimeError("hook test")
        except RuntimeError:
            import sys

            etype, eval_, tb = sys.exc_info()
            crash_reporter._crash_excepthook(etype, eval_, tb)  # type: ignore[arg-type]

    def test_install_sets_excepthook(self, tmp_path) -> None:
        import sys

        from silo.platform import crash_reporter

        original = sys.excepthook
        crash_reporter.install_crash_handler(crash_log_dir=tmp_path)
        assert sys.excepthook is crash_reporter._crash_excepthook
        sys.excepthook = original

    def test_install_default_dir(self, tmp_data_dir) -> None:
        import sys

        from silo.platform import crash_reporter

        crash_reporter._CRASH_LOG_DIR = None
        original = sys.excepthook
        crash_reporter.install_crash_handler()
        assert sys.excepthook is crash_reporter._crash_excepthook
        sys.excepthook = original


# ---------------------------------------------------------------------------
# notifications.py
# ---------------------------------------------------------------------------


class TestNotifierDetect:
    def test_windows(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "win32")
        assert notifications.Notifier().method == "windows_toast"

    def test_macos(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "darwin")
        assert notifications.Notifier().method == "macos_nc"

    def test_linux_libnotify(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(returncode=0))
        assert notifications.Notifier().method == "linux_libnotify"

    def test_linux_no_libnotify_log(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(side_effect=OSError("x")))
        assert notifications.Notifier().method == "log"

    def test_qt_tray_when_tray(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(side_effect=OSError("x")))
        assert notifications.Notifier(tray=MagicMock()).method == "qt_tray"

    def test_available_true(self) -> None:
        from silo.platform import notifications

        assert notifications.Notifier().available is True


class TestNotifierSend:
    def test_windows_no_tray_false(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "win32")
        assert notifications.Notifier().notify(notifications.Notification("t", "b")) is False

    def test_macos_success(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "darwin")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(returncode=0))
        assert notifications.Notifier().notify(notifications.Notification("标题", "内容")) is True

    def test_macos_failure(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "darwin")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(side_effect=OSError("x")))
        assert notifications.Notifier().notify(notifications.Notification("t")) is False

    def test_linux_success(self, monkeypatch) -> None:
        from silo.platform import notifications

        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(returncode=0))
        n = notifications.Notifier()
        assert n.notify(notifications.Notification("t", "b", level="warning")) is True

    def test_qt_tray_success(self, monkeypatch) -> None:
        from silo.platform import notifications

        tray = MagicMock()
        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(side_effect=OSError("x")))
        n = notifications.Notifier(tray=tray)
        assert n.notify(notifications.Notification("t")) is True
        tray.showMessage.assert_called_once()

    def test_qt_tray_exception(self, monkeypatch) -> None:
        from silo.platform import notifications

        tray = MagicMock()
        tray.showMessage = MagicMock(side_effect=RuntimeError("broke"))
        monkeypatch.setattr(notifications, "_platform_name", lambda: "linux")
        monkeypatch.setattr(notifications.subprocess, "run", MagicMock(side_effect=OSError("x")))
        assert notifications.Notifier(tray=tray).notify(notifications.Notification("t")) is False


class TestNotifyGlobal:
    def test_singleton(self) -> None:
        from silo.platform import notifications

        notifications.reset_notifier()
        assert notifications.get_notifier() is notifications.get_notifier()

    def test_late_tray_binding(self) -> None:
        from silo.platform import notifications

        notifications.reset_notifier()
        n = notifications.get_notifier()
        tray = MagicMock()
        assert notifications.get_notifier(tray=tray) is n
        assert n._tray is tray

    def test_notify_convenience(self, monkeypatch) -> None:
        from silo.platform import notifications

        notifications.reset_notifier()
        monkeypatch.setattr(notifications, "_platform_name", lambda: "win32")
        assert isinstance(notifications.notify("t", "b"), bool)


class TestNotifyRelay:
    def test_is_main_thread(self) -> None:
        from silo.platform import notifications

        assert notifications._is_main_thread() is True

    def test_forward_returns_bool(self) -> None:
        """forward 返回 bool (有 QApplication 时 True, 无时 False)。"""
        from silo.platform import notifications

        relay = notifications._NotifyRelay()
        result = relay.forward(notifications.Notification("t"))
        assert isinstance(result, bool)


# ---------------------------------------------------------------------------
# updater.py pure functions
# ---------------------------------------------------------------------------


class TestCompareVersions:
    def test_equal(self) -> None:
        from silo.platform.updater import _compare_versions

        assert _compare_versions("1.2.3", "1.2.3") == 0

    def test_greater(self) -> None:
        from silo.platform.updater import _compare_versions

        assert _compare_versions("2.0.0", "1.9.9") == 1

    def test_less(self) -> None:
        from silo.platform.updater import _compare_versions

        assert _compare_versions("1.0.0", "1.0.1") == -1

    def test_v_prefix(self) -> None:
        from silo.platform.updater import _compare_versions

        assert _compare_versions("v1.0.0", "1.0.0") == 0

    def test_invalid(self) -> None:
        from silo.platform.updater import _compare_versions

        # "invalid" 解析为 (0,0,0), 比 (1,0,0) 小 → -1
        assert _compare_versions("invalid", "1.0.0") == -1
        assert _compare_versions("invalid", "invalid") == 0


class TestParseManifest:
    def test_valid(self) -> None:
        from silo.platform.updater import _parse_manifest

        content = (
            "version: 5.0.0\nreleaseDate: 2026-01-15\npath: Silo-Setup-5.0.0.exe\n"
            "sha256: abc123\nsize: 85000000\nnotes: 修复 bug\n"
        )
        info = _parse_manifest(content)
        assert info is not None
        assert info.version == "5.0.0"
        assert info.download_url == "Silo-Setup-5.0.0.exe"
        assert info.size == 85000000
        assert "bug" in info.notes

    def test_multiline_notes(self) -> None:
        from silo.platform.updater import _parse_manifest

        content = "version: 1.0.0\nnotes: |\n  第一行\n  第二行\n"
        info = _parse_manifest(content)
        assert info is not None
        assert "第一行" in info.notes
        assert "第二行" in info.notes

    def test_no_version_none(self) -> None:
        from silo.platform.updater import _parse_manifest

        assert _parse_manifest("releaseDate: x") is None

    def test_default_url(self) -> None:
        from silo.platform.updater import _parse_manifest

        info = _parse_manifest("version: 1.0.0")
        assert info is not None
        assert "1.0.0" in info.download_url


class TestReleaseDownloadUrl:
    def test_absolute(self) -> None:
        from silo.platform.updater import UpdateInfo, _release_download_url

        info = UpdateInfo("1.0", "", "https://x.com/y.exe", "", 0, "")
        assert _release_download_url(info) == "https://x.com/y.exe"

    def test_relative(self) -> None:
        from silo.platform.updater import UpdateInfo, _release_download_url

        info = UpdateInfo("1.0.0", "", "Silo-Setup.exe", "", 0, "")
        assert "releases/download/v1.0.0/Silo-Setup.exe" in _release_download_url(info)


class TestCheckForUpdates:
    """check_for_updates 单测。

    根因修复: 原实现调真实 ``urllib.request.urlopen`` 撞 GitHub API, 网络失败时
    底层 socket/tempfile GC 触发 ``PytestUnraisableExceptionWarning``, 被
    ``filterwarnings = ["error"]`` 升级为失败。改为 mock urlopen 返回确定性
    manifest, 测试成为快速/确定/无网络依赖的真单测。
    """

    @staticmethod
    def _fake_urlopen(manifest_text: str) -> MagicMock:
        """构造 urlopen 的 mock: context manager, read() 返回 manifest 字节。"""
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.read = MagicMock(return_value=manifest_text.encode("utf-8"))
        return resp

    def test_no_newer(self, monkeypatch) -> None:
        from silo.platform import updater

        # manifest 版本 1.0.0 远低于 current 99.0.0 → is_newer=False → available=False
        manifest = (
            "version: 1.0.0\nreleaseDate: 2026-01-01\n"
            "path: Silo-Setup-1.0.0.exe\nsha256: abc\nsize: 100\n"
        )
        monkeypatch.setattr(
            updater.urllib.request, "urlopen",
            lambda *a, **kw: self._fake_urlopen(manifest),
        )
        # 单测不验签 (签名基础设施由 test_updater 单独覆盖)
        monkeypatch.setattr(updater, "_verify_signature", lambda *a, **kw: True)

        result = updater.check_for_updates(current_version="99.0.0")
        assert result.latest is not None
        assert result.latest.version == "1.0.0"
        assert result.is_newer is False
        assert result.available is False

    def test_empty_version(self, monkeypatch) -> None:
        from silo.platform import updater

        manifest = "version: 0.0.1\nreleaseDate: 2026-01-01\npath: x.exe\nsha256:\nsize: 0\n"
        monkeypatch.setattr(
            updater.urllib.request, "urlopen",
            lambda *a, **kw: self._fake_urlopen(manifest),
        )
        monkeypatch.setattr(updater, "_verify_signature", lambda *a, **kw: True)

        # current_version="" → 内部回退到 silo.__version__, manifest 远低于它
        result = updater.check_for_updates(current_version="")
        assert result is not None
        assert result.available is False

    def test_network_error_returns_error_result(self, monkeypatch) -> None:
        """网络不可达时优雅降级 (result.error 非空, 不抛)。"""
        from silo.platform import updater

        def _raise(*a, **kw):
            raise OSError("network unreachable")

        monkeypatch.setattr(updater.urllib.request, "urlopen", _raise)

        result = updater.check_for_updates(current_version="1.0.0")
        assert result.error
        assert result.available is False


# ---------------------------------------------------------------------------
# companion.py
# ---------------------------------------------------------------------------


class TestCompanionDetection:
    def test_find_wechat_exe(self) -> None:
        from silo.platform import companion

        r = companion.find_wechat_exe()
        assert r is None or isinstance(r, Path)

    def test_is_wechat_running_fast(self) -> None:
        from silo.platform import companion

        assert isinstance(companion.is_wechat_running_fast(), bool)

    def test_is_wechat_running(self) -> None:
        from silo.platform import companion

        assert isinstance(companion.is_wechat_running(), bool)

    def test_status_structure(self) -> None:
        from silo.platform import companion

        st = companion.companion_status()
        assert isinstance(st, dict)
        for key in (
            "wechat_running",
            "wechat_exe",
            "silo_autostart_installed",
            "exit_monitor_running",
        ):
            assert key in st

    def test_start_wechat_none(self, monkeypatch) -> None:
        from silo.platform import companion

        # 微信未运行 + find_wechat_exe 返回 None → 返回 False (不调 Popen)
        monkeypatch.setattr(companion, "is_wechat_running", lambda: False)
        monkeypatch.setattr(companion, "find_wechat_exe", lambda: None)
        assert companion.start_wechat(None) is False

    def test_start_wechat_already_running(self, monkeypatch) -> None:
        from silo.platform import companion

        monkeypatch.setattr(companion, "is_wechat_running", lambda: True)
        assert companion.start_wechat() is True

    def test_start_wechat_popen_failure(self, monkeypatch, tmp_path) -> None:
        from silo.platform import companion

        monkeypatch.setattr(companion, "is_wechat_running", lambda: False)
        exe = tmp_path / "fake.exe"
        exe.write_bytes(b"\x00")
        monkeypatch.setattr(companion.subprocess, "Popen", MagicMock(side_effect=OSError("denied")))
        assert companion.start_wechat(exe) is False

    def test_start_wechat_success(self, monkeypatch, tmp_path) -> None:
        from silo.platform import companion

        monkeypatch.setattr(companion, "is_wechat_running", lambda: False)
        exe = tmp_path / "fake.exe"
        exe.write_bytes(b"\x00")
        monkeypatch.setattr(companion.subprocess, "Popen", MagicMock(return_value=MagicMock()))
        assert companion.start_wechat(exe) is True

    def test_close_wechat(self) -> None:
        from silo.platform import companion

        assert isinstance(companion.close_wechat(timeout=0.1), bool)


class TestCompanionMonitor:
    def test_stop_idempotent(self) -> None:
        from silo.platform import companion

        companion.stop_wechat_exit_monitor()
        companion.stop_wechat_exit_monitor()

    def test_apply_config(self) -> None:
        from silo.platform import companion

        cfg = MagicMock()
        cfg.launch_wechat_with_silo = False
        cfg.launch_silo_with_wechat = False
        cfg.quit_silo_when_wechat_exits = False
        cfg.close_wechat_with_silo = False
        companion.apply_companion_config(cfg, launch=False)
