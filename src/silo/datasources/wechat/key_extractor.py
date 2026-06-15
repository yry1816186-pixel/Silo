"""微信 4.x master key 内存提取器 (包内模块)。

原理: 微信 4.x (Weixin.exe) 在进程内存中持有 32 字节的 SQLCipher master key。
该 key 用于派生所有 db 的加密密钥。

提取方法: 扫描 Weixin.exe 进程的可读内存区域, 寻找符合 SQLCipher key
特征的 32 字节序列 (配合 :func:`key_provider.verify_passphrase` 验证)。

历史: 本逻辑原在 ``scripts/extract_wechat_key.py``, 但 scripts 目录不在包内,
``auto_setup.py`` 的 ``from scripts.extract_wechat_key import ...`` 在打包/
安装运行时无法解析。本模块把提取器下沉为包内模块, 修复该导入断裂。

注意:
- 本工具仅在你自己的机器上、对你自己的微信进程运行
- 需要管理员权限才能读取其他进程内存 (或同一用户级别的进程)
- 提取的 key 只对当前登录的微信账号有效

用法::

    from silo.datasources.wechat.key_extractor import extract_key
    key_hex = extract_key(db_path)  # 64 位 hex master key, 或 None
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from silo.datasources.wechat.key_provider import (
    DBSaltInfo,
    collect_db_salts,
    verify_passphrase,
)

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Windows API 常量
# ---------------------------------------------------------------------------

PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MEM_COMMIT = 0x00001000
PAGE_READWRITE = 0x04
PAGE_READONLY = 0x02
PAGE_EXECUTE_READ = 0x20
PAGE_EXECUTE_READWRITE = 0x40
PAGE_WRITECOPY = 0x08

# 用户态地址空间上限 (64-bit Windows: 0x7FFF_FFFF_FFFF)
_USER_SPACE_MAX = 0x7FFFFFFFFFFF


def is_supported() -> bool:
    """当前平台是否支持内存提取 (仅 Windows)。"""
    return sys.platform == "win32"


def _get_kernel32():  # type: ignore[no-untyped-def]
    """惰性加载 kernel32 (非 Windows 平台不触发 DLL 加载)。"""
    import ctypes

    return ctypes.WinDLL("kernel32", use_last_error=True)


def _get_structures():  # type: ignore[no-untyped-def]
    """惰性构建 ctypes 结构体。"""
    import ctypes
    import ctypes.wintypes as wt

    class MEMORY_BASIC_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BaseAddress", ctypes.c_void_p),
            ("AllocationBase", ctypes.c_void_p),
            ("AllocationProtect", wt.DWORD),
            ("RegionSize", ctypes.c_size_t),
            ("State", wt.DWORD),
            ("Protect", wt.DWORD),
            ("Type", wt.DWORD),
        ]

    return MEMORY_BASIC_INFORMATION


# ---------------------------------------------------------------------------
# 进程定位
# ---------------------------------------------------------------------------


def find_weixin_pid() -> int | None:
    """找到 Weixin.exe 的进程 ID。

    兼容 4.x (Weixin.exe) 与 3.x (WeChat.exe)。

    Returns:
        PID, 或 None (未运行 / 非 Windows)。
    """
    if sys.platform != "win32":
        return None
    import subprocess

    for exe_name in ("Weixin.exe", "WeChat.exe"):
        try:
            r = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {exe_name}", "/FO", "CSV", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0:
            continue
        for line in r.stdout.strip().splitlines():
            if exe_name in line:
                # 格式: "Weixin.exe","1234","Console","1","123,456 K"
                parts = line.split('","')
                if len(parts) >= 2:
                    try:
                        return int(parts[1].strip('"'))
                    except ValueError:
                        continue
    return None


# ---------------------------------------------------------------------------
# 内存扫描
# ---------------------------------------------------------------------------


def scan_process_memory(pid: int, verify_fn) -> bytes | None:
    """扫描进程内存, 用 verify_fn 验证每个候选 32 字节 key。

    优化策略 (微信 4.x):
        1. 只扫 PAGE_READWRITE / PAGE_WRITECOPY 区域 (堆, key 一定在堆上)
        2. 4 字节对齐扫描
        3. 快速预过滤: 高熵 + 非全零/全FF
        4. 找到就立即返回 (verify_fn 是轻量 HMAC)

    Args:
        pid: 目标进程 ID。
        verify_fn: 接受 32 字节、返回 bool 的验证回调。

    Returns:
        匹配的 32 字节 key, 或 None。
    """
    if sys.platform != "win32":
        return None

    import ctypes

    kernel32 = _get_kernel32()
    MEMORY_BASIC_INFORMATION = _get_structures()

    handle = kernel32.OpenProcess(PROCESS_QUERY_INFORMATION | PROCESS_VM_READ, False, pid)
    if not handle:
        err = ctypes.get_last_error()
        log.error("OpenProcess 失败 (pid=%d): 错误码 %d (需要管理员权限?)", pid, err)
        return None

    try:
        address = 0
        mbi = MEMORY_BASIC_INFORMATION()
        scanned_mb = 0
        candidates_tried = 0

        while address < _USER_SPACE_MAX:
            queried = kernel32.VirtualQueryEx(
                handle, ctypes.c_void_p(address), ctypes.byref(mbi), ctypes.sizeof(mbi)
            )
            if queried == 0:
                break

            # 只扫已提交且可写的堆区域 (key 在堆上)
            is_writable_heap = (
                mbi.State == MEM_COMMIT and mbi.Protect in (PAGE_READWRITE, PAGE_WRITECOPY)
            )

            if is_writable_heap and mbi.RegionSize > 0:
                region_size = mbi.RegionSize
                base = mbi.BaseAddress or 0
                # 分块读取 (每块 32MB, 避免一次性分配过大)
                chunk_size = min(region_size, 32 * 1024 * 1024)

                for offset in range(0, region_size, chunk_size):
                    read_size = min(chunk_size, region_size - offset)
                    buf = (ctypes.c_ubyte * read_size)()
                    bytes_read = ctypes.c_size_t(0)

                    if kernel32.ReadProcessMemory(
                        handle,
                        ctypes.c_void_p(base + offset),
                        buf,
                        read_size,
                        ctypes.byref(bytes_read),
                    ):
                        data = bytes(buf[: bytes_read.value])
                        scanned_mb += len(data) // (1024 * 1024)

                        # 4 字节对齐扫描候选 key
                        for i in range(0, max(0, len(data) - 32), 4):
                            candidate = data[i : i + 32]
                            # 极快过滤: 跳过全零/全FF/低熵
                            if candidate[0] == 0 and candidate[1] == 0:
                                continue
                            if candidate == b"\xff" * 32:
                                continue
                            if len(set(candidate)) < 18:
                                continue
                            candidates_tried += 1
                            if verify_fn(candidate):
                                log.info(
                                    "找到 master key! (尝试 %d 候选, 扫描 %d MB)",
                                    candidates_tried,
                                    scanned_mb,
                                )
                                return candidate

                    # 进度日志 (每 256MB)
                    total_read = offset + chunk_size
                    if total_read % (256 * 1024 * 1024) < chunk_size and total_read > 0:
                        log.info(
                            "已扫描 ~%d MB, %d 候选...",
                            total_read // (1024 * 1024),
                            candidates_tried,
                        )

            # 下一区域
            next_addr = (mbi.BaseAddress or 0) + mbi.RegionSize
            if next_addr <= address:
                break
            address = next_addr

        log.info("扫描完毕: %d MB, %d 候选, 未找到 key", scanned_mb, candidates_tried)
        return None
    finally:
        kernel32.CloseHandle(handle)


# ---------------------------------------------------------------------------
# 高层 API
# ---------------------------------------------------------------------------


def _collect_salts_for_verify(db_path: str | Path) -> list[DBSaltInfo]:
    """为 key 验证收集 salt (兼容单个文件与目录入参)。

    修复 v2 关键 bug: ``collect_db_salts`` 原本期望目录, 但调用方传入单个 db
    文件时 ``rglob`` 不会匹配 → 返回空列表 → key 验证永远失败。
    现 ``collect_db_salts`` 已兼容文件入参, 本函数为语义清晰的薄封装。
    """
    return collect_db_salts(db_path)


def extract_key(
    db_path: str | Path,
    *,
    progress: "callable[[str], None] | None" = None,  # type: ignore[name-defined]
    pid: int | None = None,
) -> str | None:
    """从 Weixin.exe 内存提取 master key, 用 db_path 验证。

    Args:
        db_path: 加密的 db 文件或其所在目录 (用于 HMAC 验证 key 正确性)。
            修复: 现在同时接受文件与目录; v2 的 bug 是只接受目录但被传了文件。
        progress: 可选进度回调 (每步调用)。
        pid: 指定进程 PID (None 自动查找 Weixin.exe)。

    Returns:
        64 位 hex 字符串的 master key, 或 None。
    """
    if sys.platform != "win32":
        log.error("内存提取仅支持 Windows")
        return None

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            try:
                progress(msg)
            except Exception:  # noqa: BLE001
                pass

    # 优先用 wechat-dump-rs (成熟 Rust 工具, 快且准; 纯 Python PBKDF2 扫描太慢)
    try:
        from silo.datasources.wechat.wdr_backend import extract_key_with_wdr, is_wdr_available

        if is_wdr_available():
            _log("🔑 优先用 wechat-dump-rs 提取 key (Rust 加速)...")
            key_hex = extract_key_with_wdr(progress=progress)
            if key_hex:
                return key_hex
            _log("⚠ wechat-dump-rs 未能提取 key, 降级到纯 Python 扫描")
    except Exception:  # noqa: BLE001
        log.debug("wechat-dump-rs 集成异常", exc_info=True)

    if pid is None:
        pid = find_weixin_pid()
    if pid is None:
        _log("未找到 Weixin.exe 进程, 请确认微信正在运行")
        return None

    _log(f"找到 Weixin.exe (pid={pid}), 开始内存扫描...")

    # 收集 salt (从 db 第一页) — 修复: 用兼容函数同时支持文件/目录
    salts = _collect_salts_for_verify(db_path)
    if not salts:
        _log(f"无法读取 db salt: {db_path}")
        return None

    salt_info = salts[0]

    def verify(key_bytes: bytes) -> bool:
        """验证 32 字节 key 是否正确 (HMAC 比对)。"""
        try:
            return verify_passphrase(key_bytes, salt_info.page1)
        except Exception:  # noqa: BLE001
            return False

    key = scan_process_memory(pid, verify)
    if key is None:
        return None
    return key.hex()


def main() -> int:
    """CLI 入口: 提取并打印 master key (保留向后兼容 scripts/ 调用)。"""
    import logging as _logging

    _logging.basicConfig(level=_logging.INFO, format="%(message)s")

    if len(sys.argv) < 2:
        print("用法: python -m silo.datasources.wechat.key_extractor <db_path>")
        print("  db_path: 微信 db_storage 下的任意加密 db 文件或其目录")
        print("  例如: .../db_storage/contact/contact.db")
        return 1

    db_path = sys.argv[1]
    print(f"目标 db: {db_path}")
    print("⚠️  需要微信正在运行, 且当前用户有足够权限读取进程内存")
    print()

    key_hex = extract_key(db_path, progress=print)
    if key_hex:
        print()
        print("✓ master key 提取成功!")
        print(f"  key (hex): {key_hex}")
        print()
        print("将此 key 配置到 Silo:")
        print(f'  silo config set datasources.0.passphrase_hex "{key_hex}"')
        return 0
    print()
    print("✗ 未能提取 master key。可能原因:")
    print("  1. 微信未运行")
    print("  2. 权限不足 (尝试以管理员身份运行)")
    print("  3. 内存扫描策略需要调整 (微信版本更新)")
    return 1


__all__ = [
    "extract_key",
    "find_weixin_pid",
    "is_supported",
    "scan_process_memory",
]

if __name__ == "__main__":
    sys.exit(main())
