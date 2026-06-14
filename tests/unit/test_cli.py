"""CLI 解析与分发的单元测试。"""

from __future__ import annotations

import pytest

from silo.cli import build_parser, dispatch


@pytest.mark.unit
def test_no_args_defaults_to_run() -> None:
    """不带子命令时, args.cmd 为 None。"""
    parser = build_parser()
    args = parser.parse_args([])
    assert args.cmd is None


@pytest.mark.unit
@pytest.mark.parametrize("cmd", ["init", "status", "refresh", "doctor", "test", "data"])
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
