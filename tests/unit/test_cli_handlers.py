"""``silo.cli.*`` handler 层单元测试 (扩充)。

覆盖 (任务 10):
- _common._print_banner
- run.cmd_run: headless / 单实例已运行激活 / 单实例检测失败仍启动 / 正常 run_app
- setup.cmd_setup: auto_setup 失败 / 成功写 config / 首次解密失败非致命 /
  _maybe_auto_configure_ollama (provider 非 none 跳过 / Ollama 不可达 /
  Ollama 可达自动配置 / 有 qwen 优先)
- init.cmd_init: GUI 不可用兜底文本
- todo.cmd_add: 空文本用法 / 正常新增
- instance.cmd_refresh / cmd_stop: 成功 / 异常
- companion.cmd_companion: 无子命令 / status / on-off / install / uninstall / 未知
- config_cmd.cmd_config: 无子命令 / path / list / get 命中 / get 未命中 /
  set 缺参 / set 无效路径 / set 类型转换 (bool/int/float/str) / set 校验失败 / 未知
- upgrade.cmd_upgrade: 无更新 / 有更新拒绝 / 有更新接受 / ImportError 兜底 /
  检查异常 / error
- doctor.cmd_doctor: 正常全绿 / 各检查失败收集 issues / Ollama 不可达
- data: clear-cache (存在/不存在/OSError) / export (db 不存在/正常/空 db) /
  import (缺路径/文件不存在/坏 JSON/正常) / reset (db 不存在/取消确认/--yes 直删/
  --no-backup/正常备份删除/删除失败)
- _data_export / _data_import / _data_reset 直接调用
- parser._format_help_example

策略: monkeypatch 重依赖 (run_app / auto_setup / send_command / check_for_updates /
OnboardingWizard / single_instance / config load/save), 用 tmp_path 隔离文件系统副作用。
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

from silo.cli._common import _print_banner
from silo.cli.companion import cmd_companion
from silo.cli.config_cmd import cmd_config
from silo.cli.data import _data_export, _data_import, _data_reset, cmd_data
from silo.cli.dev import cmd_eval, cmd_test
from silo.cli.doctor import cmd_doctor
from silo.cli.init import cmd_init
from silo.cli.instance import cmd_refresh, cmd_stop
from silo.cli.parser import _format_help_example, build_parser, dispatch
from silo.cli.run import cmd_run
from silo.cli.setup import _maybe_auto_configure_ollama, cmd_setup
from silo.cli.status import cmd_status
from silo.cli.todo import cmd_add
from silo.cli.upgrade import cmd_upgrade


def _ns(**kw) -> argparse.Namespace:
    """构造一个 Namespace, 缺省值与 build_parser 各 subparser 一致。"""
    base = {"cmd": None, "headless": False, "once": False, "verbose": False}
    base.update(kw)
    return argparse.Namespace(**base)


# ---------------------------------------------------------------------------
# _common._print_banner
# ---------------------------------------------------------------------------


class TestPrintBanner:
    def test_prints_version_and_title(self) -> None:
        # _print_banner 的默认 out=sys.stdout 在导入期绑定, capsys 无法捕获;
        # 显式传 sys.stdout (当前被 capsys 替换的版本) 即可。
        buf = io.StringIO()
        _print_banner(out=buf)
        out = buf.getvalue()
        assert "思路 Silo" in out
        assert "=" * 10 in out

    def test_writes_to_given_stream(self) -> None:
        buf = io.StringIO()
        _print_banner(out=buf)
        assert "思路 Silo" in buf.getvalue()


# ---------------------------------------------------------------------------
# run.cmd_run
# ---------------------------------------------------------------------------


class TestCmdRun:
    def test_headless_calls_run_headless(self, capsys) -> None:
        called = {"run_headless": False}

        def fake_run_headless():
            called["run_headless"] = True
            return 0

        with patch("silo.app.run_headless", fake_run_headless):
            rc = cmd_run(_ns(headless=True))
        assert rc == 0
        assert called["run_headless"] is True

    def test_single_instance_running_activates_and_returns_zero(self, capsys) -> None:
        sent = {"cmd": None}

        def fake_send(cmd, port=None):
            sent["cmd"] = cmd

        with (
            patch("silo.platform.single_instance.is_running", return_value=True),
            patch("silo.platform.single_instance.send_command", fake_send),
            patch("silo.core.config.load_settings") as ls,
        ):
            ls.return_value.single_instance_port = 12345
            rc = cmd_run(_ns())
        assert rc == 0
        assert sent["cmd"] == "SHOW"
        out = capsys.readouterr().out
        assert "已激活" in out or "已有实例" in out

    def test_send_command_failure_does_not_block(self, capsys) -> None:
        # is_running=True 但 send_command 抛 → 仍 return 0 (激活分支)
        with (
            patch("silo.platform.single_instance.is_running", return_value=True),
            patch("silo.platform.single_instance.send_command", side_effect=RuntimeError("x")),
            patch("silo.core.config.load_settings") as ls,
        ):
            ls.return_value.single_instance_port = 1
            rc = cmd_run(_ns())
        assert rc == 0

    def test_single_instance_check_exception_falls_through_to_run_app(self) -> None:
        called = {"run_app": False}

        def fake_run_app():
            called["run_app"] = True
            return 7

        with (
            patch("silo.core.config.load_settings", side_effect=RuntimeError("config broken")),
            patch("silo.app.run_app", fake_run_app),
        ):
            rc = cmd_run(_ns())
        assert rc == 7
        assert called["run_app"] is True

    def test_not_running_starts_run_app(self) -> None:
        called = {"run_app": False}

        def fake_run_app():
            called["run_app"] = True
            return 0

        with (
            patch("silo.platform.single_instance.is_running", return_value=False),
            patch("silo.core.config.load_settings") as ls,
            patch("silo.app.run_app", fake_run_app),
        ):
            ls.return_value.single_instance_port = 1
            rc = cmd_run(_ns())
        assert rc == 0
        assert called["run_app"] is True


# ---------------------------------------------------------------------------
# setup.cmd_setup + _maybe_auto_configure_ollama
# ---------------------------------------------------------------------------


def _ok_result():
    from silo.datasources.wechat.auto_setup import SetupResult

    r = SetupResult()
    r.ok = True
    r.key_hex = "abcd" * 16
    r.db_dir = "/tmp/wx"
    r.wxid = "wxid_test"
    r.elapsed_seconds = 1.2
    return r


class TestCmdSetup:
    def test_setup_failure_returns_one(self, capsys) -> None:
        from silo.datasources.wechat.auto_setup import SetupResult

        fail = SetupResult()
        fail.ok = False
        fail.error = "未找到微信"
        with patch("silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=fail):
            rc = cmd_setup(_ns())
        assert rc == 1
        err = capsys.readouterr().err
        assert "配置失败" in err

    def test_setup_success_writes_config_and_decrypts(self, capsys) -> None:
        with (
            patch(
                "silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=_ok_result()
            ),
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
            patch("silo.core.config.DataSourceEntry") as dse,
            patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir") as dec,
            patch("silo.platform.paths.cache_dir") as cd,
            patch("silo.cli.setup._maybe_auto_configure_ollama") as mao,
        ):
            ls.return_value.first_run = True
            ls.return_value.datasources = []
            dse.return_value = MagicMock()
            cd.return_value = Path("/tmp/cache")
            dec_stats = MagicMock(decrypted=5, failed=0, total=5)
            dec.return_value = dec_stats
            rc = cmd_setup(_ns())
        assert rc == 0
        ss.assert_called_once()
        mao.assert_called_once()
        out = capsys.readouterr().out
        assert "配置成功" in out

    def test_setup_config_write_failure_non_fatal(self, capsys) -> None:
        with (
            patch(
                "silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=_ok_result()
            ),
            patch("silo.core.config.load_settings", side_effect=RuntimeError("config io")),
            patch("silo.cli.setup._maybe_auto_configure_ollama"),
            patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir") as dec,
            patch("silo.platform.paths.cache_dir") as cd,
        ):
            cd.return_value = Path("/tmp/cache")
            dec.return_value = MagicMock(decrypted=1, failed=0, total=1)
            rc = cmd_setup(_ns())
        assert rc == 0
        err = capsys.readouterr().err
        assert "写入配置文件失败" in err

    def test_setup_decrypt_failure_non_fatal(self, capsys) -> None:
        with (
            patch(
                "silo.datasources.wechat.auto_setup.auto_setup_wechat", return_value=_ok_result()
            ),
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings"),
            patch("silo.core.config.DataSourceEntry"),
            patch("silo.cli.setup._maybe_auto_configure_ollama"),
            patch(
                "silo.datasources.wechat.db_decryptor.decrypt_db_dir",
                side_effect=RuntimeError("dec"),
            ),
            patch("silo.platform.paths.cache_dir") as cd,
        ):
            ls.return_value.first_run = False
            ls.return_value.datasources = []
            cd.return_value = Path("/tmp/cache")
            rc = cmd_setup(_ns())
        assert rc == 0

    def test_setup_passes_db_dir_and_wxid(self) -> None:
        captured = {}

        def fake_auto(*, db_dir=None, wxid=None, progress=None):
            captured["db_dir"] = db_dir
            captured["wxid"] = wxid
            r = _ok_result()
            return r

        with (
            patch("silo.datasources.wechat.auto_setup.auto_setup_wechat", side_effect=fake_auto),
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings"),
            patch("silo.core.config.DataSourceEntry"),
            patch("silo.cli.setup._maybe_auto_configure_ollama"),
            patch("silo.datasources.wechat.db_decryptor.decrypt_db_dir"),
            patch("silo.platform.paths.cache_dir") as cd,
        ):
            ls.return_value.first_run = False
            ls.return_value.datasources = []
            cd.return_value = Path("/tmp/cache")
            cmd_setup(_ns(db_dir="/custom/db", wxid="wxid_x"))
        assert captured["db_dir"] == "/custom/db"
        assert captured["wxid"] == "wxid_x"


class TestMaybeAutoConfigureOllama:
    def test_skips_when_provider_not_none(self) -> None:
        with patch("silo.core.config.load_settings") as ls:
            from silo.core.config import LLMProvider

            ls.return_value.llm.provider = LLMProvider.OPENAI
            # 不应调用 save_settings
            with patch("silo.core.config.save_settings") as ss:
                _maybe_auto_configure_ollama()
            ss.assert_not_called()

    def test_ollama_unreachable_prints_hint(self, capsys) -> None:
        from silo.core.config import LLMProvider

        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
            patch("urllib.request.urlopen", side_effect=OSError("no host")),
        ):
            ls.return_value.llm.provider = LLMProvider.NONE
            ls.return_value.llm.host = "http://localhost:11434"
            _maybe_auto_configure_ollama()
        ss.assert_not_called()
        out = capsys.readouterr().out
        assert "Ollama" in out

    def test_ollama_reachable_configures_provider(self, capsys) -> None:
        from silo.core.config import LLMProvider

        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(
            return_value=json.dumps(
                {"models": [{"name": "qwen2.5:7b"}, {"name": "llama3"}]}
            ).encode()
        )
        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
            patch("urllib.request.urlopen", return_value=resp),
        ):
            ls.return_value.llm.provider = LLMProvider.NONE
            ls.return_value.llm.host = "http://localhost:11434"
            _maybe_auto_configure_ollama()
        ss.assert_called_once()
        # qwen 优先被选
        assert ls.return_value.llm.model == "qwen2.5:7b"

    def test_ollama_reachable_no_qwen_uses_first(self, capsys) -> None:
        from silo.core.config import LLMProvider

        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(return_value=json.dumps({"models": [{"name": "mistral"}]}).encode())
        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings"),
            patch("urllib.request.urlopen", return_value=resp),
        ):
            ls.return_value.llm.provider = LLMProvider.NONE
            ls.return_value.llm.host = "http://localhost:11434"
            _maybe_auto_configure_ollama()
        assert ls.return_value.llm.model == "mistral"

    def test_ollama_non_200_skips(self) -> None:
        from silo.core.config import LLMProvider

        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 500
        resp.read = MagicMock(return_value=b"")
        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
            patch("urllib.request.urlopen", return_value=resp),
        ):
            ls.return_value.llm.provider = LLMProvider.NONE
            ls.return_value.llm.host = "http://localhost:11434"
            _maybe_auto_configure_ollama()
        ss.assert_not_called()


# ---------------------------------------------------------------------------
# init.cmd_init
# ---------------------------------------------------------------------------


class TestCmdInit:
    def test_gui_unavailable_falls_back_to_text(self, capsys) -> None:
        # OnboardingWizard 抛异常 → 走 except 兜底文本分支
        with patch(
            "silo.ui.dialogs.wizard.OnboardingWizard", side_effect=RuntimeError("no display")
        ):
            rc = cmd_init(_ns())
        assert rc == 0
        err = capsys.readouterr().err
        assert "GUI 向导不可用" in err
        assert "config" in err.lower() or ".toml" in err.lower() or "provider" in err.lower()

    def test_gui_raises_exception_falls_back(self, capsys) -> None:
        with patch("silo.ui.dialogs.wizard.OnboardingWizard", side_effect=ImportError("no qt")):
            rc = cmd_init(_ns())
        assert rc == 0


# ---------------------------------------------------------------------------
# todo.cmd_add
# ---------------------------------------------------------------------------


class TestCmdAdd:
    def test_empty_text_prints_usage(self, capsys) -> None:
        rc = cmd_add(_ns(text=[]))
        assert rc == 1
        assert "用法" in capsys.readouterr().err

    def test_none_text_prints_usage(self, capsys) -> None:
        rc = cmd_add(_ns(text=None))
        assert rc == 1

    def test_normal_add_returns_zero(self, capsys, monkeypatch, tmp_path) -> None:
        result = MagicMock()
        result.added = True
        result.title = "交报告"
        result.priority = 1
        result.due_hint = "明天10点"
        repo = MagicMock()
        repo.__enter__ = MagicMock(return_value=repo)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "silo.db")
        monkeypatch.setattr("silo.core.repository.Repository", lambda db: repo)
        monkeypatch.setattr("silo.core.quick_add.create_quick_todo", lambda *a, **k: result)
        rc = cmd_add(_ns(text=["交报告"], priority="high", due="明天10点"))
        assert rc == 0
        out = capsys.readouterr().out
        assert "已新增" in out
        repo.close.assert_called_once()

    def test_add_not_added_returns_one(self, capsys, monkeypatch, tmp_path) -> None:
        result = MagicMock()
        result.added = False
        result.title = "dup"
        result.priority = 3
        result.due_hint = ""
        repo = MagicMock()
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "silo.db")
        monkeypatch.setattr("silo.core.repository.Repository", lambda db: repo)
        monkeypatch.setattr("silo.core.quick_add.create_quick_todo", lambda *a, **k: result)
        rc = cmd_add(_ns(text=["dup"]))
        assert rc == 1


# ---------------------------------------------------------------------------
# instance.cmd_refresh / cmd_stop
# ---------------------------------------------------------------------------


class TestCmdInstance:
    def test_refresh_success(self, capsys) -> None:
        with patch("silo.platform.single_instance.send_command") as sc:
            rc = cmd_refresh(_ns())
        assert rc == 0
        sc.assert_called_once_with("REFRESH")
        assert "刷新指令" in capsys.readouterr().out

    def test_refresh_failure(self, capsys) -> None:
        with patch("silo.platform.single_instance.send_command", side_effect=RuntimeError("x")):
            rc = cmd_refresh(_ns())
        assert rc == 1
        assert "无法触发刷新" in capsys.readouterr().err

    def test_stop_success(self, capsys) -> None:
        with patch("silo.platform.single_instance.send_command") as sc:
            rc = cmd_stop(_ns())
        assert rc == 0
        sc.assert_called_once_with("QUIT")

    def test_stop_failure(self, capsys) -> None:
        with patch("silo.platform.single_instance.send_command", side_effect=OSError("x")):
            rc = cmd_stop(_ns())
        assert rc == 1


# ---------------------------------------------------------------------------
# companion.cmd_companion
# ---------------------------------------------------------------------------


class TestCmdCompanion:
    def test_no_subcommand_returns_one(self, capsys) -> None:
        rc = cmd_companion(_ns(companion_cmd=None))
        assert rc == 1
        assert "用法" in capsys.readouterr().err

    def test_status_prints_overview(self, capsys) -> None:
        st = {
            "wechat_running": True,
            "wechat_exe": "C:/Weixin.exe",
            "silo_autostart_installed": True,
            "exit_monitor_running": False,
        }
        cfg = MagicMock()
        cfg.launch_wechat_with_silo = True
        cfg.launch_silo_with_wechat = False
        cfg.quit_silo_when_wechat_exits = True
        cfg.close_wechat_with_silo = False
        with (
            patch("silo.platform.companion.companion_status", return_value=st),
            patch("silo.core.config.load_settings") as ls,
        ):
            ls.return_value.wechat_companion = cfg
            rc = cmd_companion(_ns(companion_cmd="status"))
        assert rc == 0
        out = capsys.readouterr().out
        assert "微信 ↔ Silo 联动状态" in out

    def test_on_toggles_setting(self, capsys) -> None:
        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
        ):
            ls.return_value.wechat_companion = MagicMock(launch_wechat_with_silo=False)
            rc = cmd_companion(_ns(companion_cmd="on"))
        assert rc == 0
        assert ls.return_value.wechat_companion.launch_wechat_with_silo is True
        ss.assert_called_once()

    def test_off_toggles_setting(self, capsys) -> None:
        with (
            patch("silo.core.config.load_settings") as ls,
            patch("silo.core.config.save_settings") as ss,
        ):
            ls.return_value.wechat_companion = MagicMock(launch_wechat_with_silo=True)
            rc = cmd_companion(_ns(companion_cmd="off"))
        assert rc == 0
        assert ls.return_value.wechat_companion.launch_wechat_with_silo is False

    def test_install_success(self, capsys) -> None:
        with patch("silo.platform.companion.install_silo_follows_wechat", return_value=True):
            rc = cmd_companion(_ns(companion_cmd="install"))
        assert rc == 0

    def test_install_failure(self, capsys) -> None:
        with patch("silo.platform.companion.install_silo_follows_wechat", return_value=False):
            rc = cmd_companion(_ns(companion_cmd="install"))
        assert rc == 1

    def test_uninstall_success(self, capsys) -> None:
        with patch("silo.platform.companion.uninstall_silo_follows_wechat", return_value=True):
            rc = cmd_companion(_ns(companion_cmd="uninstall"))
        assert rc == 0

    def test_uninstall_failure(self, capsys) -> None:
        with patch("silo.platform.companion.uninstall_silo_follows_wechat", return_value=False):
            rc = cmd_companion(_ns(companion_cmd="uninstall"))
        assert rc == 1

    def test_unknown_subcommand(self, capsys) -> None:
        rc = cmd_companion(_ns(companion_cmd="bogus"))
        assert rc == 1
        assert "未知子命令" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# config_cmd.cmd_config
# ---------------------------------------------------------------------------


class TestCmdConfig:
    def test_no_subcommand(self, capsys) -> None:
        rc = cmd_config(_ns(config_cmd=None))
        assert rc == 1
        assert "用法" in capsys.readouterr().err

    def test_path(self, capsys) -> None:
        with patch("silo.platform.paths.config_path", return_value=Path("/x/config.toml")):
            rc = cmd_config(_ns(config_cmd="path"))
        assert rc == 0
        assert "config.toml" in capsys.readouterr().out

    def test_list(self, capsys) -> None:
        settings = MagicMock()
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.core.config.iter_flat", return_value=[("a.b", 1), ("c", "x")]),
        ):
            rc = cmd_config(_ns(config_cmd="list"))
        assert rc == 0
        out = capsys.readouterr().out
        assert "a.b = 1" in out
        assert "c = x" in out

    def test_get_hit(self, capsys) -> None:
        with (
            patch("silo.core.config.load_settings"),
            patch("silo.core.config.iter_flat", return_value=[("x", "val"), ("y", 2)]),
        ):
            rc = cmd_config(_ns(config_cmd="get", key="x"))
        assert rc == 0
        assert "val" in capsys.readouterr().out

    def test_get_missing_key_arg(self, capsys) -> None:
        with patch("silo.core.config.load_settings"):
            rc = cmd_config(_ns(config_cmd="get", key=None))
        assert rc == 1
        assert "缺少 key" in capsys.readouterr().err

    def test_get_not_found(self, capsys) -> None:
        with (
            patch("silo.core.config.load_settings"),
            patch("silo.core.config.iter_flat", return_value=[("a", 1)]),
        ):
            rc = cmd_config(_ns(config_cmd="get", key="zzz"))
        assert rc == 1
        assert "未找到" in capsys.readouterr().err

    def test_set_missing_args(self, capsys) -> None:
        rc = cmd_config(_ns(config_cmd="set", key=None, value=None))
        assert rc == 1
        assert "用法" in capsys.readouterr().err

    def test_set_invalid_path(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"llm": {"provider": "ollama"}}
        with patch("silo.core.config.load_settings", return_value=settings):
            rc = cmd_config(_ns(config_cmd="set", key="nonexistent.path", value="x"))
        assert rc == 1
        assert "无效路径" in capsys.readouterr().err

    def test_set_invalid_last_segment(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"llm": {"provider": "ollama"}}
        with patch("silo.core.config.load_settings", return_value=settings):
            rc = cmd_config(_ns(config_cmd="set", key="llm.bogus", value="x"))
        assert rc == 1

    def test_set_int_conversion(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"ui": {"font_size": 12}}
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.core.config.SiloSettings") as SS,
            patch("silo.core.config.save_settings") as ss,
        ):
            SS.return_value = MagicMock()
            rc = cmd_config(_ns(config_cmd="set", key="ui.font_size", value="16"))
        assert rc == 0
        ss.assert_called_once()

    def test_set_bool_conversion(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"a": {"flag": True}}
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.core.config.SiloSettings"),
            patch("silo.core.config.save_settings"),
        ):
            rc = cmd_config(_ns(config_cmd="set", key="a.flag", value="false"))
        assert rc == 0

    def test_set_float_conversion(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"a": {"ratio": 1.5}}
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.core.config.SiloSettings"),
            patch("silo.core.config.save_settings"),
        ):
            rc = cmd_config(_ns(config_cmd="set", key="a.ratio", value="2.5"))
        assert rc == 0

    def test_set_validation_failure(self, capsys) -> None:
        settings = MagicMock()
        settings.model_dump.return_value = {"a": {"x": "str"}}
        with (
            patch("silo.core.config.load_settings", return_value=settings),
            patch("silo.core.config.SiloSettings", side_effect=ValueError("bad")),
        ):
            rc = cmd_config(_ns(config_cmd="set", key="a.x", value="y"))
        assert rc == 1
        assert "校验失败" in capsys.readouterr().err

    def test_unknown_subcommand(self, capsys) -> None:
        rc = cmd_config(_ns(config_cmd="bogus"))
        assert rc == 1
        assert "未知子命令" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# upgrade.cmd_upgrade
# ---------------------------------------------------------------------------


class TestCmdUpgrade:
    def test_no_update_available(self, capsys) -> None:
        result = MagicMock()
        result.error = None
        result.available = False
        result.latest = None
        with patch("silo.platform.updater.check_for_updates", return_value=result):
            rc = cmd_upgrade(_ns())
        assert rc == 0
        assert "最新版本" in capsys.readouterr().out

    def test_error_returns_one(self, capsys) -> None:
        result = MagicMock()
        result.error = "网络错误"
        with patch("silo.platform.updater.check_for_updates", return_value=result):
            rc = cmd_upgrade(_ns())
        assert rc == 1
        assert "网络错误" in capsys.readouterr().err

    def test_update_available_user_declines(self, capsys, monkeypatch) -> None:
        result = MagicMock()
        result.error = None
        result.available = True
        result.latest.version = "5.0.0"
        result.latest.released_at = "2024-01-01"
        result.latest.notes = "fixes"
        monkeypatch.setattr("builtins.input", lambda *a: "n")
        with patch("silo.platform.updater.check_for_updates", return_value=result):
            rc = cmd_upgrade(_ns())
        assert rc == 0
        assert "已取消" in capsys.readouterr().out

    def test_update_available_user_accepts(self, capsys, monkeypatch) -> None:
        result = MagicMock()
        result.error = None
        result.available = True
        result.latest.version = "5.0.0"
        result.latest.released_at = "2024-01-01"
        result.latest.notes = "fixes"
        monkeypatch.setattr("builtins.input", lambda *a: "y")
        with (
            patch("silo.platform.updater.check_for_updates", return_value=result),
            patch("silo.platform.updater.apply_update", return_value=Path("/tmp/silo-setup.exe")),
        ):
            rc = cmd_upgrade(_ns())
        assert rc == 0
        assert "已下载" in capsys.readouterr().out

    def test_import_error_fallback(self, capsys) -> None:
        with patch(
            "silo.platform.updater.check_for_updates", side_effect=ImportError("no updater")
        ):
            rc = cmd_upgrade(_ns())
        assert rc == 0
        out = capsys.readouterr().out
        assert "Releases" in out or "手动下载" in out

    def test_generic_exception_returns_one(self, capsys) -> None:
        with patch("silo.platform.updater.check_for_updates", side_effect=RuntimeError("boom")):
            rc = cmd_upgrade(_ns())
        assert rc == 1


# ---------------------------------------------------------------------------
# doctor.cmd_doctor
# ---------------------------------------------------------------------------


class TestCmdDoctor:
    def _patch_all_green(self, monkeypatch) -> None:
        settings = MagicMock()
        settings.llm.provider.value = "ollama"
        settings.datasources = []
        settings.validate_runtime.return_value = []
        settings.llm.host = "http://localhost:11434"
        from silo.core.config import LLMProvider

        settings.llm.provider = LLMProvider.NONE  # 跳过 Ollama 连通性分支
        monkeypatch.setattr("silo.core.config.load_settings", lambda: settings)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: Path("/no/silo.db"))
        monkeypatch.setattr("silo.datasources.registry.load_builtin_backends", lambda: None)
        monkeypatch.setattr("silo.datasources.registry.registry.all", lambda: {})
        monkeypatch.setattr(
            "silo.datasources.wechat.wxkey_backend.is_wxkey_available", lambda: True
        )
        monkeypatch.setattr(
            "silo.datasources.wechat.wxkey_backend.find_wxkey", lambda: Path("/x.dll")
        )
        monkeypatch.setattr("silo.datasources.wechat.rust_bridge.backend_health", lambda: {})
        monkeypatch.setattr("silo.platform.single_instance.is_running", lambda p: False)
        monkeypatch.setattr("silo.platform.paths.app_data_dir", lambda: Path("/tmp"))
        # disk_usage: cmd_doctor 用 ``import shutil as _shutil`` 再 _shutil.disk_usage
        import shutil

        monkeypatch.setattr(shutil, "disk_usage", lambda p: MagicMock(free=100 * 1024**3))
        monkeypatch.setattr(
            "silo.platform.companion.companion_status",
            lambda: {
                "wechat_running": False,
                "wechat_exe": None,
                "silo_autostart_installed": False,
                "exit_monitor_running": False,
            },
        )
        # litellm 导入期会触发网络遥测导致超时; 预塞 sys.modules 让内联 import 拿到 mock
        monkeypatch.setitem(sys.modules, "litellm", MagicMock())
        # PySide6 真实 import 也可能很慢; 用 mock 避免副作用
        if "PySide6" in sys.modules:
            monkeypatch.setattr("PySide6.__version__", "9.9.9", raising=False)
        else:
            fake_qt = MagicMock()
            fake_qt.__version__ = "9.9.9"
            monkeypatch.setitem(sys.modules, "PySide6", fake_qt)

    def test_all_green_returns_zero(self, capsys, monkeypatch) -> None:
        self._patch_all_green(monkeypatch)
        rc = cmd_doctor(_ns())
        assert rc == 0
        out = capsys.readouterr().out
        assert "一切就绪" in out

    def test_config_load_failure_collected_as_issue(self, capsys, monkeypatch) -> None:
        self._patch_all_green(monkeypatch)
        with patch("silo.core.config.load_settings", side_effect=RuntimeError("bad config")):
            rc = cmd_doctor(_ns())
        assert rc == 1
        out = capsys.readouterr().out
        assert "发现问题" in out

    def test_db_integrity_check_failure(self, capsys, monkeypatch, tmp_path) -> None:
        self._patch_all_green(monkeypatch)
        # 创建一个损坏的 db 文件让 integrity_check 失败 (实际是非 sqlite 内容)
        bad_db = tmp_path / "silo.db"
        bad_db.write_bytes(b"not a database")
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: bad_db)
        rc = cmd_doctor(_ns())
        assert rc == 1

    def test_ollama_unreachable_when_provider_ollama(self, capsys, monkeypatch) -> None:
        self._patch_all_green(monkeypatch)
        from silo.core.config import LLMProvider

        settings = MagicMock()
        settings.llm.provider = LLMProvider.OLLAMA
        settings.llm.host = "http://localhost:11434"
        settings.llm.model = "qwen2.5:7b"
        settings.datasources = []
        settings.validate_runtime.return_value = []
        monkeypatch.setattr("silo.core.config.load_settings", lambda: settings)
        with patch("urllib.request.urlopen", side_effect=OSError("no ollama")):
            rc = cmd_doctor(_ns())
        assert rc == 1
        out = capsys.readouterr().out
        assert "Ollama 不可达" in out

    def test_disk_low_space_warning(self, capsys, monkeypatch) -> None:
        self._patch_all_green(monkeypatch)
        import shutil

        monkeypatch.setattr(shutil, "disk_usage", lambda p: MagicMock(free=0.5 * 1024**3))
        rc = cmd_doctor(_ns())
        assert rc == 1


# ---------------------------------------------------------------------------
# data: clear-cache / export / import / reset
# ---------------------------------------------------------------------------


class TestCmdData:
    def test_no_subcommand(self, capsys) -> None:
        rc = cmd_data(_ns(data_cmd=None))
        assert rc == 1

    def test_clear_cache_missing_dir(self, capsys, monkeypatch, tmp_path) -> None:
        cache = tmp_path / "nocache"
        monkeypatch.setattr("silo.platform.paths.cache_dir", lambda: cache)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "x.db")
        rc = cmd_data(_ns(data_cmd="clear-cache"))
        assert rc == 0

    def test_clear_cache_existing(self, capsys, monkeypatch, tmp_path) -> None:
        cache = tmp_path / "cache"
        cache.mkdir()
        (cache / "a.txt").write_text("x")
        monkeypatch.setattr("silo.platform.paths.cache_dir", lambda: cache)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "x.db")
        rc = cmd_data(_ns(data_cmd="clear-cache"))
        assert rc == 0
        assert "已清除缓存" in capsys.readouterr().out
        assert cache.exists()  # 重建

    def test_clear_cache_oserror(self, capsys, monkeypatch, tmp_path) -> None:
        cache = tmp_path / "cache"
        cache.mkdir()
        monkeypatch.setattr("silo.platform.paths.cache_dir", lambda: cache)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "x.db")
        import shutil

        with patch.object(shutil, "rmtree", side_effect=OSError("busy")):
            rc = cmd_data(_ns(data_cmd="clear-cache"))
        assert rc == 1

    def test_unknown_subcommand(self, capsys, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr("silo.platform.paths.cache_dir", lambda: tmp_path)
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "x.db")
        rc = cmd_data(_ns(data_cmd="bogus"))
        assert rc == 1


class TestDataExport:
    def test_db_missing_returns_one(self, capsys, tmp_path) -> None:
        rc = _data_export(tmp_path / "missing.db")
        assert rc == 1
        assert "数据库不存在" in capsys.readouterr().err

    def test_export_empty_db(self, capsys, tmp_path) -> None:
        # 真实空 sqlite db
        import sqlite3
        from contextlib import closing

        db = tmp_path / "silo.db"
        with closing(sqlite3.connect(str(db))) as conn:
            conn.execute("CREATE TABLE state (key TEXT PRIMARY KEY, value TEXT)")
        rc = _data_export(db)
        assert rc == 0
        out = capsys.readouterr().out
        assert "已导出" in out
        # 生成了 export 文件
        exports = list(tmp_path.glob("silo-export-*.json"))
        assert len(exports) == 1


class TestDataImport:
    def test_missing_path_arg(self, capsys) -> None:
        rc = _data_import(None)
        assert rc == 1
        assert "缺少" in capsys.readouterr().err

    def test_file_not_exists(self, capsys, tmp_path) -> None:
        rc = _data_import(str(tmp_path / "no.json"))
        assert rc == 1
        assert "文件不存在" in capsys.readouterr().err

    def test_bad_json(self, capsys, tmp_path) -> None:
        f = tmp_path / "bad.json"
        f.write_text("{not json")
        rc = _data_import(str(f))
        assert rc == 1
        assert "JSON" in capsys.readouterr().err

    def test_import_valid_file(self, capsys, tmp_path, monkeypatch) -> None:
        f = tmp_path / "in.json"
        data = {
            "todos": [{"fingerprint": "fp1", "title": "t"}],
            "pending_files": [{"fingerprint": "fp2", "file_name": "x.pdf"}],
        }
        f.write_text(json.dumps(data), encoding="utf-8")
        repo = MagicMock()
        repo.add_todo.return_value = True
        repo.add_pending_file.return_value = True
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: tmp_path / "silo.db")
        monkeypatch.setattr("silo.core.repository.Repository", lambda db: repo)
        rc = _data_import(str(f))
        assert rc == 0
        assert "导入完成" in capsys.readouterr().out
        repo.close.assert_called_once()


class TestDataReset:
    def test_db_missing_returns_zero(self, capsys, tmp_path) -> None:
        rc = _data_reset(tmp_path / "no.db", yes=True, no_backup=True)
        assert rc == 0
        assert "无需重置" in capsys.readouterr().out

    def test_yes_flag_deletes_without_prompt(self, capsys, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        rc = _data_reset(db, yes=True, no_backup=True)
        assert rc == 0
        assert not db.exists()

    def test_interactive_cancel_wrong_confirm(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        monkeypatch.setattr("builtins.input", lambda *a: "no")
        rc = _data_reset(db, yes=False, no_backup=True)
        assert rc == 1
        assert db.exists()  # 未删

    def test_interactive_correct_confirm(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        monkeypatch.setattr("builtins.input", lambda *a: "DELETE")
        rc = _data_reset(db, yes=False, no_backup=True)
        assert rc == 0
        assert not db.exists()

    def test_interactive_eof_cancels(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        with patch("builtins.input", side_effect=EOFError):
            rc = _data_reset(db, yes=False, no_backup=True)
        assert rc == 1

    def test_backup_created_then_delete(self, capsys, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"content")
        rc = _data_reset(db, yes=True, no_backup=False)
        assert rc == 0
        assert not db.exists()
        backups = list(tmp_path.glob("silo.backup-*.db"))
        assert len(backups) == 1

    def test_backup_failure_force(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        import shutil

        inputs = iter(["FORCE"])

        def fake_input(*a):
            return next(inputs)

        monkeypatch.setattr("builtins.input", fake_input)
        with patch.object(shutil, "copy2", side_effect=OSError("disk")):
            rc = _data_reset(db, yes=True, no_backup=False)
        assert rc == 0
        assert not db.exists()

    def test_backup_failure_cancel(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        import shutil

        monkeypatch.setattr("builtins.input", lambda *a: "no")
        with patch.object(shutil, "copy2", side_effect=OSError("disk")):
            rc = _data_reset(db, yes=True, no_backup=False)
        assert rc == 1
        assert db.exists()

    def test_delete_failure_returns_one(self, capsys, monkeypatch, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        with patch("pathlib.Path.unlink", side_effect=OSError("locked")):
            rc = _data_reset(db, yes=True, no_backup=True)
        assert rc == 1

    def test_cleans_wal_shm_sidecars(self, tmp_path) -> None:
        db = tmp_path / "silo.db"
        db.write_bytes(b"x")
        (tmp_path / "silo.db-wal").write_bytes(b"w")
        (tmp_path / "silo.db-shm").write_bytes(b"s")
        rc = _data_reset(db, yes=True, no_backup=True)
        assert rc == 0
        assert not (tmp_path / "silo.db-wal").exists()
        assert not (tmp_path / "silo.db-shm").exists()


# ---------------------------------------------------------------------------
# status.cmd_status
# ---------------------------------------------------------------------------


class TestCmdStatus:
    def test_runs_with_db_failure(self, capsys, monkeypatch) -> None:
        # db 不存在 → Repository 抛 → 兜底 "(数据库未初始化)"
        monkeypatch.setattr("silo.platform.paths.app_data_dir", lambda: Path("/tmp"))
        monkeypatch.setattr("silo.platform.paths.db_path", lambda: Path("/no/silo.db"))
        rc = cmd_status(_ns())
        assert rc == 0
        out = capsys.readouterr().out
        assert "思路 Silo 状态" in out


# ---------------------------------------------------------------------------
# parser helpers
# ---------------------------------------------------------------------------


class TestParserHelpers:
    def test_format_help_example_returns_str(self) -> None:
        s = _format_help_example()
        assert isinstance(s, str)
        assert len(s) > 0

    def test_build_parser_has_all_subcommands(self) -> None:
        parser = build_parser()
        for cmd in [
            "init",
            "status",
            "refresh",
            "stop",
            "doctor",
            "add",
            "setup",
            "data",
            "eval",
            "test",
            "config",
            "companion",
            "upgrade",
        ]:
            args = parser.parse_args([cmd])
            assert args.cmd == cmd

    def test_dispatch_unknown_cmd_falls_back(self, capsys) -> None:
        # cmd=None → dispatch 应走 cmd_run 分支 (mock run_app)
        parser = build_parser()
        args = parser.parse_args([])
        with (
            patch("silo.platform.single_instance.is_running", return_value=False),
            patch("silo.core.config.load_settings") as ls,
            patch("silo.app.run_app", return_value=0),
        ):
            ls.return_value.single_instance_port = 1
            rc = dispatch(args)
        assert rc == 0


# ---------------------------------------------------------------------------
# dev.cmd_test / cmd_eval
# ---------------------------------------------------------------------------


class TestCmdTest:
    @staticmethod
    def _marker(cmd_list: list[str]) -> str | None:
        """从 cmd_list 提取 marker (-m 后的值), 无则 None。

        cmd_list 形如 [py, "-m", "pytest", "-m", "marker..."]; 第一个 -m 是
        "运行模块 pytest", 第二个 -m 才是 marker。仅当存在第二个 -m 时才返回。
        """
        m_indices = [i for i, v in enumerate(cmd_list) if v == "-m"]
        if len(m_indices) < 2:
            return None
        last = m_indices[-1]
        return cmd_list[last + 1] if last + 1 < len(cmd_list) else None

    def test_runs_pytest_and_returns_its_code(self, capsys, monkeypatch) -> None:
        called = {"cmd": None}

        def fake_call(cmd_list):
            called["cmd"] = cmd_list
            return 0

        monkeypatch.setattr("subprocess.call", fake_call)
        rc = cmd_test(_ns(quick=True, llm=False))
        assert rc == 0
        cmd = called["cmd"]
        assert cmd[0:3] == [sys.executable, "-m", "pytest"]
        # quick + 非 llm → marker "not slow and not llm"
        marker = self._marker(cmd)
        assert marker is not None
        assert "not slow" in marker
        assert "not llm" in marker

    def test_no_quick_no_llm_marker(self, monkeypatch) -> None:
        called = {"cmd": None}

        def fake_call(cmd_list):
            called["cmd"] = cmd_list
            return 7

        monkeypatch.setattr("subprocess.call", fake_call)
        rc = cmd_test(_ns(quick=False, llm=False))
        assert rc == 7
        marker = self._marker(called["cmd"])
        assert marker == "not llm"

    def test_llm_flag_no_marker(self, monkeypatch) -> None:
        called = {"cmd": None}
        monkeypatch.setattr("subprocess.call", lambda c: (called.__setitem__("cmd", c), 0)[1])
        rc = cmd_test(_ns(quick=False, llm=True))
        assert rc == 0
        # quick=False + llm=True → 无 marker (只剩第一个 -m pytest)
        assert self._marker(called["cmd"]) is None


class TestCmdEval:
    def test_missing_dataset_returns_two(self, tmp_path, capsys) -> None:
        missing = tmp_path / "no.jsonl"
        rc = cmd_eval(argparse.Namespace(dataset=str(missing), real=False, fail_under=0.0))
        assert rc == 2
        assert "评测数据集不存在" in capsys.readouterr().err

    def test_rule_baseline_success(self, capsys, monkeypatch, tmp_path) -> None:
        ds = tmp_path / "ds.jsonl"
        ds.write_text("[]")
        report = MagicMock()
        report.total_cases = 3
        report.f1 = 1.0
        with (
            patch("silo.llm.eval.DEFAULT_DATASET", ds),
            patch("silo.llm.eval.evaluate_all", return_value=report),
            patch("silo.llm.eval.format_report", return_value="REPORT"),
            patch("silo.cli.dev._rule_baseline_extract") as rb,
        ):
            rb.side_effect = lambda case: []
            rc = cmd_eval(argparse.Namespace(dataset=None, real=False, fail_under=0.0))
        assert rc == 0
        out = capsys.readouterr().out
        assert "规则兜底基线" in out

    def test_real_mode_uses_real_extractor(self, capsys, monkeypatch, tmp_path) -> None:
        ds = tmp_path / "ds.jsonl"
        ds.write_text("[]")
        report = MagicMock()
        report.total_cases = 1
        report.f1 = 0.9
        with (
            patch("silo.llm.eval.DEFAULT_DATASET", ds),
            patch("silo.llm.eval.evaluate_all", return_value=report),
            patch("silo.llm.eval.format_report", return_value="R"),
            patch("silo.cli.dev._real_llm_extract") as rl,
        ):
            rl.side_effect = lambda case: []
            rc = cmd_eval(argparse.Namespace(dataset=None, real=True, fail_under=0.8))
        assert rc == 0
        assert "真实 LLM" in capsys.readouterr().out

    def test_empty_dataset_returns_two(self, capsys, tmp_path) -> None:
        ds = tmp_path / "ds.jsonl"
        ds.write_text("[]")
        report = MagicMock()
        report.total_cases = 0
        report.f1 = 0.0
        with (
            patch("silo.llm.eval.DEFAULT_DATASET", ds),
            patch("silo.llm.eval.evaluate_all", return_value=report),
            patch("silo.llm.eval.format_report", return_value="R"),
            patch("silo.cli.dev._rule_baseline_extract", side_effect=lambda c: []),
        ):
            rc = cmd_eval(argparse.Namespace(dataset=None, real=False, fail_under=0.0))
        assert rc == 2
        assert "为空" in capsys.readouterr().err

    def test_fail_under_threshold_returns_one(self, capsys, tmp_path) -> None:
        ds = tmp_path / "ds.jsonl"
        ds.write_text("[]")
        report = MagicMock()
        report.total_cases = 5
        report.f1 = 0.5
        with (
            patch("silo.llm.eval.DEFAULT_DATASET", ds),
            patch("silo.llm.eval.evaluate_all", return_value=report),
            patch("silo.llm.eval.format_report", return_value="R"),
            patch("silo.cli.dev._rule_baseline_extract", side_effect=lambda c: []),
        ):
            rc = cmd_eval(argparse.Namespace(dataset=None, real=False, fail_under=0.95))
        assert rc == 1
        out = capsys.readouterr().out
        assert "低于门槛" in out


class TestDevHelpers:
    """dev.py 的内部 helper (_case_to_window / _extract_case) 走真实 Analyzer,
    难以纯单元测试; 这里覆盖 _case_to_window 的纯转换逻辑。"""

    def test_case_to_window_converts_messages(self) -> None:
        from silo.cli.dev import _case_to_window

        case = MagicMock()
        case.id = "c1"
        case.chat_display = "工作群"
        case.is_group = True
        case.messages = [
            {"text": "明天交报告", "sender": "boss", "ts": 100},
            {"text": "收到", "sender": "me", "ts": 101},
        ]
        win = _case_to_window(case)
        assert win.chat_id == "eval:c1"
        assert win.chat_display == "工作群"
        assert win.is_group is True
        assert len(win.messages) == 2
        assert win.messages[0].text == "明天交报告"
        assert win.messages[0].sender_display == "boss"
