"""``silo.datasources.wechat.wxkey_backend`` 测试。

测试策略: 完全 mock ctypes.WinDLL, 不依赖真实 wx_key.dll / 微信运行。
验证:
- DLL 查找逻辑 (路径优先级)
- is_wxkey_available 状态判定
- extract_key_with_wxkey 的调用链顺序 (InitializeHook → PollKeyData → CleanupHook)
- key 格式校验 (64hex)
- 失败路径 (InitializeHook 失败 / 轮询超时 / 加载失败)
- finally 块必调 CleanupHook (防止微信崩溃)
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import wxkey_backend as wk

# ---------------------------------------------------------------------------
# 查找 / 可用性
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_find_wxkey_none_when_absent(tmp_path: Path) -> None:
    """DLL 不存在时 find_wxkey 返回 None。"""
    with (
        patch.object(wk, "rust_backend_dir", return_value=tmp_path / "backends"),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WXKEY_PATH": ""}, clear=False),
        patch.object(wk.shutil, "which", return_value=None),
    ):
        assert wk.find_wxkey() is None
        assert wk.is_wxkey_available() is False


@pytest.mark.unit
def test_find_wxkey_in_backends_dir(tmp_path: Path) -> None:
    """DLL 在 backends 目录时能找到。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll = backends / "wx_key.dll"
    dll.write_bytes(b"fake dll")

    with (
        patch.object(wk, "rust_backend_dir", return_value=backends),
        patch.dict("os.environ", {"USERPROFILE": str(tmp_path), "WXKEY_PATH": ""}, clear=False),
        patch.object(wk.shutil, "which", return_value=None),
    ):
        found = wk.find_wxkey()
        assert found is not None
        assert found == dll
        assert wk.is_wxkey_available() is True


@pytest.mark.unit
def test_find_wxkey_via_env_path(tmp_path: Path) -> None:
    """WXKEY_PATH 环境变量指定的路径能找到 DLL。"""
    custom = tmp_path / "custom"
    custom.mkdir()
    dll = custom / "wx_key.dll"
    dll.write_bytes(b"fake")

    with (
        patch.object(wk, "rust_backend_dir", return_value=tmp_path / "empty_backends"),
        patch.dict(
            "os.environ", {"USERPROFILE": str(tmp_path), "WXKEY_PATH": str(dll)}, clear=False
        ),
        patch.object(wk.shutil, "which", return_value=None),
    ):
        found = wk.find_wxkey()
        assert found == dll


# ---------------------------------------------------------------------------
# extract_key_with_wxkey — 调用链验证 (mock ctypes)
# ---------------------------------------------------------------------------


class _FakeBuffer:
    """模拟 ctypes.create_string_buffer 返回的对象 (带可写 .value)。"""

    def __init__(self, size: int) -> None:
        self.value: bytes = b""


def _make_mock_dll(
    *,
    init_ok: bool = True,
    key_hex: str | None = None,
    last_error: str = "unknown",
) -> MagicMock:
    """构造一个 mock DLL, 模拟 wx_key.dll 的导出函数。

    Args:
        init_ok: InitializeHook 返回 True/False。
        key_hex: PollKeyData 返回的 key (None = 永不返回)。
        last_error: GetLastErrorMsg 返回的错误字符串。
    """
    dll = MagicMock()
    dll.InitializeHook.return_value = init_ok

    def _poll(buf, size):
        if key_hex is not None:
            buf.value = key_hex.encode("utf-8")
            return True
        return False

    dll.PollKeyData.side_effect = _poll
    dll.GetStatusMessage.return_value = False  # 无日志
    dll.CleanupHook.return_value = True
    dll.GetLastErrorMsg.return_value = last_error.encode("utf-8")
    return dll


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_success(tmp_path: Path) -> None:
    """成功路径: InitializeHook → PollKeyData 返回 key → CleanupHook。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    test_key = "a1b2c3d4" * 8  # 64 hex
    mock_dll = _make_mock_dll(init_ok=True, key_hex=test_key)

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", return_value=mock_dll),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
        patch.object(wk.ctypes, "create_string_buffer", _FakeBuffer),
    ):
        result = wk.extract_key_with_wxkey(timeout=2.0)

    assert result == test_key.lower()
    mock_dll.InitializeHook.assert_called_once()
    # InitializeHook 收到的是 ctypes.c_uint32(pid), 取 .value 验证底层值
    init_arg = mock_dll.InitializeHook.call_args[0][0]
    assert int(init_arg.value) == 12345
    mock_dll.CleanupHook.assert_called_once()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_init_failure_calls_cleanup(tmp_path: Path) -> None:
    """InitializeHook 失败时: 返回 None, 但仍调 CleanupHook (清理残留)。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    mock_dll = _make_mock_dll(init_ok=False, last_error="权限不足")

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", return_value=mock_dll),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
        patch.object(wk.ctypes, "create_string_buffer", _FakeBuffer),
    ):
        result = wk.extract_key_with_wxkey(timeout=2.0)

    assert result is None
    mock_dll.InitializeHook.assert_called_once()
    # 关键: 即使 init 失败也要尝试清理
    mock_dll.CleanupHook.assert_called_once()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_timeout_returns_none_and_cleans(tmp_path: Path) -> None:
    """轮询超时: 返回 None, CleanupHook 必调。

    用 mock time.time 返回可控序列, 与墙钟解耦, 避免满负载下 flaky。
    序列设计 (timeout=0.5, deadline=0.5):
      1) deadline = time.time() + 0.5  -> 0.0
      2) poll_start = time.time()      -> 0.0
      3) while time.time() < deadline  -> 0.0 (True, 进入 iter1)
      4) now = time.time()             -> 0.0
      5) while time.time() < deadline  -> 0.0 (True, 进入 iter2)
      6) now = time.time()             -> 0.0
      7) while time.time() < deadline  -> 0.6 (False, 退出循环)
    iter1/iter2 各调一次 PollKeyData, 满足 call_count >= 2。
    """
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    # PollKeyData 永远返回 False (模拟微信没触发 db 读取)
    mock_dll = _make_mock_dll(init_ok=True, key_hex=None)

    # 可控时间序列: 前 6 次 0.0 (循环跑 2 轮), 第 7 次 0.6 (>= deadline 退出)
    # 兜底 0.6 防止源码额外调用导致 StopIteration
    time_values = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.6]

    def _fake_time() -> float:
        return time_values.pop(0) if time_values else 0.6

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", return_value=mock_dll),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
        patch.object(wk.ctypes, "create_string_buffer", _FakeBuffer),
        patch.object(wk.time, "sleep", lambda _: None),  # 加速测试
        patch.object(wk.time, "time", side_effect=_fake_time),  # 与墙钟解耦
    ):
        result = wk.extract_key_with_wxkey(timeout=0.5)

    assert result is None
    # 轮询了多次
    assert mock_dll.PollKeyData.call_count >= 2
    # CleanupHook 必调
    mock_dll.CleanupHook.assert_called_once()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_no_wechat_pid(tmp_path: Path) -> None:
    """微信未运行时返回 None。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    mock_dll = MagicMock()

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", return_value=mock_dll),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=None),
    ):
        result = wk.extract_key_with_wxkey(timeout=2.0)

    assert result is None
    mock_dll.InitializeHook.assert_not_called()


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_dll_not_found(tmp_path: Path) -> None:
    """DLL 未安装时返回 None。"""
    with (
        patch.object(wk, "find_wxkey", return_value=None),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
    ):
        result = wk.extract_key_with_wxkey(timeout=2.0)
    assert result is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_load_dll_oserror(tmp_path: Path) -> None:
    """DLL 加载失败 (OSError) 时返回 None。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", side_effect=OSError("损坏的 DLL")),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
    ):
        result = wk.extract_key_with_wxkey(timeout=2.0)
    assert result is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_extract_key_invalid_hex_ignored(tmp_path: Path) -> None:
    """PollKeyData 返回非 64hex 数据时被忽略, 继续轮询直到超时。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    dll_path = backends / "wx_key.dll"
    dll_path.write_bytes(b"fake")

    # 返回无效格式 (非 hex / 长度不对)
    mock_dll = MagicMock()
    mock_dll.InitializeHook.return_value = True
    mock_dll.PollKeyData.side_effect = lambda buf, size: (
        setattr(buf, "value", b"not-a-valid-key") or True
    )
    mock_dll.GetStatusMessage.return_value = False
    mock_dll.CleanupHook.return_value = True
    mock_dll.GetLastErrorMsg.return_value = b""

    with (
        patch.object(wk, "find_wxkey", return_value=dll_path),
        patch.object(wk, "_load_dll", return_value=mock_dll),
        patch("silo.datasources.wechat.key_extractor.find_weixin_pid", return_value=12345),
        patch.object(wk.ctypes, "create_string_buffer", _FakeBuffer),
        patch.object(wk.time, "sleep", lambda _: None),
    ):
        result = wk.extract_key_with_wxkey(timeout=0.3)

    assert result is None
    assert mock_dll.PollKeyData.call_count >= 2
    mock_dll.CleanupHook.assert_called_once()


# ---------------------------------------------------------------------------
# 非 Windows 平台
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.skipif(sys.platform == "win32", reason="非 Windows 测试")
def test_extract_key_non_windows_returns_none() -> None:
    """非 Windows 平台返回 None。"""
    assert wk.extract_key_with_wxkey() is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform == "win32", reason="非 Windows 测试")
def test_download_wxkey_non_windows_returns_none() -> None:
    """非 Windows 平台下载返回 None。"""
    assert wk.download_wxkey() is None


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_constants() -> None:
    """关键常量值合理。"""
    assert wk.WXKEY_REPO == "ycccccccy/wx_key"
    assert wk.WXKEY_PINNED_VERSION.startswith("v")
    assert wk._POLL_INTERVAL == 0.1
    assert wk._POLL_TIMEOUT == 60.0
    assert wk._KEY_BUF_SIZE >= 65  # 文档要求 >= 65


# ---------------------------------------------------------------------------
# download_wxkey — 下载/解压逻辑 (mock urllib + zipfile)
# ---------------------------------------------------------------------------


def _make_fake_zip(dll_name: str = "wx_key.dll") -> bytes:
    """构造一个含 wx_key.dll 的 zip 字节流 (供 download_wxkey 解压测试)。"""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(dll_name, b"fake dll content for testing")
    return buf.getvalue()


class _FakeResp:
    """模拟 urllib.request.urlopen 的响应对象。"""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data

    status = 200

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args: object) -> None:
        pass


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_download_wxkey_success(tmp_path: Path) -> None:
    """download_wxkey: 下载 zip → 解压 → 放到 backends 目录。"""
    backends = tmp_path / "backends"
    fake_zip = _make_fake_zip("wx_key.dll")

    with (
        patch.object(wk, "find_wxkey", return_value=None),
        patch.object(wk, "rust_backend_dir", return_value=backends),
        patch.object(wk.urllib.request, "urlopen", return_value=_FakeResp(fake_zip)),
    ):
        result = wk.download_wxkey()

    assert result is not None
    assert result.name == "wx_key.dll"
    assert result.parent == backends
    assert result.read_bytes() == b"fake dll content for testing"


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_download_wxkey_skips_if_exists(tmp_path: Path) -> None:
    """DLL 已存在时直接返回, 不重复下载。"""
    backends = tmp_path / "backends"
    backends.mkdir()
    existing = backends / "wx_key.dll"
    existing.write_bytes(b"already here")

    with (
        patch.object(wk, "find_wxkey", return_value=existing),
        patch.object(wk.urllib.request, "urlopen", side_effect=AssertionError("不该下载")),
    ):
        result = wk.download_wxkey()

    assert result == existing


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_download_wxkey_all_mirrors_fail(tmp_path: Path) -> None:
    """所有镜像下载失败时返回 None。"""
    backends = tmp_path / "backends"

    with (
        patch.object(wk, "find_wxkey", return_value=None),
        patch.object(wk, "rust_backend_dir", return_value=backends),
        patch.object(wk.urllib.request, "urlopen", side_effect=OSError("network error")),
    ):
        result = wk.download_wxkey()

    assert result is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_download_wxkey_no_dll_in_zip(tmp_path: Path) -> None:
    """zip 内无 .dll 文件时返回 None。"""
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("readme.txt", b"no dll here")
    fake_zip = buf.getvalue()

    backends = tmp_path / "backends"
    with (
        patch.object(wk, "find_wxkey", return_value=None),
        patch.object(wk, "rust_backend_dir", return_value=backends),
        patch.object(wk.urllib.request, "urlopen", return_value=_FakeResp(fake_zip)),
    ):
        result = wk.download_wxkey()

    assert result is None


@pytest.mark.unit
@pytest.mark.skipif(sys.platform != "win32", reason="wx_key.dll 仅 Windows")
def test_download_wxkey_falls_back_to_second_mirror(tmp_path: Path) -> None:
    """第一个镜像失败时, 自动尝试第二个。"""
    backends = tmp_path / "backends"
    fake_zip = _make_fake_zip("wx_key.dll")

    call_count = {"n": 0}

    def _flaky_urlopen(req, timeout=None):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("first mirror down")
        return _FakeResp(fake_zip)

    with (
        patch.object(wk, "find_wxkey", return_value=None),
        patch.object(wk, "rust_backend_dir", return_value=backends),
        patch.object(wk.urllib.request, "urlopen", side_effect=_flaky_urlopen),
    ):
        result = wk.download_wxkey()

    assert result is not None
    assert call_count["n"] == 2  # 第一个失败, 第二个成功


@pytest.mark.unit
def test_download_urls_built_correctly() -> None:
    """下载 URL 包含正确的 repo / version / asset。"""
    urls = wk._build_download_urls("v9.9.9")
    assert len(urls) == 3  # GitHub + 阿里云 + USTC
    for url in urls:
        assert "ycccccccy/wx_key" in url
        assert "v9.9.9" in url
        assert "wx_key-windows-v9.9.9.zip" in url
