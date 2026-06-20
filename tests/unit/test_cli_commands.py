"""CLI 诊断/配置命令的集成测试 (config/status)。

doctor 命令是过程式环境探测 (连 Ollama / 查 litellm / 读注册表), 本质上
连外部世界, 不适合做快速单元测试 — 它的"解析能识别"已由 test_cli.py 覆盖,
执行体属于手动运行范畴。本套件只覆盖那些可在隔离环境跑通、不触发网络
副作用的命令 (config 显示 / status 概览)。
"""

from __future__ import annotations

import argparse

import pytest

from silo.cli.config_cmd import cmd_config
from silo.cli.status import cmd_status


def _ns(**kw) -> argparse.Namespace:
    """构造一个填满默认值的 Namespace。"""
    base = {
        "cmd": "config",
        "headless": False,
        "once": False,
        "verbose": False,
    }
    base.update(kw)
    return argparse.Namespace(**base)


@pytest.mark.integration
def test_cmd_config_runs(capsys: pytest.CaptureFixture[str]) -> None:
    """silo config 跑通, 退出码合法 (不崩)。"""
    rc = cmd_config(_ns(cmd="config"))
    capsys.readouterr()
    assert rc in (0, 1, 2)


@pytest.mark.integration
def test_cmd_status_runs(capsys: pytest.CaptureFixture[str]) -> None:
    """silo status 跑通, 输出合法。"""
    rc = cmd_status(_ns(cmd="status"))
    out = capsys.readouterr().out
    assert rc in (0, 1)
    assert isinstance(out, str)
