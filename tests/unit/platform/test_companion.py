"""``silo.platform.companion`` 测试。

覆盖:
- ``close_wechat`` 的优雅退出 + 强制兜底逻辑 (mock subprocess)
- 非微信进程不存在时的快速返回
"""

from __future__ import annotations

import subprocess
import sys
from unittest.mock import MagicMock, patch

import pytest

from silo.platform import companion


@pytest.mark.unit
def test_close_wechat_not_running() -> None:
    """微信未运行时直接返回 True, 不调 taskkill。"""
    with (
        patch.object(companion, "is_wechat_running", return_value=False),
        patch.object(subprocess, "run", side_effect=AssertionError("不该调 taskkill")),
    ):
        assert companion.close_wechat() is True


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows")
def test_close_wechat_graceful_success() -> None:
    """优雅退出: taskkill 后微信消失, 返回 True。"""
    call_count = {"n": 0}

    def _fake_is_running():
        call_count["n"] += 1
        # 第一次检查(进入时) True, taskkill 后 False
        return call_count["n"] <= 1

    mock_result = MagicMock()
    mock_result.returncode = 0

    with (
        patch.object(companion, "is_wechat_running", side_effect=_fake_is_running),
        patch.object(subprocess, "run", return_value=mock_result) as mock_run,
    ):
        result = companion.close_wechat(timeout=2.0)

    assert result is True
    # 只调了优雅 taskkill (每个进程名一次), 没调强制
    assert mock_run.call_count == 2  # Weixin.exe + WeChat.exe


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="仅 Windows")
def test_close_wechat_force_kill_when_graceful_fails() -> None:
    """优雅退出失败时, 强制终止 (/F /T)。"""
    # 微信始终在运行 (优雅退出无效)
    with (
        patch.object(companion, "is_wechat_running", return_value=True),
        patch.object(subprocess, "run", return_value=MagicMock(returncode=0)) as mock_run,
        patch.object(companion.time, "sleep", lambda _: None),
    ):
        result = companion.close_wechat(timeout=0.1)

    # 强制终止后仍存活 (mock 恒 True), 返回 False
    assert result is False
    # 应该调了优雅 + 强制两轮
    assert mock_run.call_count >= 4  # 2 优雅 + 2 强制


@pytest.mark.unit
@pytest.mark.skipif(sys.platform == "win32", reason="非 Windows 测试")
def test_close_wechat_non_windows() -> None:
    """非 Windows 平台直接返回 True。"""
    assert companion.close_wechat() is True


@pytest.mark.unit
def test_start_wechat_already_running() -> None:
    """微信已运行时, start_wechat 直接返回 True 不启动。"""
    with (
        patch.object(companion, "is_wechat_running", return_value=True),
        patch.object(subprocess, "Popen", side_effect=AssertionError("不该启动")),
    ):
        assert companion.start_wechat() is True


@pytest.mark.unit
def test_start_wechat_exe_not_found() -> None:
    """找不到微信 exe 时返回 False。"""
    with (
        patch.object(companion, "is_wechat_running", return_value=False),
        patch.object(companion, "find_wechat_exe", return_value=None),
    ):
        assert companion.start_wechat() is False
