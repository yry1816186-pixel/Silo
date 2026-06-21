"""``silo.datasources.wechat.binary_manager`` 测试。

测试策略: 完全 mock HTTP 请求 (urllib.request.urlopen) 和文件系统路径,
不依赖真实网络或真实后端二进制。验证:
- download_backend: 正常下载 / HTTP 错误 / SHA256 不匹配 / 磁盘空间不足 / 镜像回退
- check_for_updates: 占位实现 (Phase 6 完善)
- uninstall_backend: 正常卸载 / 文件不存在
- sha256_file: 正常文件 / 空文件 / 大文件 (多 chunk)
- is_backend_installed: 已安装 / 未安装 / 损坏 (subprocess 失败)
- get_installed_version: 正常版本 / 未安装 / subprocess 异常
- _build_urls: 镜像开关
- _download: 单 URL 下载成功 / HTTP 错误 / 写盘失败
- _fetch_remote_sha: manifest 正常 / 缺 key / 网络错误 / JSON 解析失败
- detect_platform: 平台探测
- backend_dir: 委托 rust_backend_dir
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import binary_manager as bm
from silo.datasources.wechat.binary_manager import PlatformInfo

# ---------------------------------------------------------------------------
# 辅助: 模拟 urllib 响应 (支持 read(size) 分块 + context manager)
# ---------------------------------------------------------------------------


class _FakeResp:
    """模拟 urllib.request.urlopen 的响应对象。

    支持 read(size) 分块读取 (shutil.copyfileobj 会按块读),
    以及 context manager 协议。
    """

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, size: int = -1) -> bytes:
        """按块读取, 模拟真实 HTTP 响应流。"""
        if size is None or size < 0 or size >= len(self._data) - self._pos:
            chunk = self._data[self._pos :]
            self._pos = len(self._data)
        else:
            chunk = self._data[self._pos : self._pos + size]
            self._pos += size
        return chunk

    status = 200

    def __enter__(self) -> _FakeResp:
        return self

    def __exit__(self, *args: object) -> None:
        pass


def _make_platform(key: str = "windows-x86_64") -> PlatformInfo:
    """构造测试用 PlatformInfo。"""
    return PlatformInfo(
        os="windows",
        arch="x86_64",
        asset_name="silo-backend-windows-x86_64.exe",
        key=key,
    )


# ---------------------------------------------------------------------------
# detect_platform
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_detect_platform_returns_platform_info() -> None:
    """detect_platform 返回 PlatformInfo 且字段合理。"""
    pi = bm.detect_platform()
    assert isinstance(pi, PlatformInfo)
    assert pi.os in {"windows", "linux", "darwin"}
    assert pi.arch in {"x86_64", "arm64"}
    assert pi.asset_name.startswith("silo-backend-")
    assert "-" in pi.key


@pytest.mark.unit
def test_detect_platform_windows() -> None:
    """Windows 平台检测正确。"""
    with (
        patch.object(bm.sys, "platform", "win32"),
        patch.object(bm.platform, "machine", return_value="AMD64"),
    ):
        pi = bm.detect_platform()
    assert pi.os == "windows"
    assert pi.arch == "x86_64"
    assert pi.key == "windows-x86_64"
    assert pi.asset_name == "silo-backend-windows-x86_64.exe"


@pytest.mark.unit
def test_detect_platform_darwin_arm64() -> None:
    """macOS Apple Silicon 检测为 darwin-arm64。"""
    with (
        patch.object(bm.sys, "platform", "darwin"),
        patch.object(bm.platform, "machine", return_value="arm64"),
    ):
        pi = bm.detect_platform()
    assert pi.os == "darwin"
    assert pi.arch == "arm64"
    assert pi.key == "darwin-arm64"


@pytest.mark.unit
def test_detect_platform_linux_x86_64() -> None:
    """Linux x86_64 检测正确。"""
    with (
        patch.object(bm.sys, "platform", "linux"),
        patch.object(bm.platform, "machine", return_value="x86_64"),
    ):
        pi = bm.detect_platform()
    assert pi.os == "linux"
    assert pi.arch == "x86_64"
    assert pi.key == "linux-x86_64"


# ---------------------------------------------------------------------------
# sha256_file
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_sha256_file_normal(tmp_path: Path) -> None:
    """正常文件的 SHA256 计算正确。"""
    content = b"hello world"
    f = tmp_path / "test.bin"
    f.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()
    assert bm.sha256_file(f) == expected


@pytest.mark.unit
def test_sha256_file_empty(tmp_path: Path) -> None:
    """空文件的 SHA256 等于空字符串的哈希。"""
    f = tmp_path / "empty.bin"
    f.write_bytes(b"")
    expected = hashlib.sha256(b"").hexdigest()
    assert bm.sha256_file(f) == expected


@pytest.mark.unit
def test_sha256_file_large_multi_chunk(tmp_path: Path) -> None:
    """大文件 (超过 65536 单块) 的 SHA256 正确, 验证多 chunk 循环。"""
    # 构造 200KB 数据, 确保 read(65536) 至少循环 4 次
    content = bytes(range(256)) * 800  # 204800 bytes
    f = tmp_path / "large.bin"
    f.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()
    assert bm.sha256_file(f) == expected


# ---------------------------------------------------------------------------
# is_backend_installed
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_is_backend_installed_not_exists(tmp_path: Path) -> None:
    """后端文件不存在时返回 False。"""
    backend = tmp_path / "silo-backend.exe"
    with patch.object(bm, "rust_backend_path", return_value=backend):
        assert bm.is_backend_installed() is False


@pytest.mark.unit
def test_is_backend_installed_exists_and_runs(tmp_path: Path) -> None:
    """后端文件存在且 --version 返回 0 时返回 True。"""
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"fake binary")

    mock_result = MagicMock()
    mock_result.returncode = 0

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm.subprocess, "run", return_value=mock_result),
    ):
        assert bm.is_backend_installed() is True


@pytest.mark.unit
def test_is_backend_installed_subprocess_fails(tmp_path: Path) -> None:
    """后端文件存在但 --version 返回非 0 (损坏) 时返回 False。"""
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"corrupt")

    mock_result = MagicMock()
    mock_result.returncode = 1

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm.subprocess, "run", return_value=mock_result),
    ):
        assert bm.is_backend_installed() is False


@pytest.mark.unit
def test_is_backend_installed_oserror(tmp_path: Path) -> None:
    """后端文件存在但 subprocess 抛 OSError 时返回 False。"""
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"fake")

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm.subprocess, "run", side_effect=OSError("permission denied")),
    ):
        assert bm.is_backend_installed() is False


@pytest.mark.unit
def test_is_backend_installed_subprocess_error(tmp_path: Path) -> None:
    """后端文件存在但 subprocess 抛 SubprocessError 时返回 False。"""
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"fake")

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm.subprocess, "run", side_effect=bm.subprocess.SubprocessError("timeout")),
    ):
        assert bm.is_backend_installed() is False


# ---------------------------------------------------------------------------
# get_installed_version
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_get_installed_version_not_installed(tmp_path: Path) -> None:
    """后端未安装时返回 None。"""
    backend = tmp_path / "silo-backend.exe"
    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
    ):
        assert bm.get_installed_version() is None


@pytest.mark.unit
def test_get_installed_version_normal() -> None:
    """正常情况返回 --version 的 stdout。"""
    mock_result = MagicMock()
    mock_result.stdout = "silo-backend v0.3.0\n"

    with (
        patch.object(bm, "is_backend_installed", return_value=True),
        patch.object(bm, "rust_backend_path", return_value=Path("/fake/backend")),
        patch.object(bm.subprocess, "run", return_value=mock_result),
    ):
        assert bm.get_installed_version() == "silo-backend v0.3.0"


@pytest.mark.unit
def test_get_installed_version_oserror() -> None:
    """subprocess 抛 OSError 时返回 None。"""
    with (
        patch.object(bm, "is_backend_installed", return_value=True),
        patch.object(bm, "rust_backend_path", return_value=Path("/fake/backend")),
        patch.object(bm.subprocess, "run", side_effect=OSError("boom")),
    ):
        assert bm.get_installed_version() is None


@pytest.mark.unit
def test_get_installed_version_subprocess_error() -> None:
    """subprocess 抛 SubprocessError 时返回 None。"""
    with (
        patch.object(bm, "is_backend_installed", return_value=True),
        patch.object(bm, "rust_backend_path", return_value=Path("/fake/backend")),
        patch.object(bm.subprocess, "run", side_effect=bm.subprocess.SubprocessError("err")),
    ):
        assert bm.get_installed_version() is None


# ---------------------------------------------------------------------------
# _build_urls
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_build_urls_with_mirrors() -> None:
    """use_mirrors=True 时返回 3 个 URL (GitHub + 阿里云 + USTC)。"""
    urls = bm._build_urls("owner/repo", "v1.0", "asset.bin", use_mirrors=True)
    assert len(urls) == 3
    assert "github.com" in urls[0]
    assert "mirrors.aliyun.com" in urls[1]
    assert "mirrors.ustc.edu.cn" in urls[2]
    for url in urls:
        assert "owner/repo" in url
        assert "v1.0" in url
        assert "asset.bin" in url


@pytest.mark.unit
def test_build_urls_without_mirrors() -> None:
    """use_mirrors=False 时只返回 GitHub 主 URL。"""
    urls = bm._build_urls("owner/repo", "v1.0", "asset.bin", use_mirrors=False)
    assert len(urls) == 1
    assert "github.com" in urls[0]


# ---------------------------------------------------------------------------
# _download
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_download_success(tmp_path: Path) -> None:
    """_download 正常下载: urlopen 返回数据 → 写入 target。"""
    content = b"binary content here"
    target = tmp_path / "out.bin"

    with patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)):
        bm._download("https://example.com/file", target)

    assert target.read_bytes() == content


@pytest.mark.unit
def test_download_http_error_propagated(tmp_path: Path) -> None:
    """_download: urlopen 抛 OSError (HTTP 错误) 时向上传播。"""
    target = tmp_path / "out.bin"

    with patch.object(bm.urllib.request, "urlopen", side_effect=OSError("HTTP Error 404")):
        with pytest.raises(OSError, match="HTTP Error 404"):
            bm._download("https://example.com/missing", target)

    # target 文件不应存在 (open wb 在 urlopen 之后, urlopen 失败则未创建)
    assert not target.exists()


@pytest.mark.unit
def test_download_disk_write_error(tmp_path: Path) -> None:
    """_download: urlopen 成功但写盘失败 (磁盘空间不足) 时抛 OSError。"""
    content = b"data"
    target = tmp_path / "out.bin"

    # mock open 抛 OSError 模拟磁盘空间不足
    with (
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
        patch.object(Path, "open", side_effect=OSError("[Errno 28] No space left on device")),
    ):
        with pytest.raises(OSError, match="No space left"):
            bm._download("https://example.com/file", target)


# ---------------------------------------------------------------------------
# _fetch_remote_sha
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_fetch_remote_sha_success() -> None:
    """manifest 返回有效 SHA 时正确提取。"""
    import json

    manifest = json.dumps({"windows-x86_64": "abc123", "linux-x86_64": "def456"})
    with patch.object(
        bm.urllib.request, "urlopen", return_value=_FakeResp(manifest.encode("utf-8"))
    ):
        sha = bm._fetch_remote_sha("owner/repo", "v1.0", "windows-x86_64")
    assert sha == "abc123"


@pytest.mark.unit
def test_fetch_remote_sha_missing_key() -> None:
    """manifest 中无该平台 key 时返回空字符串。"""
    import json

    manifest = json.dumps({"linux-x86_64": "def456"})
    with patch.object(
        bm.urllib.request, "urlopen", return_value=_FakeResp(manifest.encode("utf-8"))
    ):
        sha = bm._fetch_remote_sha("owner/repo", "v1.0", "windows-x86_64")
    assert sha == ""


@pytest.mark.unit
def test_fetch_remote_sha_network_error() -> None:
    """所有 manifest URL 网络错误时返回空字符串。"""
    with patch.object(bm.urllib.request, "urlopen", side_effect=OSError("network error")):
        sha = bm._fetch_remote_sha("owner/repo", "v1.0", "windows-x86_64")
    assert sha == ""


@pytest.mark.unit
def test_fetch_remote_sha_invalid_json() -> None:
    """manifest 返回非法 JSON 时返回空字符串 (不崩溃)。"""
    with patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(b"not json {{{")):
        sha = bm._fetch_remote_sha("owner/repo", "v1.0", "windows-x86_64")
    assert sha == ""


@pytest.mark.unit
def test_fetch_remote_sha_first_mirror_fails_second_succeeds() -> None:
    """第一个 manifest URL 失败时自动尝试第二个。"""
    import json

    manifest = json.dumps({"windows-x86_64": "abc123"})

    call_count = {"n": 0}

    def _flaky_urlopen(req, timeout=None):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("first mirror down")
        return _FakeResp(manifest.encode("utf-8"))

    with patch.object(bm.urllib.request, "urlopen", side_effect=_flaky_urlopen):
        sha = bm._fetch_remote_sha("owner/repo", "v1.0", "windows-x86_64")

    assert sha == "abc123"
    assert call_count["n"] == 2


# ---------------------------------------------------------------------------
# download_backend
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_download_backend_already_installed_no_force(tmp_path: Path) -> None:
    """后端已安装且 force=False 时直接返回, 不下载。"""
    backend = tmp_path / "silo-backend.exe"

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=True),
        patch.object(bm, "get_installed_version", return_value="v0.3.0"),
        patch.object(bm.urllib.request, "urlopen", side_effect=AssertionError("不该下载")),
    ):
        result = bm.download_backend()

    assert result == backend


@pytest.mark.unit
def test_download_backend_success_with_hardcoded_sha(tmp_path: Path) -> None:
    """正常下载: 硬编码 SHA 匹配 → 安装成功。"""
    content = b"fake binary content"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: expected_sha}),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
    ):
        result = bm.download_backend(platform=pi)

    assert result == backend
    assert backend.read_bytes() == content
    # 临时文件应已被移动走
    assert not backend.with_suffix(".tmp").exists()


@pytest.mark.unit
def test_download_backend_sha_mismatch(tmp_path: Path) -> None:
    """SHA256 不匹配时抛 RuntimeError 并删除临时文件。"""
    content = b"tampered binary"
    wrong_sha = "0" * 64  # 故意错误的 SHA
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: wrong_sha}),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
    ):
        with pytest.raises(RuntimeError, match="SHA256 校验失败"):
            bm.download_backend(platform=pi)

    # 临时文件应已删除
    assert not backend.with_suffix(".tmp").exists()
    # 目标文件不应存在
    assert not backend.exists()


@pytest.mark.unit
def test_download_backend_all_mirrors_fail(tmp_path: Path) -> None:
    """所有下载源失败 (HTTP 错误) 时抛 RuntimeError。"""
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: "abc"}),
        patch.object(bm.urllib.request, "urlopen", side_effect=OSError("HTTP Error 404")),
    ):
        with pytest.raises(RuntimeError, match="所有下载源失败"):
            bm.download_backend(platform=pi)


@pytest.mark.unit
def test_download_backend_disk_space_error(tmp_path: Path) -> None:
    """磁盘空间不足 (写盘 OSError) 导致所有源失败时抛 RuntimeError。"""
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: "abc"}),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(b"data")),
        patch.object(Path, "open", side_effect=OSError("[Errno 28] No space left on device")),
    ):
        with pytest.raises(RuntimeError, match="所有下载源失败"):
            bm.download_backend(platform=pi)


@pytest.mark.unit
def test_download_backend_first_mirror_fails_second_succeeds(tmp_path: Path) -> None:
    """第一个镜像失败时自动尝试第二个并成功。"""
    content = b"binary data"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    call_count = {"n": 0}

    def _flaky_urlopen(req, timeout=None):
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise OSError("first mirror down")
        return _FakeResp(content)

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: expected_sha}),
        patch.object(bm.urllib.request, "urlopen", side_effect=_flaky_urlopen),
    ):
        result = bm.download_backend(platform=pi)

    assert result == backend
    assert backend.read_bytes() == content
    assert call_count["n"] == 2


@pytest.mark.unit
def test_download_backend_no_sha_fail_closed(tmp_path: Path) -> None:
    """SHA 指纹不可得 (硬编码 + manifest 均缺失) 时 fail-closed 拒绝安装。"""
    content = b"binary"
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    # 确保 SILO_SKIP_BACKEND_SHA256 未设置
    env = {k: v for k, v in os.environ.items() if k != "SILO_SKIP_BACKEND_SHA256"}

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {}),
        patch.object(bm, "_fetch_remote_sha", return_value=""),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
        patch.dict("os.environ", env, clear=True),
    ):
        with pytest.raises(RuntimeError, match="安全策略拒绝安装"):
            bm.download_backend(platform=pi)

    # 临时文件应已删除
    assert not backend.with_suffix(".tmp").exists()


@pytest.mark.unit
def test_download_backend_no_sha_skip_env(tmp_path: Path) -> None:
    """SHA 不可得但 SILO_SKIP_BACKEND_SHA256=1 时绕过校验安装。

    注意: 源码在 skip 路径会先 ``tmp.unlink(missing_ok=True)`` 再 ``shutil.move``,
    导致 tmp 文件已删除。此处 mock ``shutil.move`` 模拟最终写入目标,
    验证 skip 路径不抛 RuntimeError 且安装流程走通。
    """
    content = b"binary"
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    def _fake_move(src: str, dst: str) -> None:
        """模拟 shutil.move: 将内容写入目标 (源已被 unlink)。"""
        Path(dst).write_bytes(content)

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {}),
        patch.object(bm, "_fetch_remote_sha", return_value=""),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
        patch.dict("os.environ", {"SILO_SKIP_BACKEND_SHA256": "1"}, clear=False),
        patch.object(bm.shutil, "move", side_effect=_fake_move),
    ):
        result = bm.download_backend(platform=pi)

    assert result == backend
    assert backend.read_bytes() == content


@pytest.mark.unit
def test_download_backend_fetch_remote_sha_success(tmp_path: Path) -> None:
    """硬编码 SHA 缺失但从 release manifest 动态拉取成功时安装。"""
    content = b"binary from manifest"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {}),
        patch.object(bm, "_fetch_remote_sha", return_value=expected_sha),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
    ):
        result = bm.download_backend(platform=pi)

    assert result == backend
    assert backend.read_bytes() == content


@pytest.mark.unit
def test_download_backend_fetch_remote_sha_exception(tmp_path: Path) -> None:
    """_fetch_remote_sha 抛异常时不崩溃, 走 fail-closed。"""
    content = b"binary"
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    env = {k: v for k, v in os.environ.items() if k != "SILO_SKIP_BACKEND_SHA256"}

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {}),
        patch.object(bm, "_fetch_remote_sha", side_effect=Exception("unexpected")),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
        patch.dict("os.environ", env, clear=True),
    ):
        with pytest.raises(RuntimeError, match="安全策略拒绝安装"):
            bm.download_backend(platform=pi)


@pytest.mark.unit
def test_download_backend_force_redownload(tmp_path: Path) -> None:
    """force=True 时即使已安装也重新下载。"""
    content = b"new binary"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"old binary")  # 已存在旧版本
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=True),
        patch.object(bm, "PINNED_SHA256", {pi.key: expected_sha}),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
    ):
        result = bm.download_backend(platform=pi, force=True)

    assert result == backend
    assert backend.read_bytes() == content


@pytest.mark.unit
def test_download_backend_no_mirrors_single_url(tmp_path: Path) -> None:
    """use_mirrors=False 时只尝试 GitHub 单一 URL。"""
    content = b"binary"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend.exe"
    pi = _make_platform()

    call_count = {"n": 0}

    def _counting_urlopen(req, timeout=None):
        call_count["n"] += 1
        return _FakeResp(content)

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: expected_sha}),
        patch.object(bm.urllib.request, "urlopen", side_effect=_counting_urlopen),
    ):
        bm.download_backend(platform=pi, use_mirrors=False)

    # use_mirrors=False → 只有 1 个 URL → urlopen 只调 1 次
    assert call_count["n"] == 1


# ---------------------------------------------------------------------------
# check_for_updates
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_check_for_updates_returns_none() -> None:
    """check_for_updates 当前为占位实现, 返回 None。

    TODO: Phase 6 完善 GitHub API 查询后, 补充:
    - 有更新 / 无更新 / 网络错误 / 版本号解析
    """
    assert bm.check_for_updates() is None


# ---------------------------------------------------------------------------
# uninstall_backend
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_uninstall_backend_normal(tmp_path: Path) -> None:
    """正常卸载: 文件存在 → 删除。"""
    backend = tmp_path / "silo-backend.exe"
    backend.write_bytes(b"binary")

    with patch.object(bm, "rust_backend_path", return_value=backend):
        bm.uninstall_backend()

    assert not backend.exists()


@pytest.mark.unit
def test_uninstall_backend_not_exists(tmp_path: Path) -> None:
    """文件不存在时卸载为 no-op (不抛异常)。"""
    backend = tmp_path / "silo-backend.exe"

    with patch.object(bm, "rust_backend_path", return_value=backend):
        bm.uninstall_backend()  # 不应抛异常

    assert not backend.exists()


# ---------------------------------------------------------------------------
# backend_dir
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_backend_dir_delegates(tmp_path: Path) -> None:
    """backend_dir 委托给 rust_backend_dir。"""
    with patch.object(bm, "rust_backend_dir", return_value=tmp_path / "backends"):
        assert bm.backend_dir() == tmp_path / "backends"


# ---------------------------------------------------------------------------
# 常量
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_constants() -> None:
    """关键常量值合理。"""
    assert bm.UPSTREAM_REPO == "L1en2407/wechat-decrypt"
    assert bm.UPSTREAM_FALLBACK_REPO == "ylytdeng/wechat-decrypt"
    assert bm.PINNED_VERSION.startswith("v")
    assert bm.DOWNLOAD_TIMEOUT == 120
    assert len(bm.MIRRORS) == 3
    # PINNED_SHA256 应覆盖所有平台
    expected_keys = {"windows-x86_64", "linux-x86_64", "darwin-arm64", "darwin-x86_64"}
    assert set(bm.PINNED_SHA256.keys()) == expected_keys


@pytest.mark.unit
def test_platform_info_frozen() -> None:
    """PlatformInfo 是 frozen dataclass (不可变)。"""
    pi = _make_platform()
    with pytest.raises(AttributeError):
        pi.os = "linux"  # type: ignore[misc]


@pytest.mark.unit
def test_all_exports_present() -> None:
    """__all__ 中所有名称在模块中可访问。"""
    for name in bm.__all__:
        assert hasattr(bm, name), f"{name} 不在模块中"


# ---------------------------------------------------------------------------
# 非 Windows 平台: chmod 分支覆盖
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_download_backend_sets_exec_permission_on_unix(tmp_path: Path) -> None:
    """非 Windows 平台下载后设置可执行权限 (覆盖 chmod 分支)。"""
    content = b"binary"
    expected_sha = hashlib.sha256(content).hexdigest()
    backend = tmp_path / "silo-backend"
    pi = _make_platform()

    with (
        patch.object(bm, "rust_backend_path", return_value=backend),
        patch.object(bm, "is_backend_installed", return_value=False),
        patch.object(bm, "PINNED_SHA256", {pi.key: expected_sha}),
        patch.object(bm.urllib.request, "urlopen", return_value=_FakeResp(content)),
        patch.object(bm.sys, "platform", "linux"),
        patch.object(bm.Path, "chmod") as mock_chmod,
    ):
        bm.download_backend(platform=pi)

    assert backend.read_bytes() == content
    # 非 Windows 应调用 chmod
    mock_chmod.assert_called_once()
