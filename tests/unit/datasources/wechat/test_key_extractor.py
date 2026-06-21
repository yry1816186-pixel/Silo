"""``silo.datasources.wechat.key_extractor`` 测试。

测试策略: 完全 mock Windows API (ctypes/kernel32) 与后端 (wxkey/wdr),
不读取真实进程内存。覆盖纯逻辑分支 + extract_key 状态机。

覆盖:
- is_supported: win32 / 非 win32
- _get_kernel32 / _get_structures: 返回类型正确
- find_weixin_pid: 非 Windows None / tasklist 命中 Weixin / 命中 WeChat /
  returncode 非零跳过 / subprocess 异常跳过 / 无进程 None /
  PID 解析失败跳过
- scan_process_memory: 非 Windows None / OpenProcess 失败 None /
  VirtualQueryEx 返回 0 退出 / 正常扫描命中 verify_fn /
  全零块跳过 / 4字节对齐 / 未命中 None / CloseHandle 必调 /
  next_addr 回退防死循环
- _collect_salts_for_verify: 委托 collect_db_salts
- extract_key: 非 Windows None / wxkey 可用且成功 / wxkey 可用失败降级 /
  wxkey 异常降级 / wdr 可用成功 / wdr 可用失败降级 /
  无 pid 且 find_weixin_pid None / salt 为空 None /
  scan_process_memory 命中返回 hex / 未命中返回 None
- main: 无参数用法 / 成功 / 失败
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from silo.datasources.wechat import key_extractor as ke
from silo.datasources.wechat.key_extractor import (
    _collect_salts_for_verify,
    extract_key,
    find_weixin_pid,
    is_supported,
    main,
    scan_process_memory,
)

VALID_KEY = bytes(range(32))  # 32 字节非全零


# ---------------------------------------------------------------------------
# is_supported / _get_kernel32 / _get_structures
# ---------------------------------------------------------------------------


class TestIsSupported:
    def test_win32(self) -> None:
        with patch.object(ke.sys, "platform", "win32"):
            assert is_supported() is True

    def test_non_windows(self) -> None:
        with patch.object(ke.sys, "platform", "linux"):
            assert is_supported() is False


@pytest.mark.skipif(sys.platform != "win32", reason="ctypes WinDLL 仅 Windows")
class TestKernel32AndStructures:
    def test_get_kernel32_returns_windll(self) -> None:
        k = ke._get_kernel32()
        assert k is not None

    def test_get_structures_returns_class(self) -> None:
        cls = ke._get_structures()
        assert isinstance(cls, type)
        # 实例化不报错
        inst = cls()
        assert inst is not None


# ---------------------------------------------------------------------------
# find_weixin_pid
# ---------------------------------------------------------------------------


def _completed(returncode: int = 0, stdout: str = "") -> MagicMock:
    r = MagicMock(spec=subprocess.CompletedProcess)
    r.returncode = returncode
    r.stdout = stdout
    r.stderr = ""
    return r


class TestFindWeixinPid:
    def test_non_windows_returns_none(self) -> None:
        with patch.object(ke.sys, "platform", "linux"):
            assert find_weixin_pid() is None

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_finds_weixin_exe(self) -> None:
        # 第一次 (Weixin.exe) 命中
        out = '"Weixin.exe","12345","Console","1","100 K"\n'
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", return_value=_completed(0, out)),
        ):
            assert find_weixin_pid() == 12345

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_falls_back_to_wechat_exe(self) -> None:
        # 第一次 Weixin.exe 无结果, 第二次 WeChat.exe 命中
        outputs = iter(
            [
                _completed(0, "INFO: No tasks"),
                _completed(0, '"WeChat.exe","999","Console","1","100 K"\n'),
            ]
        )
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", side_effect=lambda *a, **k: next(outputs)),
        ):
            assert find_weixin_pid() == 999

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_returncode_nonzero_skipped(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", return_value=_completed(1, "")),
        ):
            assert find_weixin_pid() is None

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_subprocess_exception_skipped(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", side_effect=OSError("no tasklist")),
        ):
            assert find_weixin_pid() is None

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_pid_parse_failure_skipped(self) -> None:
        # 第二列不是数字
        out = '"Weixin.exe","notanumber","Console","1","100 K"\n'
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", return_value=_completed(0, out)),
        ):
            assert find_weixin_pid() is None

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_no_matching_process_returns_none(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", return_value=_completed(0, "INFO: No tasks running")),
        ):
            assert find_weixin_pid() is None

    @pytest.mark.skipif(sys.platform != "win32", reason="tasklist 仅 Windows")
    def test_line_without_exe_name_skipped(self) -> None:
        # 行里没有 "Weixin.exe" → 跳过
        out = '"other.exe","111","Console"\n'
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch.object(subprocess, "run", return_value=_completed(0, out)),
        ):
            assert find_weixin_pid() is None


# ---------------------------------------------------------------------------
# scan_process_memory (mock ctypes/kernel32)
# ---------------------------------------------------------------------------


class TestScanProcessMemory:
    def test_non_windows_returns_none(self) -> None:
        with patch.object(ke.sys, "platform", "linux"):
            assert scan_process_memory(1234, lambda b: True) is None

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_openprocess_failure_returns_none(self) -> None:
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 0  # 失败
        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, lambda b: True)
        assert result is None
        fake_k.OpenProcess.assert_called_once()

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_virtualquery_returns_zero_breaks_loop(self) -> None:
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 999  # 非 0 handle
        fake_k.VirtualQueryEx.return_value = 0  # 立即退出
        fake_k.CloseHandle = MagicMock()
        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, lambda b: True)
        assert result is None
        fake_k.CloseHandle.assert_called_once_with(999)

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_finds_key_in_region(self) -> None:
        """模拟一个可写堆区域, 内含 key, verify_fn 命中。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 1
        fake_k.CloseHandle = MagicMock()

        # 构造 mbi: 第一次查询返回一个可写区域 (含 key), 第二次返回 0 退出
        mbi_instances: list[MagicMock] = []

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            if not mbi_instances:
                # 第一次: 可写区域, RegionSize=len(data), BaseAddress=0x10000
                mbi_ref._obj.State = ke.MEM_COMMIT
                mbi_ref._obj.Protect = ke.PAGE_READWRITE
                mbi_ref._obj.RegionSize = 64  # 小区域
                mbi_ref._obj.BaseAddress = 0x10000
                mbi_instances.append(mbi_ref._obj)
                return size  # 非 0
            return 0  # 退出

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex

        def fake_readprocessmemory(handle, base_addr, buf, size, bytes_read_ref):
            # 写入 64 字节: 前 32 是 key (4 字节对齐起点 0), 后 32 全零
            data = VALID_KEY + b"\x00" * 32
            for i, byte in enumerate(data):
                buf[i] = byte
            bytes_read_ref._obj.value = 64
            return True

        fake_k.ReadProcessMemory.side_effect = fake_readprocessmemory

        found: list[bytes] = []

        def verify_fn(candidate: bytes) -> bool:
            found.append(candidate)
            return candidate == VALID_KEY

        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, verify_fn)
        assert result == VALID_KEY
        assert VALID_KEY in found
        fake_k.CloseHandle.assert_called_once_with(1)

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_all_zero_block_skipped(self) -> None:
        """全零的 32 字节候选被 any() 过滤, 不调 verify_fn。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 1
        fake_k.CloseHandle = MagicMock()

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            if addr == 0 or addr.value == 0 if hasattr(addr, "value") else addr == 0:
                mbi_ref._obj.State = ke.MEM_COMMIT
                mbi_ref._obj.Protect = ke.PAGE_READWRITE
                mbi_ref._obj.RegionSize = 32
                mbi_ref._obj.BaseAddress = 0x10000
                return size
            return 0

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex

        def fake_readprocessmemory(handle, base_addr, buf, size, bytes_read_ref):
            for i in range(32):
                buf[i] = 0
            bytes_read_ref._obj.value = 32
            return True

        fake_k.ReadProcessMemory.side_effect = fake_readprocessmemory

        call_count = {"n": 0}

        def verify_fn(candidate: bytes) -> bool:
            call_count["n"] += 1
            return False

        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, verify_fn)
        assert result is None
        # 全零候选被 any() 过滤, verify_fn 不应被调用
        assert call_count["n"] == 0

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_readprocessmemory_failure_skips(self) -> None:
        """ReadProcessMemory 返回 False → 该区域跳过。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 1
        fake_k.CloseHandle = MagicMock()

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            if not hasattr(fake_virtualqueryex, "_done"):
                fake_virtualqueryex._done = True  # type: ignore[attr-defined]
                mbi_ref._obj.State = ke.MEM_COMMIT
                mbi_ref._obj.Protect = ke.PAGE_READWRITE
                mbi_ref._obj.RegionSize = 64
                mbi_ref._obj.BaseAddress = 0x10000
                return size
            return 0

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex
        fake_k.ReadProcessMemory.return_value = False  # 读取失败

        called = {"n": 0}

        def verify_fn(candidate: bytes) -> bool:
            called["n"] += 1
            return False

        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, verify_fn)
        assert result is None
        assert called["n"] == 0

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_non_writable_region_skipped(self) -> None:
        """State != MEM_COMMIT 或 Protect 不是 RW 的区域被跳过。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 1
        fake_k.CloseHandle = MagicMock()

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            if not hasattr(fake_virtualqueryex, "_done"):
                fake_virtualqueryex._done = True  # type: ignore[attr-defined]
                mbi_ref._obj.State = ke.MEM_COMMIT
                mbi_ref._obj.Protect = ke.PAGE_READONLY  # 不可写 → 跳过
                mbi_ref._obj.RegionSize = 64
                mbi_ref._obj.BaseAddress = 0x10000
                return size
            return 0

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex
        fake_k.ReadProcessMemory.return_value = True

        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, lambda b: True)
        assert result is None
        fake_k.ReadProcessMemory.assert_not_called()

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_next_addr_not_advancing_breaks(self) -> None:
        """next_addr <= address (区域大小 0) → break 防死循环。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 1
        fake_k.CloseHandle = MagicMock()

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            # RegionSize=0, BaseAddress=0 → next_addr=0 <= address(0) → break
            mbi_ref._obj.State = ke.MEM_COMMIT
            mbi_ref._obj.Protect = ke.PAGE_READWRITE
            mbi_ref._obj.RegionSize = 0
            mbi_ref._obj.BaseAddress = 0
            return size

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex

        with patch.object(ke, "_get_kernel32", return_value=fake_k):
            result = scan_process_memory(1234, lambda b: True)
        assert result is None

    @pytest.mark.skipif(sys.platform != "win32", reason="ctypes 仅 Windows")
    def test_closehandle_called_on_exception(self) -> None:
        """verify_fn 抛异常时 CloseHandle 仍被调用 (finally)。"""
        fake_k = MagicMock()
        fake_k.OpenProcess.return_value = 7
        fake_k.CloseHandle = MagicMock()

        def fake_virtualqueryex(handle, addr, mbi_ref, size):
            if not hasattr(fake_virtualqueryex, "_done"):
                fake_virtualqueryex._done = True  # type: ignore[attr-defined]
                mbi_ref._obj.State = ke.MEM_COMMIT
                mbi_ref._obj.Protect = ke.PAGE_READWRITE
                mbi_ref._obj.RegionSize = 64
                mbi_ref._obj.BaseAddress = 0x10000
                return size
            return 0

        fake_k.VirtualQueryEx.side_effect = fake_virtualqueryex

        def fake_readprocessmemory(handle, base_addr, buf, size, bytes_read_ref):
            # 在对齐偏移 0 处放入 key (非全零), 触发 verify_fn 调用
            for i, byte in enumerate(VALID_KEY):
                buf[i] = byte
            for i in range(32, 64):
                buf[i] = 1
            bytes_read_ref._obj.value = 64
            return True

        fake_k.ReadProcessMemory.side_effect = fake_readprocessmemory

        def boom(candidate: bytes) -> bool:
            raise RuntimeError("verify broke")

        # scan_process_memory 直接调 verify_fn (无 try/except), 异常会传播,
        # 但 finally 仍调 CloseHandle。
        with (
            patch.object(ke, "_get_kernel32", return_value=fake_k),
            pytest.raises(RuntimeError, match="verify broke"),
        ):
            scan_process_memory(1234, boom)
        fake_k.CloseHandle.assert_called_once_with(7)


# ---------------------------------------------------------------------------
# _collect_salts_for_verify
# ---------------------------------------------------------------------------


class TestCollectSaltsForVerify:
    def test_delegates_to_collect_db_salts(self) -> None:
        with patch.object(ke, "collect_db_salts") as cds:
            cds.return_value = ["salt1", "salt2"]
            result = _collect_salts_for_verify("/path/to/contact.db")
        cds.assert_called_once_with("/path/to/contact.db")
        assert result == ["salt1", "salt2"]

    def test_passes_path_object(self) -> None:
        with patch.object(ke, "collect_db_salts") as cds:
            cds.return_value = []
            _collect_salts_for_verify(Path("/x"))
        cds.assert_called_once()


# ---------------------------------------------------------------------------
# extract_key
# ---------------------------------------------------------------------------


class TestExtractKey:
    def test_non_windows_returns_none(self) -> None:
        with patch.object(ke.sys, "platform", "linux"):
            assert extract_key("/x.db") is None

    def test_wxkey_available_and_succeeds(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=True),
            patch(
                "silo.datasources.wechat.wxkey_backend.extract_key_with_wxkey",
                return_value="abc123",
            ),
        ):
            assert extract_key("/x.db") == "abc123"

    def test_wxkey_available_but_fails_falls_through(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=True),
            patch(
                "silo.datasources.wechat.wxkey_backend.extract_key_with_wxkey", return_value=None
            ),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            result = extract_key("/x.db")
        assert result is None

    def test_wxkey_import_exception_falls_through(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch(
                "silo.datasources.wechat.wxkey_backend.is_wxkey_available",
                side_effect=ImportError("no wxkey"),
            ),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            assert extract_key("/x.db") is None

    def test_wdr_available_and_succeeds(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=True),
            patch(
                "silo.datasources.wechat.wdr_backend.extract_key_with_wdr", return_value="wdrkey"
            ),
        ):
            assert extract_key("/x.db") == "wdrkey"

    def test_wdr_available_but_fails_falls_through(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=True),
            patch("silo.datasources.wechat.wdr_backend.extract_key_with_wdr", return_value=None),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            assert extract_key("/x.db") is None

    def test_wdr_import_exception_falls_through(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch(
                "silo.datasources.wechat.wdr_backend.is_wdr_available",
                side_effect=ImportError("no wdr"),
            ),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            assert extract_key("/x.db") is None

    def test_no_pid_and_find_returns_none(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            result = extract_key("/x.db")
        assert result is None

    def test_explicit_pid_skips_find(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "find_weixin_pid") as fwp,
            patch.object(ke, "_collect_salts_for_verify", return_value=[]),
        ):
            result = extract_key("/x.db", pid=12345)
        assert result is None
        fwp.assert_not_called()  # 显式 pid 不调 find

    def test_empty_salts_returns_none(self) -> None:
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=[]),
        ):
            result = extract_key("/x.db", pid=1)
        assert result is None

    def test_scan_finds_key_returns_hex(self) -> None:
        from silo.datasources.wechat.key_provider import DBSaltInfo

        salt = DBSaltInfo(
            rel_path="contact.db", abs_path="/x", salt_hex="00" * 16, page1=b"\x00" * 4096
        )
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=[salt]),
            patch.object(ke, "scan_process_memory", return_value=VALID_KEY),
        ):
            result = extract_key("/x.db", pid=1)
        assert result == VALID_KEY.hex()

    def test_scan_returns_none_propagates(self) -> None:
        from silo.datasources.wechat.key_provider import DBSaltInfo

        salt = DBSaltInfo(
            rel_path="contact.db", abs_path="/x", salt_hex="00" * 16, page1=b"\x00" * 4096
        )
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=[salt]),
            patch.object(ke, "scan_process_memory", return_value=None),
        ):
            assert extract_key("/x.db", pid=1) is None

    def test_verify_fn_primary_passes_cross_check_passes(self) -> None:
        """verify 内部: primary 通过 + 至少 1 个 cross_check 通过 → True。"""
        from silo.datasources.wechat.key_provider import DBSaltInfo

        # 每个 page1 用不同 bytes (避免 intern)
        salts = [
            DBSaltInfo(
                rel_path=f"{i}.db", abs_path=f"/{i}", salt_hex="00" * 16, page1=bytes([i]) * 4096
            )
            for i in range(3)
        ]
        captured_verify: dict[str, object] = {}

        def fake_scan(pid, verify_fn):
            captured_verify["fn"] = verify_fn
            # 模拟 verify_fn 被调用
            captured_verify["result_true"] = verify_fn(VALID_KEY)
            captured_verify["result_false"] = verify_fn(b"\x01" * 32)
            return VALID_KEY

        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=salts),
            patch.object(ke, "scan_process_memory", side_effect=fake_scan),
            patch("silo.datasources.wechat.key_extractor.verify_passphrase") as vp,
        ):
            # primary (salts[0]) 通过; cross_check salts[1] 通过
            vp.side_effect = lambda key, page: (
                (True, b"") if page is salts[0].page1 or page is salts[1].page1 else (False, b"")
            )
            result = extract_key("/x.db", pid=1)
        assert result == VALID_KEY.hex()
        assert captured_verify["result_true"] is True

    def test_verify_fn_primary_fails_returns_false(self) -> None:
        from silo.datasources.wechat.key_provider import DBSaltInfo

        salts = [
            DBSaltInfo(rel_path="0.db", abs_path="/0", salt_hex="00" * 16, page1=b"\x00" * 4096)
        ]
        captured = {}

        def fake_scan(pid, verify_fn):
            captured["result"] = verify_fn(VALID_KEY)
            return None

        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=salts),
            patch.object(ke, "scan_process_memory", side_effect=fake_scan),
            patch(
                "silo.datasources.wechat.key_extractor.verify_passphrase", return_value=(False, b"")
            ),
        ):
            extract_key("/x.db", pid=1)
        assert captured["result"] is False

    def test_verify_fn_primary_passes_no_cross_returns_false(self) -> None:
        """primary 通过但 cross_check 全失败 → False (单 db 不可信)。"""
        from silo.datasources.wechat.key_provider import DBSaltInfo

        # 每个 page1 用不同 bytes (避免 b"\x00"*4096 被 intern 成同一对象)
        salts = [
            DBSaltInfo(
                rel_path=f"{i}.db", abs_path=f"/{i}", salt_hex="00" * 16, page1=bytes([i]) * 4096
            )
            for i in range(3)
        ]
        captured = {}

        def fake_scan(pid, verify_fn):
            captured["result"] = verify_fn(VALID_KEY)
            return None

        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=salts),
            patch.object(ke, "scan_process_memory", side_effect=fake_scan),
            patch("silo.datasources.wechat.key_extractor.verify_passphrase") as vp,
        ):
            # primary 通过, cross_check 全失败
            vp.side_effect = lambda key, page: (
                (True, b"") if page is salts[0].page1 else (False, b"")
            )
            extract_key("/x.db", pid=1)
        assert captured["result"] is False

    def test_verify_fn_exception_returns_false(self) -> None:
        from silo.datasources.wechat.key_provider import DBSaltInfo

        salts = [
            DBSaltInfo(rel_path="0.db", abs_path="/0", salt_hex="00" * 16, page1=b"\x00" * 4096)
        ]
        captured = {}

        def fake_scan(pid, verify_fn):
            captured["result"] = verify_fn(VALID_KEY)
            return None

        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "_collect_salts_for_verify", return_value=salts),
            patch.object(ke, "scan_process_memory", side_effect=fake_scan),
            patch(
                "silo.datasources.wechat.key_extractor.verify_passphrase",
                side_effect=RuntimeError("verify broke"),
            ),
        ):
            extract_key("/x.db", pid=1)
        assert captured["result"] is False

    def test_progress_callback_invoked(self) -> None:
        msgs: list[str] = []
        with (
            patch.object(ke.sys, "platform", "win32"),
            patch("silo.datasources.wechat.wxkey_backend.is_wxkey_available", return_value=False),
            patch("silo.datasources.wechat.wdr_backend.is_wdr_available", return_value=False),
            patch.object(ke, "find_weixin_pid", return_value=None),
        ):
            extract_key("/x.db", progress=msgs.append)
        assert any("Weixin.exe" in m for m in msgs)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


class TestMain:
    def test_no_args_prints_usage(self, capsys) -> None:
        with patch.object(ke.sys, "argv", ["key_extractor"]):
            rc = main()
        assert rc == 1
        out = capsys.readouterr().out
        assert "用法" in out

    def test_success_path(self, capsys) -> None:
        with (
            patch.object(ke.sys, "argv", ["key_extractor", "/x.db"]),
            patch.object(ke, "extract_key", return_value="deadbeef" * 8),
        ):
            rc = main()
        assert rc == 0
        out = capsys.readouterr().out
        assert "提取成功" in out
        assert "deadbeef" in out

    def test_failure_path(self, capsys) -> None:
        with (
            patch.object(ke.sys, "argv", ["key_extractor", "/x.db"]),
            patch.object(ke, "extract_key", return_value=None),
        ):
            rc = main()
        assert rc == 1
        out = capsys.readouterr().out
        assert "未能提取" in out
