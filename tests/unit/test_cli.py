"""CLI 解析与分发的单元测试。"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from silo.cli import build_parser, dispatch
from silo.cli.dev import cmd_eval


@pytest.mark.unit
def test_no_args_defaults_to_run() -> None:
    """不带子命令时, args.cmd 为 None。"""
    parser = build_parser()
    args = parser.parse_args([])
    assert args.cmd is None


@pytest.mark.unit
@pytest.mark.parametrize(
    "cmd", ["init", "status", "refresh", "doctor", "add", "test", "eval", "data"]
)
def test_subcommands_recognized(cmd: str) -> None:
    """所有子命令都能被解析。"""
    parser = build_parser()
    args = parser.parse_args([cmd])
    assert args.cmd == cmd


@pytest.mark.unit
def test_headless_flag() -> None:
    """``--headless`` 被识别。"""
    parser = build_parser()
    args = parser.parse_args(["--headless"])
    assert args.headless is True


@pytest.mark.unit
def test_once_flag() -> None:
    """``--once`` 被识别。"""
    parser = build_parser()
    args = parser.parse_args(["--once"])
    assert args.once is True


@pytest.mark.unit
def test_verbose_count() -> None:
    """``-v`` 可以累加。"""
    parser = build_parser()
    assert parser.parse_args([]).verbose == 0
    assert parser.parse_args(["-v"]).verbose == 1
    assert parser.parse_args(["-vv"]).verbose == 2


@pytest.mark.unit
def test_data_subcommand() -> None:
    """``data`` 支持 ``--help`` 子命令。"""
    parser = build_parser()
    args = parser.parse_args(["data", "clear-cache"])
    assert args.cmd == "data"
    assert args.data_cmd == "clear-cache"


@pytest.mark.unit
def test_eval_subcommand_options() -> None:
    """``eval`` 暴露数据集、真实 LLM 与门槛选项。"""
    parser = build_parser()
    args = parser.parse_args(["eval", "--dataset", "x.jsonl", "--real", "--fail-under", "0.8"])
    assert args.cmd == "eval"
    assert args.dataset == "x.jsonl"
    assert args.real is True
    assert args.fail_under == pytest.approx(0.8)


@pytest.mark.unit
def test_add_subcommand_options() -> None:
    """``add`` 暴露快速新增待办参数。"""
    parser = build_parser()
    args = parser.parse_args(["add", "明天10点交报告", "--priority", "high", "--due", "明天10点"])
    assert args.cmd == "add"
    assert args.text == ["明天10点交报告"]
    assert args.priority == "high"
    assert args.due == "明天10点"


@pytest.mark.unit
def test_eval_missing_dataset_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``silo eval`` 不应在数据集缺失时给出假阳性。"""
    missing_dataset = tmp_path / "missing-eval-dataset.jsonl"
    rc = cmd_eval(
        argparse.Namespace(
            dataset=str(missing_dataset),
            real=False,
            fail_under=0.0,
        )
    )
    captured = capsys.readouterr()
    assert rc == 2
    assert "评测数据集不存在" in captured.err


@pytest.mark.unit
def test_dispatch_status_prints_header(capsys: pytest.CaptureFixture[str]) -> None:
    """``status`` 子命令分发成功, 打印状态标题并返回 0。"""
    parser = build_parser()
    args = parser.parse_args(["status"])
    rc = dispatch(args)
    captured = capsys.readouterr()
    assert "思路 Silo 状态" in captured.out
    assert rc == 0


@pytest.mark.unit
def test_dispatch_status_returns_zero() -> None:
    """status 返回 0。"""
    parser = build_parser()
    args = parser.parse_args(["status"])
    rc = dispatch(args)
    assert rc == 0
