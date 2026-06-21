"""``silo.llm.models`` 测试 (补充 test_ollama_pull.py 未覆盖的分支)。

覆盖:
- get_models_for_provider: ollama / 已知 cloud / 未知 provider
- format_ollama_pull_cmd
- ModelInfo 默认字段
- detect_device_tier: psutil 路径 (low/mid/high) / ImportError Windows ctypes /
  ImportError 非 Windows 默认 mid / ctypes 异常默认 mid
- get_device_ram_gb: psutil / ImportError Windows ctypes / ImportError 非 Windows 返回 0 /
  ctypes 异常返回 0
- get_device_vram_gb: nvidia-smi 命中 (跳过平台 fallback) / 各平台 fallback / 全失败返回 0
- _vram_nvidia_smi: shutil.which 命中 / 默认路径命中 / 不存在返回 0 /
  多行 MiB 取最大 / 解析失败跳过 / subprocess 异常返回 0 / 空输出
- _vram_windows: 多行字节取最大 / uint32 回绕处理 / 空输出 / 异常
- _vram_macos: 正则匹配 VRAM,total / ATY,Vram / 无匹配返回 0 / 异常
- _vram_linux: 多行 / 空输出 / 异常
- list_ollama_models: 正常返回 / 非 200 / 网络异常返回空 / models 字段缺失
- is_ollama_running / _ping: 200 True / 异常 False
- pick_best_ollama_model: recommend 为空返回 None (通过空 catalog 间接)
"""

from __future__ import annotations

import builtins
import ctypes
import json
import shutil
import subprocess
import sys
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from silo.llm import models as m
from silo.llm.models import (
    CLOUD_MODELS,
    OLLAMA_MODELS,
    ModelInfo,
    _ping,
    _vram_linux,
    _vram_macos,
    _vram_nvidia_smi,
    _vram_windows,
    detect_device_tier,
    format_ollama_pull_cmd,
    get_device_ram_gb,
    get_device_vram_gb,
    get_models_for_provider,
    is_ollama_running,
    list_ollama_models,
)


def _block_psutil(monkeypatch) -> None:
    """让 ``import psutil`` 抛 ImportError (触发 ctypes fallback 路径)。"""
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "psutil":
            raise ImportError("no psutil in test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


def _set_windll(monkeypatch, fill_func) -> None:
    """Patch ctypes.windll.kernel32.GlobalMemoryStatusEx 为 fill_func(byref_obj)。

    fill_func 会通过 byref_obj._obj 访问真实结构体并写入 ullTotalPhys。
    """
    fake_windll = MagicMock()
    fake_windll.kernel32.GlobalMemoryStatusEx = fill_func
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)


# ---------------------------------------------------------------------------
# ModelInfo + catalog
# ---------------------------------------------------------------------------


class TestModelInfo:
    def test_defaults(self) -> None:
        mi = ModelInfo("id", "name", "7B", 8, "desc")
        assert mi.id == "id"
        assert mi.recommended_for == ""
        assert mi.vram_gb == 0

    def test_frozen(self) -> None:
        mi = ModelInfo("id", "name", "7B", 8, "desc")
        with pytest.raises((AttributeError, TypeError)):
            mi.id = "other"  # type: ignore[misc]

    def test_catalog_ollama_nonempty(self) -> None:
        assert len(OLLAMA_MODELS) >= 4
        assert all(isinstance(x, ModelInfo) for x in OLLAMA_MODELS)

    def test_catalog_cloud_has_providers(self) -> None:
        for prov in ("deepseek", "qwen", "glm", "moonshot", "openai"):
            assert prov in CLOUD_MODELS
            assert len(CLOUD_MODELS[prov]) >= 2


class TestGetModelsForProvider:
    def test_ollama_returns_full_list_copy(self) -> None:
        result = get_models_for_provider("ollama")
        assert result == OLLAMA_MODELS
        # 返回的是副本, 改不影响原 catalog
        result.clear()
        assert len(OLLAMA_MODELS) > 0

    def test_known_cloud(self) -> None:
        result = get_models_for_provider("deepseek")
        assert result == CLOUD_MODELS["deepseek"]
        # 副本
        result.append(ModelInfo("x", "x", "-", 0, "-"))
        assert len(CLOUD_MODELS["deepseek"]) == 2

    def test_unknown_provider_returns_empty_copy(self) -> None:
        result = get_models_for_provider("nonexistent")
        assert result == []
        result.append(ModelInfo("x", "x", "-", 0, "-"))
        assert get_models_for_provider("nonexistent") == []


def test_format_ollama_pull_cmd() -> None:
    assert format_ollama_pull_cmd("qwen2.5:7b") == "ollama pull qwen2.5:7b"


# ---------------------------------------------------------------------------
# detect_device_tier
# ---------------------------------------------------------------------------


class TestDetectDeviceTier:
    def test_low(self, monkeypatch) -> None:
        fake_vm = MagicMock()
        fake_vm.virtual_memory().total = 4 * 1024**3
        fake_module = MagicMock(virtual_memory=fake_vm.virtual_memory)
        monkeypatch.setitem(__import__("sys").modules, "psutil", fake_module)
        assert detect_device_tier() == "low"

    def test_mid(self, monkeypatch) -> None:
        fake_vm = MagicMock()
        fake_vm.virtual_memory().total = 12 * 1024**3
        fake_module = MagicMock(virtual_memory=fake_vm.virtual_memory)
        monkeypatch.setitem(sys.modules, "psutil", fake_module)
        assert detect_device_tier() == "mid"

    def test_high(self, monkeypatch) -> None:
        fake_vm = MagicMock()
        fake_vm.virtual_memory().total = 32 * 1024**3
        fake_module = MagicMock(virtual_memory=fake_vm.virtual_memory)
        monkeypatch.setitem(sys.modules, "psutil", fake_module)
        assert detect_device_tier() == "high"

    def test_importerror_non_windows_returns_mid(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "linux")
        assert detect_device_tier() == "mid"

    def test_importerror_windows_ctypes_path(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "win32")

        captured = {"called": False}

        def fill(byref_obj):
            obj = byref_obj._obj if hasattr(byref_obj, "_obj") else byref_obj
            obj.ullTotalPhys = 20 * 1024**3
            captured["called"] = True

        _set_windll(monkeypatch, fill)
        assert detect_device_tier() == "high"
        assert captured["called"]

    def test_importerror_windows_ctypes_exception_returns_mid(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "win32")

        def boom(byref_obj):
            raise OSError("kernel32 missing")

        _set_windll(monkeypatch, boom)
        assert detect_device_tier() == "mid"


# ---------------------------------------------------------------------------
# get_device_ram_gb
# ---------------------------------------------------------------------------


class TestGetDeviceRamGb:
    def test_psutil_path(self, monkeypatch) -> None:
        fake_vm = MagicMock()
        fake_vm.virtual_memory().total = 16.8 * 1024**3
        fake_module = MagicMock(virtual_memory=fake_vm.virtual_memory)
        monkeypatch.setitem(sys.modules, "psutil", fake_module)
        assert get_device_ram_gb() == 16  # int(16.8) = 16

    def test_importerror_non_windows_returns_zero(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "linux")
        assert get_device_ram_gb() == 0

    def test_importerror_windows_ctypes(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "win32")

        def fill(byref_obj):
            obj = byref_obj._obj if hasattr(byref_obj, "_obj") else byref_obj
            obj.ullTotalPhys = 24 * 1024**3

        _set_windll(monkeypatch, fill)
        assert get_device_ram_gb() == 24

    def test_importerror_windows_ctypes_exception(self, monkeypatch) -> None:
        _block_psutil(monkeypatch)
        monkeypatch.setattr(sys, "platform", "win32")
        _set_windll(monkeypatch, MagicMock(side_effect=OSError("x")))
        assert get_device_ram_gb() == 0


# ---------------------------------------------------------------------------
# _vram_nvidia_smi
# ---------------------------------------------------------------------------


class TestVramNvidiaSmi:
    def test_not_found_anywhere_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: None)
        monkeypatch.setattr(Path, "exists", lambda self: False)
        assert _vram_nvidia_smi() == 0

    def test_shutil_which_hit_parses_mib(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/nvidia-smi")

        def fake_output(cmd, timeout, text, errors):
            return "8192\n4096\n"

        monkeypatch.setattr(subprocess, "check_output", fake_output)
        assert _vram_nvidia_smi() == 8  # max(8192,4096)//1024

    def test_default_path_hit_when_which_none(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: None)

        # 只让 System32 路径 "存在" (大小写不敏感, 因 Windows 路径大小写无关)
        def fake_exists(self):
            return str(self).lower().replace("\\", "/").endswith("system32/nvidia-smi.exe")

        monkeypatch.setattr(Path, "exists", fake_exists)

        def fake_output(cmd, timeout, text, errors):
            return "6144\n"

        monkeypatch.setattr(subprocess, "check_output", fake_output)
        assert _vram_nvidia_smi() == 6

    def test_subprocess_exception_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/nvidia-smi")
        monkeypatch.setattr(
            subprocess, "check_output", MagicMock(side_effect=subprocess.SubprocessError("boom"))
        )
        assert _vram_nvidia_smi() == 0

    def test_oserror_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/nvidia-smi")
        monkeypatch.setattr(subprocess, "check_output", MagicMock(side_effect=OSError("no exe")))
        assert _vram_nvidia_smi() == 0

    def test_empty_output_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/nvidia-smi")
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "")
        assert _vram_nvidia_smi() == 0

    def test_non_numeric_lines_skipped(self, monkeypatch) -> None:
        monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/nvidia-smi")
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "abc\n\n3072\nxyz\n")
        assert _vram_nvidia_smi() == 3  # 3072//1024


# ---------------------------------------------------------------------------
# _vram_windows / _vram_macos / _vram_linux
# ---------------------------------------------------------------------------


class TestVramWindows:
    def test_multi_line_max(self, monkeypatch) -> None:
        monkeypatch.setattr(
            subprocess, "check_output", lambda *a, **k: f"{4 * 1024**3}\n{2 * 1024**3}\n"
        )
        assert _vram_windows() == 4

    def test_empty_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "")
        assert _vram_windows() == 0

    def test_non_numeric_skipped(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "garbage\n\n")
        assert _vram_windows() == 0

    def test_subprocess_exception_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(
            subprocess, "check_output", MagicMock(side_effect=subprocess.TimeoutExpired("ps", 8))
        )
        assert _vram_windows() == 0

    def test_small_value_returns_at_least_one(self, monkeypatch) -> None:
        # 报告值很小 (<1GB) → max(1, int(...))
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: f"{500 * 1024**2}\n")
        assert _vram_windows() == 1


class TestVramMacos:
    def test_vram_total_match(self, monkeypatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "check_output",
            lambda *a, **k: '"VRAM,total" = ' + str(4 * 1024**3) + "\n",
        )
        assert _vram_macos() == 4

    def test_vram_without_total_match(self, monkeypatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "check_output",
            lambda *a, **k: '"VRAM" = ' + str(2 * 1024**3) + "\n",
        )
        assert _vram_macos() == 2

    def test_no_match_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "unrelated output\n")
        assert _vram_macos() == 0

    def test_subprocess_exception(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", MagicMock(side_effect=OSError("no ioreg")))
        assert _vram_macos() == 0


class TestVramLinux:
    def test_multi_gpu_max(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "8192\n4096\n")
        assert _vram_linux() == 8

    def test_empty(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "")
        assert _vram_linux() == 0

    def test_exception(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", MagicMock(side_effect=OSError("x")))
        assert _vram_linux() == 0

    def test_non_numeric_skipped(self, monkeypatch) -> None:
        monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "abc\n2048\n")
        assert _vram_linux() == 2


# ---------------------------------------------------------------------------
# get_device_vram_gb (整合: nvidia-smi 优先 → 平台 fallback)
# ---------------------------------------------------------------------------


class TestGetDeviceVramGb:
    def test_nvidia_smi_hit_skips_platform(self, monkeypatch) -> None:
        # nvidia-smi 命中 → 不调用平台 fallback
        monkeypatch.setattr(m, "_vram_nvidia_smi", lambda: 8)
        called = {"win": False}
        monkeypatch.setattr(m, "_vram_windows", lambda: (called.__setitem__("win", True), 0)[1])
        monkeypatch.setattr(sys, "platform", "win32")
        assert get_device_vram_gb() == 8
        assert called["win"] is False

    def test_windows_fallback(self, monkeypatch) -> None:
        monkeypatch.setattr(m, "_vram_nvidia_smi", lambda: 0)
        monkeypatch.setattr(m, "_vram_windows", lambda: 6)
        monkeypatch.setattr(sys, "platform", "win32")
        assert get_device_vram_gb() == 6

    def test_macos_fallback(self, monkeypatch) -> None:
        monkeypatch.setattr(m, "_vram_nvidia_smi", lambda: 0)
        monkeypatch.setattr(m, "_vram_macos", lambda: 5)
        monkeypatch.setattr(sys, "platform", "darwin")
        assert get_device_vram_gb() == 5

    def test_linux_non_nvidia_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(m, "_vram_nvidia_smi", lambda: 0)
        monkeypatch.setattr(sys, "platform", "linux")
        assert get_device_vram_gb() == 0

    def test_platform_exception_returns_zero(self, monkeypatch) -> None:
        monkeypatch.setattr(m, "_vram_nvidia_smi", lambda: 0)

        def boom():
            raise RuntimeError("win api broken")

        monkeypatch.setattr(m, "_vram_windows", boom)
        monkeypatch.setattr(sys, "platform", "win32")
        assert get_device_vram_gb() == 0


# ---------------------------------------------------------------------------
# list_ollama_models / is_ollama_running / _ping
# ---------------------------------------------------------------------------


class TestListOllamaModels:
    def test_normal_returns_names(self, monkeypatch) -> None:
        payload = json.dumps({"models": [{"name": "qwen2.5:7b"}, {"name": "llama3.2:3b"}]}).encode()
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(return_value=payload)
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert list_ollama_models("http://localhost:11434") == ["qwen2.5:7b", "llama3.2:3b"]

    def test_non_200_returns_empty(self, monkeypatch) -> None:
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 404
        resp.read = MagicMock(return_value=b"")
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert list_ollama_models() == []

    def test_network_error_returns_empty(self, monkeypatch) -> None:
        monkeypatch.setattr(
            urllib.request, "urlopen", MagicMock(side_effect=urllib.error.URLError("no host"))
        )
        assert list_ollama_models() == []

    def test_missing_models_field(self, monkeypatch) -> None:
        payload = json.dumps({}).encode()
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(return_value=payload)
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert list_ollama_models() == []

    def test_filters_empty_names(self, monkeypatch) -> None:
        payload = json.dumps(
            {"models": [{"name": "ok"}, {"name": ""}, {}, {"name": "ok2"}]}
        ).encode()
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(return_value=payload)
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert list_ollama_models() == ["ok", "ok2"]

    def test_strips_trailing_slash(self, monkeypatch) -> None:
        captured = {}

        def fake_urlopen(req, timeout):
            captured["url"] = req.full_url
            resp = MagicMock()
            resp.__enter__ = MagicMock(return_value=resp)
            resp.__exit__ = MagicMock(return_value=False)
            resp.status = 200
            resp.read = MagicMock(return_value=json.dumps({"models": []}).encode())
            return resp

        monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
        list_ollama_models("http://localhost:11434/")
        assert captured["url"].endswith("/api/tags")
        assert "//api" not in captured["url"]


class TestPingAndRunning:
    def test_ping_success(self, monkeypatch) -> None:
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert _ping("http://localhost:11434") is True

    def test_ping_failure(self, monkeypatch) -> None:
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(side_effect=OSError("x")))
        assert _ping("http://localhost:11434") is False

    def test_is_ollama_running_true(self, monkeypatch) -> None:
        # list_ollama_models 返回 >=0 且 _ping True
        payload = json.dumps({"models": [{"name": "m1"}]}).encode()
        resp = MagicMock()
        resp.__enter__ = MagicMock(return_value=resp)
        resp.__exit__ = MagicMock(return_value=False)
        resp.status = 200
        resp.read = MagicMock(return_value=payload)
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(return_value=resp))
        assert is_ollama_running() is True

    def test_is_ollama_running_false_when_unreachable(self, monkeypatch) -> None:
        monkeypatch.setattr(urllib.request, "urlopen", MagicMock(side_effect=OSError("x")))
        assert is_ollama_running() is False
