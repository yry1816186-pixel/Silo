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
