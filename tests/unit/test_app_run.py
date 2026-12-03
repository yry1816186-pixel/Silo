"""``silo.app`` 装配根测试 (run_app 主入口 + 辅助函数)。

测试策略: 完全 mock Qt / scheduler / 数据源 / LLM / 微信,
不启动真实 GUI 或事件循环。覆盖装配与早期退出分支。

覆盖:
- create_app: 创建 QApplication (mock Qt)
- assemble_components: 默认 settings / 显式 settings / disabled 数据源跳过 /
  未知后端跳过 / agent 引擎装配失败非致命 / 数据源 config 用 model_dump
- _needs_wechat_init: 无 wechat 源 / 字段不全 / 配置齐全目录存在 /
  配置齐全目录不存在
- _ensure_initialized: 不需要初始化 / auto_setup 失败非致命 /
  auto_setup 成功写 config / auto_setup 异常非致命
- _try_auto_configure_ollama: provider 非 none 跳过 / Ollama 不可达 /
  Ollama 可达自动配置 / 非 200 跳过 / qwen 优先
- _try_first_decrypt: 成功 / 异常非致命
- _ensure_wechat_for_refresh: 微信已跑 / 未启用联动 / 拉起成功 /
  拉起失败 / companion 模块不可用 / 路径不存在自动发现
- _ensure_llm_backend_running: 云端 provider 不处理 / 服务已跑 /
  无可执行跳过 / 拉起成功
- _find_local_llm_executable: PATH 命中 / Windows 默认路径 / 找不到
- _ensure_model_available: 已装跳过 / 最优已装切换 / 下载成功 / 下载失败降级
- _switch_model_in_settings / _warmup_llm_model
- run_app: 早期退出分支 (mock 全部组件)
- run_headless: 装配 (mock threading.Event 避免永久阻塞)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo import app as appmod
from silo.app import (
    _ensure_initialized,
    _ensure_llm_backend_running,
    _ensure_model_available,
    _ensure_wechat_for_refresh,
    _find_local_llm_executable,
    _needs_wechat_init,
    _switch_model_in_settings,
    _try_auto_configure_ollama,
    _try_first_decrypt,
    _warmup_llm_model,
    assemble_components,
)

# ---------------------------------------------------------------------------
# _needs_wechat_init
# ---------------------------------------------------------------------------


def _entry(backend="wechat", enabled=True, passphrase="abc", db_dir="/tmp/wx"):
    e = MagicMock()
    e.backend = backend
    e.enabled = enabled
    e.passphrase_hex = passphrase
    e.db_dir = db_dir
    return e


class TestNeedsWechatInit:
    def test_no_wechat_source_returns_true(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(backend="other")]
        assert _needs_wechat_init(settings) is True

    def test_disabled_wechat_skipped(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(enabled=False)]
        # disabled 被跳过 → 没有 enabled wechat → True
        assert _needs_wechat_init(settings) is True

    def test_missing_passphrase_returns_true(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(passphrase="", db_dir="/tmp/wx")]
        assert _needs_wechat_init(settings) is True

    def test_missing_db_dir_returns_true(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(passphrase="abc", db_dir="")]
        assert _needs_wechat_init(settings) is True

    def test_complete_config_existing_dir_returns_false(self, tmp_path) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(passphrase="abc", db_dir=str(tmp_path))]
        assert _needs_wechat_init(settings) is False

    def test_complete_config_missing_dir_returns_true(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(passphrase="abc", db_dir="/nonexistent/xyz")]
        assert _needs_wechat_init(settings) is True


# ---------------------------------------------------------------------------
# _ensure_initialized
# ---------------------------------------------------------------------------


class TestEnsureInitialized:
    def test_no_init_needed_returns_settings(self) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(db_dir="/nonexistent")]  # 触发 init
        with patch("silo.datasources.wechat.auto_setup.auto_setup_wechat") as au:
            au.return_value = MagicMock(ok=False, error="x")
            result = _ensure_initialized(settings)
        assert result is settings

    def test_already_configured_skips_init(self, tmp_path) -> None:
        settings = MagicMock()
        settings.datasources = [_entry(db_dir=str(tmp_path))]
        with patch("silo.datasources.wechat.auto_setup.auto_setup_wechat") as au:
            result = _ensure_initialized(settings)
        au.assert_not_called()
        assert result is settings

    def test_init_success_writes_config(self, tmp_path) -> None:
        settings = MagicMock()
        settings.datasources = []  # 无 wechat → 需要初始化
        ok_result = MagicMock()
        ok_result.ok = True
        ok_result.key_hex = "deadbeef" * 8
        ok_result.db_dir = str(tmp_path / "wx")
        ok_result.wxid = "wxid_test"
        with (
            patch("silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=ok_result),
            patch("silo.core.config.DataSourceEntry") as dse,
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings"),
            patch("silo.app._try_auto_configure_ollama"),
            patch("silo.app._try_first_decrypt"),
        ):
            fresh = MagicMock()
            fresh.datasources = []
            ls.side_effect = [fresh, fresh]  # 两次 load
            result = _ensure_initialized(settings)
        assert result is fresh  # 返回重新加载的 settings

    def test_init_failure_non_fatal(self) -> None:
        settings = MagicMock()
        settings.datasources = []
        fail = MagicMock(ok=False, error="no wechat")
        with patch("silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=fail):
            result = _ensure_initialized(settings)
        assert result is settings

    def test_init_exception_non_fatal(self) -> None:
        settings = MagicMock()
        settings.datasources = []
        with patch(
            "silo.datasources.wechat.auto_setup.auto_setup_wechat",
            side_effect=RuntimeError("boom"),
        ):
            result = _ensure_initialized(settings)
        assert result is settings

    def test_init_none_settings_loads_default(self) -> None:
        called = {"n": 0}

        def fake_load():
            called["n"] += 1
            return MagicMock(datasources=[_entry(db_dir="/no")])

        with (
            patch("silo.app.load_settings_with_recovery", side_effect=fake_load),
            patch(
                "silo.datasources.wechat.auto_setup.auto_setup_wechat",
                return_value=MagicMock(ok=False),
            ),
        ):
            _ensure_initialized(None)
        assert called["n"] >= 1


# ---------------------------------------------------------------------------
# _try_auto_configure_ollama
# ---------------------------------------------------------------------------


class TestTryAutoConfigureOllama:
    def test_provider_not_none_skips(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OPENAI
        with patch("silo.core.config.save_settings") as ss:
            _try_auto_configure_ollama(settings)
        ss.assert_not_called()

    def test_unreachable_skips(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.NONE
        settings.llm.host = "http://localhost:11434"
        with (
            patch("silo.core.config.save_settings") as ss,
            patch("urllib.request.urlopen", side_effect=OSError("x")),
        ):
            _try_auto_configure_ollama(settings)
        ss.assert_not_called()

    def test_reachable_configures(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.NONE
        settings.llm.host = "http://localhost:11434"
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(
            return_value=json.dumps({"models": [{"name": "qwen2.5:7b"}]}).encode()
        )
        with (
            patch("silo.core.config.save_settings"),
            patch("urllib.request.urlopen", return_value=resp),
        ):
            _try_auto_configure_ollama(settings)
        assert settings.llm.model == "qwen2.5:7b"

    def test_non_200_skips(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.NONE
        settings.llm.host = "http://localhost:11434"
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 500
        resp.read = MagicMock(return_value=b"")
        with (
            patch("silo.core.config.save_settings") as ss,
            patch("urllib.request.urlopen", return_value=resp),
        ):
            _try_auto_configure_ollama(settings)
        ss.assert_not_called()


# ---------------------------------------------------------------------------
# _try_first_decrypt
# ---------------------------------------------------------------------------


class TestTryFirstDecrypt:
    def test_success(self, tmp_path) -> None:
        with (
            patch("silo.platform.paths.cache_dir", return_value=tmp_path),
            patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir") as dec,
        ):
            dec.return_value = MagicMock(decrypted=3, total=3)
            _try_first_decrypt("/db", "key")
        dec.assert_called_once()

    def test_exception_non_fatal(self) -> None:
        with patch(
            "silo.datasources.wechat.db_decryptor.decrypt_db_dir", side_effect=RuntimeError("x")
        ):
            _try_first_decrypt("/db", "key")  # 不抛


# ---------------------------------------------------------------------------
# _ensure_wechat_for_refresh
# ---------------------------------------------------------------------------


class TestEnsureWechatForRefresh:
    def test_import_failure_returns_false(self) -> None:
        """companion 模块 import 失败 → 返回 False。"""
        settings = MagicMock()
        original_import = __import__

        def fake_import(name, *args, **kwargs):
            if name == "silo.platform.companion":
                raise ImportError("no companion")
            return original_import(name, *args, **kwargs)

        import builtins

        with (
            patch.object(builtins, "__import__", fake_import),
            patch.object(sys, "platform", "win32"),
        ):
            result = _ensure_wechat_for_refresh(settings)
        assert result is False

    def test_fast_check_exception_continues_to_launch_decision(self) -> None:
        """is_wechat_running_fast 抛异常 → 走 launch 决策 (这里 launch 关闭 → False)。"""
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = False
        settings.wechat_companion = cfg
        with patch("silo.platform.companion.is_wechat_running_fast", side_effect=RuntimeError("x")):
            result = _ensure_wechat_for_refresh(settings)
        assert result is False

    def test_wechat_already_running(self) -> None:
        settings = MagicMock()
        settings.wechat_companion = MagicMock()
        with patch("silo.platform.companion.is_wechat_running_fast", return_value=True):
            result = _ensure_wechat_for_refresh(settings)
        assert result is True

    def test_not_running_no_companion_launch(self) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = False
        settings.wechat_companion = cfg
        with patch("silo.platform.companion.is_wechat_running_fast", return_value=False):
            result = _ensure_wechat_for_refresh(settings)
        assert result is False

    def test_launch_success(self) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        cfg.wechat_exe_path = None
        settings.wechat_companion = cfg
        with (
            patch("silo.platform.companion.is_wechat_running_fast", return_value=False),
            patch("silo.platform.companion.start_wechat", return_value=True),
        ):
            result = _ensure_wechat_for_refresh(settings)
        assert result is True

    def test_launch_failure(self) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        cfg.wechat_exe_path = None
        settings.wechat_companion = cfg
        with (
            patch("silo.platform.companion.is_wechat_running_fast", return_value=False),
            patch("silo.platform.companion.start_wechat", return_value=False),
        ):
            result = _ensure_wechat_for_refresh(settings)
        assert result is False

    def test_configured_exe_path_used(self, tmp_path) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        exe = tmp_path / "Weixin.exe"
        exe.write_bytes(b"\x00")
        cfg.wechat_exe_path = str(exe)
        settings.wechat_companion = cfg
        with (
            patch("silo.platform.companion.is_wechat_running_fast", return_value=False),
            patch("silo.platform.companion.start_wechat", return_value=True) as sw,
        ):
            _ensure_wechat_for_refresh(settings)
        sw.assert_called_once()
        # start_wechat 收到 Path 对象
        called_arg = sw.call_args[0][0]
        assert isinstance(called_arg, Path)

    def test_configured_exe_missing_falls_back(self, tmp_path) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        cfg.wechat_exe_path = str(tmp_path / "missing.exe")
        settings.wechat_companion = cfg
        with (
            patch("silo.platform.companion.is_wechat_running_fast", return_value=False),
            patch("silo.platform.companion.start_wechat", return_value=False) as sw,
        ):
            result = _ensure_wechat_for_refresh(settings)
        # 传入 None (路径不存在 → 自动发现)
        sw.assert_called_once_with(None)
        assert result is False

    def test_start_wechat_exception_returns_false(self) -> None:
        settings = MagicMock()
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        cfg.wechat_exe_path = None
        settings.wechat_companion = cfg
        with (
            patch("silo.platform.companion.is_wechat_running_fast", return_value=False),
            patch("silo.platform.companion.start_wechat", side_effect=OSError("x")),
        ):
            result = _ensure_wechat_for_refresh(settings)
        assert result is False


# ---------------------------------------------------------------------------
# _ensure_llm_backend_running
# ---------------------------------------------------------------------------


class TestEnsureLlmBackendRunning:
    def test_cloud_provider_not_handled(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OPENAI
        assert _ensure_llm_backend_running(settings) is False

    def test_none_provider_not_handled(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.NONE
        assert _ensure_llm_backend_running(settings) is False

    def test_service_already_running(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = "qwen2.5:7b"
        with (
            patch("silo.llm.provider._ping_local_host", return_value=True),
            patch("silo.app._ensure_model_available", return_value="qwen2.5:7b"),
            patch("silo.app._warmup_llm_model"),
        ):
            result = _ensure_llm_backend_running(settings)
        assert result is True

    def test_no_executable_returns_false(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = "qwen2.5:7b"
        with (
            patch("silo.llm.provider._ping_local_host", return_value=False),
            patch("silo.app._find_local_llm_executable", return_value=None),
        ):
            result = _ensure_llm_backend_running(settings)
        assert result is False

    def test_launch_executable_success(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = "qwen2.5:7b"
        with (
            patch("silo.llm.provider._ping_local_host", return_value=False),
            patch("silo.app._find_local_llm_executable", return_value=Path("/usr/bin/ollama")),
            patch("subprocess.Popen") as popen,
            patch("silo.app._ensure_model_available", return_value="qwen2.5:7b"),
            patch("silo.app._warmup_llm_model"),
        ):
            popen.return_value.pid = 12345
            result = _ensure_llm_backend_running(settings)
        assert result is True
        popen.assert_called_once()

    def test_launch_exception_returns_false(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = "qwen2.5:7b"
        with (
            patch("silo.llm.provider._ping_local_host", return_value=False),
            patch("silo.app._find_local_llm_executable", return_value=Path("/usr/bin/ollama")),
            patch("subprocess.Popen", side_effect=OSError("x")),
        ):
            result = _ensure_llm_backend_running(settings)
        assert result is False

    def test_no_model_skips_warmup(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = ""  # 无 model
        with (
            patch("silo.llm.provider._ping_local_host", return_value=True),
            patch("silo.app._ensure_model_available") as em,
            patch("silo.app._warmup_llm_model") as wu,
        ):
            result = _ensure_llm_backend_running(settings)
        assert result is True
        em.assert_not_called()
        wu.assert_not_called()


# ---------------------------------------------------------------------------
# _find_local_llm_executable
# ---------------------------------------------------------------------------


class TestFindLocalLlmExecutable:
    def test_path_hit(self) -> None:
        from silo.core.config import LLMProvider

        with patch("shutil.which", return_value="/usr/bin/ollama"):
            result = _find_local_llm_executable(LLMProvider.OLLAMA)
        assert result == Path("/usr/bin/ollama")

    def test_not_found_returns_none(self) -> None:
        from silo.core.config import LLMProvider

        with (
            patch("shutil.which", return_value=None),
            patch.object(sys, "platform", "linux"),
        ):
            result = _find_local_llm_executable(LLMProvider.OLLAMA)
        assert result is None

    @pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows")
    def test_windows_default_path_hit(self, tmp_path) -> None:
        """模拟 LOCALAPPDATA 下存在 ollama.exe → 返回该路径。"""
        from silo.core.config import LLMProvider

        fake_local = tmp_path / "Local"
        ollama_dir = fake_local / "Programs" / "Ollama"
        ollama_dir.mkdir(parents=True)
        (ollama_dir / "ollama.exe").write_bytes(b"\x00")
        with (
            patch("shutil.which", return_value=None),
            patch.dict("os.environ", {"LOCALAPPDATA": str(fake_local)}),
        ):
            result = _find_local_llm_executable(LLMProvider.OLLAMA)
        assert result is not None
        assert result.name == "ollama.exe"

    @pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows")
    def test_windows_path_env_hit(self, tmp_path, monkeypatch) -> None:
        """PATH 上某目录存在 ollama.exe → 命中。"""
        from silo.core.config import LLMProvider

        path_dir = tmp_path / "bin"
        path_dir.mkdir()
        (path_dir / "ollama.exe").write_bytes(b"\x00")
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nope"))  # 默认路径不存在
        with patch("shutil.which", return_value=None):
            monkeypatch.setenv("PATH", str(path_dir))
            result = _find_local_llm_executable(LLMProvider.OLLAMA)
        assert result is not None
        assert result.name == "ollama.exe"

    def test_lmstudio_uses_lms_name(self) -> None:
        from silo.core.config import LLMProvider

        with patch("shutil.which", return_value="/usr/bin/lms"):
            result = _find_local_llm_executable(LLMProvider.LMSTUDIO)
        assert result == Path("/usr/bin/lms")


# ---------------------------------------------------------------------------
# _ensure_model_available
# ---------------------------------------------------------------------------


class TestEnsureModelAvailable:
    def test_non_ollama_returns_configured(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        result = _ensure_model_available(settings, "http://x", LLMProvider.LMSTUDIO, "model")
        assert result == "model"

    def test_configured_model_installed(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        with patch("silo.llm.models.list_ollama_models", return_value=["qwen2.5:7b", "other"]):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        assert result == "qwen2.5:7b"

    def test_best_model_already_installed_switches(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        best = MagicMock()
        best.id = "qwen2.5:14b"
        with (
            patch("silo.llm.models.list_ollama_models", return_value=["qwen2.5:14b"]),
            patch("silo.llm.models.pick_best_ollama_model", return_value=best),
            patch("silo.app._switch_model_in_settings") as sw,
        ):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        assert result == "qwen2.5:14b"
        sw.assert_called_once_with(settings, "qwen2.5:14b")

    def test_download_success(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        best = MagicMock()
        best.id = "qwen2.5:14b"
        with (
            patch("silo.llm.models.list_ollama_models", return_value=[]),
            patch("silo.llm.models.pick_best_ollama_model", return_value=best),
            patch("silo.llm.ollama_pull.pull_model", return_value=True),
            patch("silo.app._switch_model_in_settings"),
        ):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        assert result == "qwen2.5:14b"

    def test_download_failure_falls_back(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.fallback_model = "tiny"
        best = MagicMock()
        best.id = "qwen2.5:14b"
        with (
            patch("silo.llm.models.list_ollama_models", return_value=["tiny"]),
            patch("silo.llm.models.pick_best_ollama_model", return_value=best),
            patch("silo.llm.ollama_pull.pull_model", return_value=False),
        ):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        assert result == "tiny"

    def test_download_failure_no_fallback(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.fallback_model = ""
        best = MagicMock()
        best.id = "qwen2.5:14b"
        with (
            patch("silo.llm.models.list_ollama_models", return_value=[]),
            patch("silo.llm.models.pick_best_ollama_model", return_value=best),
            patch("silo.llm.ollama_pull.pull_model", return_value=False),
        ):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        assert result == "qwen2.5:7b"

    def test_no_best_model(self) -> None:
        from silo.core.config import LLMProvider

        settings = MagicMock()
        with (
            patch("silo.llm.models.list_ollama_models", return_value=[]),
            patch("silo.llm.models.pick_best_ollama_model", return_value=None),
            patch("silo.llm.ollama_pull.pull_model", return_value=True),
            patch("silo.app._switch_model_in_settings"),
        ):
            result = _ensure_model_available(settings, "http://x", LLMProvider.OLLAMA, "qwen2.5:7b")
        # best=None → target=configured_model
        assert result == "qwen2.5:7b"


# ---------------------------------------------------------------------------
# _switch_model_in_settings / _warmup_llm_model
# ---------------------------------------------------------------------------


class TestSwitchModel:
    def test_updates_and_saves(self) -> None:
        settings = MagicMock()
        with patch("silo.core.config.save_settings"):
            _switch_model_in_settings(settings, "newmodel")
        assert settings.llm.model == "newmodel"

    def test_save_failure_non_fatal(self) -> None:
        settings = MagicMock()
        with patch("silo.core.config.save_settings", side_effect=OSError("x")):
            _switch_model_in_settings(settings, "newmodel")  # 不抛
        assert settings.llm.model == "newmodel"


class TestWarmupLlmModel:
    def test_non_ollama_skips(self) -> None:
        from silo.core.config import LLMProvider

        _warmup_llm_model(LLMProvider.LMSTUDIO, "http://x", "m")  # 不抛

    def test_ollama_success(self) -> None:
        from silo.core.config import LLMProvider

        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        with patch("urllib.request.urlopen", return_value=resp):
            _warmup_llm_model(LLMProvider.OLLAMA, "http://localhost:11434", "qwen2.5:7b")

    def test_ollama_failure_non_fatal(self) -> None:
        from silo.core.config import LLMProvider

        with patch("urllib.request.urlopen", side_effect=OSError("x")):
            _warmup_llm_model(LLMProvider.OLLAMA, "http://x", "m")  # 不抛

    def test_ollama_non_200(self) -> None:
        from silo.core.config import LLMProvider

        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 500
        with patch("urllib.request.urlopen", return_value=resp):
            _warmup_llm_model(LLMProvider.OLLAMA, "http://x", "m")  # 不抛


# ---------------------------------------------------------------------------
# assemble_components
# ---------------------------------------------------------------------------


class TestAssembleComponents:
    def test_returns_components_dict(self) -> None:
        settings = MagicMock()
        settings.datasources = []
        settings.llm = MagicMock()
        settings.analysis.chat_analyze_threshold = 1
        settings.analysis.msg_analyze_threshold = 1
        settings.language = "zh-CN"
        with (
            patch("silo.app.Repository"),
            patch("silo.app.load_builtin_backends"),
            patch("silo.app.Analyzer"),
            patch("silo.app.create_gateway"),
            patch("silo.app.Scheduler"),
            patch("silo.agent.engine.AgentEngine"),
        ):
            components = assemble_components(settings)
        assert "settings" in components
        assert "repo" in components
        assert "data_sources" in components
        assert "analyzer" in components
        assert "scheduler" in components
        assert "agent" in components

    def test_disabled_datasource_skipped(self) -> None:
        settings = MagicMock()
        e = MagicMock()
        e.enabled = False
        e.backend = "wechat"
        settings.datasources = [e]
        with (
            patch("silo.app.Repository"),
            patch("silo.app.load_builtin_backends"),
            patch("silo.app.registry.get"),
            patch("silo.app.Analyzer"),
            patch("silo.app.create_gateway"),
            patch("silo.app.Scheduler"),
            patch("silo.agent.engine.AgentEngine"),
        ):
            components = assemble_components(settings)
        assert components["data_sources"] == []

    def test_unknown_backend_skipped(self) -> None:
        settings = MagicMock()
        e = MagicMock()
        e.enabled = True
        e.backend = "bogus"
        e.model_dump.return_value = {"backend": "bogus", "enabled": True}
        settings.datasources = [e]
        with (
            patch("silo.app.Repository"),
            patch("silo.app.load_builtin_backends"),
            patch("silo.app.registry.get", return_value=None),
            patch("silo.app.Analyzer"),
            patch("silo.app.create_gateway"),
            patch("silo.app.Scheduler"),
            patch("silo.agent.engine.AgentEngine"),
        ):
            components = assemble_components(settings)
        assert components["data_sources"] == []

    def test_enabled_datasource_instantiated(self) -> None:
        settings = MagicMock()
        e = MagicMock()
        e.enabled = True
        e.backend = "wechat"
        e.model_dump.return_value = {
            "backend": "wechat",
            "enabled": True,
            "db_dir": "/x",
            "passphrase_hex": "abc",
        }
        settings.datasources = [e]
        ds_cls = MagicMock()
        with (
            patch("silo.app.Repository"),
            patch("silo.app.load_builtin_backends"),
            patch("silo.app.registry.get", return_value=ds_cls),
            patch("silo.app.Analyzer"),
            patch("silo.app.create_gateway"),
            patch("silo.app.Scheduler"),
            patch("silo.agent.engine.AgentEngine"),
        ):
            components = assemble_components(settings)
        assert len(components["data_sources"]) == 1
        ds_cls.assert_called_once()
        # config 不含 backend/enabled/display_name
        call_config = ds_cls.call_args[0][0]
        assert "backend" not in call_config
        assert "enabled" not in call_config
        assert call_config["db_dir"] == "/x"

    def test_agent_engine_failure_non_fatal(self) -> None:
        settings = MagicMock()
        settings.datasources = []
        with (
            patch("silo.app.Repository"),
            patch("silo.app.load_builtin_backends"),
            patch("silo.app.Analyzer"),
            patch("silo.app.create_gateway"),
            patch("silo.app.Scheduler"),
            patch("silo.agent.engine.AgentEngine", side_effect=RuntimeError("agent broke")),
        ):
            components = assemble_components(settings)
        assert components["agent"] is None

    def test_none_settings_loads_default(self) -> None:
        with patch("silo.app.load_settings_with_recovery") as ls:
            ls.return_value = MagicMock(datasources=[], language="zh")
            with (
                patch("silo.app.Repository"),
                patch("silo.app.load_builtin_backends"),
                patch("silo.app.Analyzer"),
                patch("silo.app.create_gateway"),
                patch("silo.app.Scheduler"),
                patch("silo.agent.engine.AgentEngine"),
            ):
                assemble_components(None)
        ls.assert_called_once()


# ---------------------------------------------------------------------------
# create_app (mock Qt)
# ---------------------------------------------------------------------------


class TestCreateApp:
    def test_creates_qapplication(self) -> None:
        fake_app = MagicMock()
        fake_app.__bool__ = lambda self: False  # instance() 返回 falsy
        with (
            patch("PySide6.QtGui.QGuiApplication"),
            patch("PySide6.QtWidgets.QApplication") as qapp,
            patch("PySide6.QtCore.Qt"),
        ):
            qapp.instance.return_value = None
            qapp.return_value = fake_app
            result = appmod.create_app()
        assert result is fake_app
        qapp.assert_called()

    def test_reuses_existing_instance(self) -> None:
        existing = MagicMock()
        with (
            patch("PySide6.QtGui.QGuiApplication"),
            patch("PySide6.QtWidgets.QApplication") as qapp,
            patch("PySide6.QtCore.Qt"),
        ):
            qapp.instance.return_value = existing
            result = appmod.create_app()
        assert result is existing
        # instance() 已返回有效实例 → 不再 new QApplication(sys.argv)
        qapp.instance.assert_called_once()
        # 类本身未被调用 (没 new QApplication)
        qapp.assert_not_called()


# ---------------------------------------------------------------------------
# run_app / run_headless (早期退出分支, mock 全部组件)
# ---------------------------------------------------------------------------


class TestRunApp:
    def test_run_app_assembles_and_returns_exec_code(self) -> None:
        """mock 全部组件, run_app 跑到 app.exec() 返回退出码。"""
        fake_app = MagicMock()
        fake_app.exec.return_value = 0
        fake_window = MagicMock()
        components = {
            "settings": MagicMock(),
            "repo": MagicMock(),
            "data_sources": [],
            "analyzer": MagicMock(),
            "scheduler": MagicMock(),
            "agent": None,
        }
        components["settings"].wechat_companion = MagicMock()
        components["settings"].ui.start_minimized = False
        components["settings"].first_run = False
        with (
            patch("silo.app.create_app", return_value=fake_app),
            patch("silo.platform.crash_reporter.install_crash_handler"),
            patch("silo.app._ensure_initialized", return_value=components["settings"]),
            patch("silo.app._ensure_wechat_for_refresh"),
            patch("silo.app._ensure_llm_backend_running"),
            patch("silo.app.assemble_components", return_value=components),
            patch("silo.platform.companion.apply_companion_config"),
            patch("silo.ui.main_window.MainWindow", return_value=fake_window),
            patch("silo.app_wiring.wire_refresh"),
            patch("silo.app_wiring.setup_single_instance"),
            patch("silo.app_wiring.setup_tray_and_notifications"),
            patch("silo.app_wiring.setup_reminder_service"),
            patch("silo.app_wiring.setup_quit_handler"),
            patch("silo.app._maybe_show_wizard"),
        ):
            rc = appmod.run_app(components["settings"])
        assert rc == 0
        components["scheduler"].start.assert_called_once()
        fake_window.bring_to_front.assert_called_once()

    def test_run_app_start_minimized(self) -> None:
        fake_app = MagicMock()
        fake_app.exec.return_value = 0
        fake_window = MagicMock()
        components = {
            "settings": MagicMock(),
            "repo": MagicMock(),
            "data_sources": [],
            "analyzer": MagicMock(),
            "scheduler": MagicMock(),
            "agent": None,
        }
        components["settings"].wechat_companion = MagicMock()
        components["settings"].ui.start_minimized = True
        components["settings"].first_run = False  # 非首次 → 真正最小化
        with (
            patch("silo.app.create_app", return_value=fake_app),
            patch("silo.platform.crash_reporter.install_crash_handler"),
            patch("silo.app._ensure_initialized", return_value=components["settings"]),
            patch("silo.app._ensure_wechat_for_refresh"),
            patch("silo.app._ensure_llm_backend_running"),
            patch("silo.app.assemble_components", return_value=components),
            patch("silo.platform.companion.apply_companion_config"),
            patch("silo.ui.main_window.MainWindow", return_value=fake_window),
            patch("silo.app_wiring.wire_refresh"),
            patch("silo.app_wiring.setup_single_instance"),
            patch("silo.app_wiring.setup_tray_and_notifications"),
            patch("silo.app_wiring.setup_reminder_service"),
            patch("silo.app_wiring.setup_quit_handler"),
            patch("silo.app._maybe_show_wizard"),
        ):
            rc = appmod.run_app(components["settings"])
        assert rc == 0
        fake_window.showMinimized.assert_called_once()
        fake_window.hide.assert_called_once()


class TestRunHeadless:
    def test_run_headless_assembles(self) -> None:
        """mock threading.Event 避免永久阻塞。"""
        settings = MagicMock()
        fake_event = MagicMock()
        fake_event.wait.return_value = None  # 立即返回
        components = {
            "settings": settings,
            "repo": MagicMock(),
            "data_sources": [],
            "analyzer": MagicMock(),
            "scheduler": MagicMock(),
            "agent": None,
        }
        with (
            patch("silo.app._ensure_initialized", return_value=settings),
            patch("silo.app._ensure_llm_backend_running"),
            patch("silo.app.assemble_components", return_value=components),
            patch("signal.signal"),
            patch("threading.Event", return_value=fake_event),
        ):
            rc = appmod.run_headless(settings)
        assert rc == 0
        components["scheduler"].start.assert_called_once()
