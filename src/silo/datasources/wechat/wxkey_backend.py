"""wx_key.dll 后端集成 (微信 4.x 密钥提取, DLL 注入 + Hook 方式)。

本模块集成 [ycccccccy/wx_key](https://github.com/ycccccccy/wx_key) 项目,
通过 DLL 注入 Hook ``Weixin.dll`` 的 ``setCipherKey``, 在微信自己调用该
函数时拦截 32 字节 master key。

相比 wechat-dump-rs 的暴力内存扫描, 本方法:
- 毫秒级完成 (微信读 db 即触发 Hook)
- 100% 准确 (拦截的是微信自己传入的 key, 非猜测)
- 不依赖 key 在内存中的存放模式

wx_key.dll 的 C API (见 docs/dll_usage.md)::

    InitializeHook(targetPid: uint32) -> bool       注入 + Hook 微信进程
    PollKeyData(keyBuf: char*, size: int) -> bool   非阻塞轮询, 返回 64hex key
    GetStatusMessage(buf, size, outLevel) -> bool   读取 DLL 内部日志
    CleanupHook() -> bool                           卸载 Hook 释放资源
    GetLastErrorMsg() -> const char*                错误诊断

工作流: ``InitializeHook(pid)`` → 后台线程每 100ms 轮询 ``PollKeyData``
(微信读 db 时触发 Hook, key 写入共享内存) → 拿到 key → ``CleanupHook()``。

安全: DLL 是外部二进制, 本项目不分发它, 首次运行时从官方 release 下载
(降低法律风险)。仅做 ctypes 桥接。

要求: Windows x64 + 微信正在运行 (PID 自动发现)。InitializeHook 需要
管理员权限 (PROCESS_ALL_ACCESS); 失败时 GetLastErrorMsg 返回原因。
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import shutil
import sys
import time
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from silo.platform.paths import rust_backend_dir

log = logging.getLogger(__name__)

# DLL 文件名
_WXKEY_NAMES = ("wx_key.dll", "wxkey.dll")

# wx_key 上游 (MIT 许可, 提供 wx_key.dll)
WXKEY_REPO = "ycccccccy/wx_key"
# 锁定版本 (升级时在此修改)
WXKEY_PINNED_VERSION = "v2.1.8"
# asset 命名规则: wx_key-windows-vX.Y.Z.zip
WXKEY_ASSET_TEMPLATE = "wx_key-windows-{version}.zip"

# SHA256 校验指纹 (fail-closed 供应链保护, 与 binary_manager.PINNED_SHA256 同策略)。
# 优先级: 此常量 > SILO_WXKEY_SHA256 环境变量 > release manifest (wx_key-sha256.json)。
# 三者皆无 → 拒绝下载/加载 (除非 SILO_SKIP_WXKEY_SHA256=1, 仅限开发)。
# 发布时维护者在此填入 v2.1.8 的实际指纹 (防止 mirror 投毒/MITM 注入恶意 DLL)。
WXKEY_PINNED_SHA256: str = ""

# 轮询参数
_POLL_INTERVAL = 0.1  # 100ms (文档建议)
_POLL_TIMEOUT = 60.0  # 60s 覆盖用户登录 + 触发 db 读取
_KEY_BUF_SIZE = 128  # 64hex + null, 给余量 (文档建议 >= 65)
_STATUS_BUF_SIZE = 512

# 下载超时 (秒)
_DOWNLOAD_TIMEOUT = 180


# ---------------------------------------------------------------------------
# DLL 查找
# ---------------------------------------------------------------------------


def _candidate_paths() -> list[Path]:
    """所有可能找到 wx_key.dll 的位置。"""
    paths: list[Path] = []
    # 1. silo backends 目录 (推荐位置, 纯英文路径)
    with contextlib.suppress(Exception):
        backends = rust_backend_dir()
        for name in _WXKEY_NAMES:
            paths.append(backends / name)
    # 2. 用户下载目录 (浏览器默认)
    if sys.platform == "win32":
        dl = Path(os.environ.get("USERPROFILE", "")) / "Downloads"
        for name in _WXKEY_NAMES:
            paths.append(dl / name)
        # 解压后的子目录也可能含 dll
        for sub in ("wx_key", "wx_key-windows"):
            for name in _WXKEY_NAMES:
                paths.append(dl / sub / name)
    # 3. PATH 查找
    for name in _WXKEY_NAMES:
        found = shutil.which(name)
        if found:
            paths.append(Path(found))
    # 4. 环境变量显式指定
    env_path = os.environ.get("WXKEY_PATH", "")
    if env_path:
        p = Path(env_path)
        if p.is_file():
            paths.append(p)
        elif p.is_dir():
            for name in _WXKEY_NAMES:
                paths.append(p / name)
    return paths


def find_wxkey() -> Path | None:
    """查找 wx_key.dll。

    Returns:
        路径, 或 None (未找到)。
    """
    for p in _candidate_paths():
        if p.exists() and p.is_file():
            log.debug("找到 wx_key.dll: %s", p)
            return p
    return None


def is_wxkey_available() -> bool:
    """wx_key.dll 是否可用。"""
    return find_wxkey() is not None


# ---------------------------------------------------------------------------
# DLL 下载
# ---------------------------------------------------------------------------


def _build_download_urls(version: str) -> list[str]:
    """构造下载 URL (GitHub 主 + 镜像)。"""
    asset = WXKEY_ASSET_TEMPLATE.format(version=version)
    return [
        f"https://github.com/{WXKEY_REPO}/releases/download/{version}/{asset}",
        f"https://mirrors.aliyun.com/github-release/{WXKEY_REPO}/{version}/{asset}",
        f"https://mirrors.ustc.edu.cn/github-release/{WXKEY_REPO}/{version}/{asset}",
    ]


# ---------------------------------------------------------------------------
# DLL 完整性校验 (fail-closed 供应链保护)
# ---------------------------------------------------------------------------


def _fetch_wxkey_remote_sha(version: str) -> str:
    """从 release 附带的 ``wx_key-sha256.json`` manifest 动态拉取指纹。

    manifest 约定 (与 binary_manager 的 silo-backend-sha256.json 同风格)::

        {"windows-x86_64": "<hex>"}  # 或 {"sha256": "<hex>"}

    Returns:
        SHA256 hex (小写); 拉不到返回 ""。
    """
    import json

    manifest_name = "wx_key-sha256.json"
    for url in _build_download_urls(version):
        manifest_url = url.rsplit("/", 1)[0] + "/" + manifest_name
        try:
            req = urllib.request.Request(manifest_url, headers={"User-Agent": "silo"})
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        sha = data.get("windows-x86_64") or data.get("sha256") or ""
        if isinstance(sha, str) and sha:
            return sha.lower()
    return ""


def _expected_wxkey_sha(version: str) -> str:
    """获取期望的 SHA256 (三层优先级, 全部缺失返回 "")。

    1. 模块常量 ``WXKEY_PINNED_SHA256`` (发布时维护者填入)
    2. 环境变量 ``SILO_WXKEY_SHA256`` (CI/测试/已知指纹的高级用户)
    3. release manifest ``wx_key-sha256.json`` (随 release 发布)
    """
    if WXKEY_PINNED_SHA256:
        return WXKEY_PINNED_SHA256.lower()
    env_sha = os.environ.get("SILO_WXKEY_SHA256", "").strip().lower()
    if env_sha:
        return env_sha
    return _fetch_wxkey_remote_sha(version)


def verify_wxkey_sha256(dll_path: Path, *, version: str = WXKEY_PINNED_VERSION) -> bool:
    """校验 wx_key.dll 的 SHA256 (fail-closed)。

    Args:
        dll_path: DLL 文件路径。
        version: 期望版本 (用于拉取对应 manifest)。

    Returns:
        ``True`` = 校验通过, 或 ``SILO_SKIP_WXKEY_SHA256=1`` 显式绕过 (仅开发)。
        ``False`` = 指纹不可得 (fail-closed 拒绝) 或不匹配 (疑遭篡改)。
    """
    if os.environ.get("SILO_SKIP_WXKEY_SHA256") == "1":
        log.warning("已绕过 wx_key.dll SHA256 校验 (SILO_SKIP_WXKEY_SHA256=1), 仅限开发!")
        return True

    expected = _expected_wxkey_sha(version)
    if not expected:
        log.error(
            "安全策略拒绝加载 wx_key.dll: SHA256 指纹不可得 "
            "(WXKEY_PINNED_SHA256 / SILO_WXKEY_SHA256 / release manifest 均缺失)。"
            "fail-closed 供应链保护: 维护者需填入指纹, 或用户设置 "
            "SILO_WXKEY_SHA256=<hex>, 或开发环境用 SILO_SKIP_WXKEY_SHA256=1。"
        )
        return False

    from silo.datasources.wechat.binary_manager import sha256_file

    actual = sha256_file(dll_path).lower()
    if actual != expected:
        log.error(
            "wx_key.dll SHA256 校验失败: 期望 %s, 实际 %s。"
            "可能下载损坏或被篡改, 拒绝加载。",
            expected,
            actual,
        )
        return False
    log.info("wx_key.dll SHA256 校验通过")
    return True


def download_wxkey(
    *,
    progress: Callable[[str], None] | None = None,
    version: str = WXKEY_PINNED_VERSION,
) -> Path | None:
    """从 GitHub release 下载 wx_key.dll 到 backends 目录。

    下载 zip → 解压提取 wx_key.dll → 校验 → 放到 rust_backend_dir()。

    Args:
        progress: 进度回调。
        version: 要下载的版本 tag。

    Returns:
        安装后的 DLL 路径, 或 None (失败/非 Windows)。
    """
    if sys.platform != "win32":
        log.warning("wx_key.dll 仅支持 Windows")
        return None

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            with contextlib.suppress(Exception):
                progress(msg)

    # 已存在则跳过
    existing = find_wxkey()
    if existing is not None:
        _log(f"wx_key.dll 已存在: {existing}")
        return existing

    target_dir = rust_backend_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    asset = WXKEY_ASSET_TEMPLATE.format(version=version)

    _log(f"下载 wx_key {version} ({asset})...")

    urls = _build_download_urls(version)
    tmp_zip = target_dir / asset

    # 逐个 URL 尝试下载
    downloaded = False
    for i, url in enumerate(urls, 1):
        _log(f"  尝试镜像 {i}/{len(urls)}: {url.split('/')[2]}")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "silo"})
            with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT) as resp:
                data = resp.read()
            tmp_zip.write_bytes(data)
            _log(f"  ✓ 下载完成 ({len(data) // (1024 * 1024)}MB)")
            downloaded = True
            break
        except Exception as e:
            _log(f"  ✗ 失败: {e}")
            with contextlib.suppress(OSError):
                tmp_zip.unlink(missing_ok=True)

    if not downloaded:
        _log("✗ 所有镜像下载失败")
        _log("  请手动下载: https://github.com/ycccccccy/wx_key/releases")
        _log(f"  解压后将 wx_key.dll 放到: {target_dir}")
        return None

    # 解压提取 wx_key.dll
    _log("解压提取 wx_key.dll...")
    dll_path = None
    try:
        with zipfile.ZipFile(tmp_zip) as zf:
            # 找 zip 里的 wx_key.dll (可能在子目录)
            dll_entries = [n for n in zf.namelist() if n.endswith(".dll") and "wx_key" in n.lower()]
            if not dll_entries:
                # 兜底: 找所有 dll
                dll_entries = [n for n in zf.namelist() if n.endswith(".dll")]
            if not dll_entries:
                _log("✗ zip 内未找到 .dll 文件")
                return None
            for entry in dll_entries:
                out_name = "wx_key.dll"  # 统一命名
                out_path = target_dir / out_name
                with zf.open(entry) as src, out_path.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                dll_path = out_path
                _log(f"  ✓ 提取 {entry} -> {out_path}")
                break  # 只取第一个 wx_key.dll
    except Exception as e:
        _log(f"✗ 解压失败: {e}")
        return None
    finally:
        with contextlib.suppress(OSError):
            tmp_zip.unlink(missing_ok=True)

    if dll_path is None or not dll_path.exists():
        _log("✗ 未能提取 wx_key.dll")
        return None

    # SHA256 fail-closed 校验 (防 mirror 投毒 / MITM 注入恶意 DLL)
    if not verify_wxkey_sha256(dll_path, version=version):
        _log("✗ wx_key.dll 完整性校验失败, 已删除 (供应链保护)")
        with contextlib.suppress(OSError):
            dll_path.unlink(missing_ok=True)
        return None

    _log(f"✓ wx_key.dll 安装完成: {dll_path}")
    return dll_path


# ---------------------------------------------------------------------------
# DLL 调用 (密钥提取核心)
# ---------------------------------------------------------------------------


def _load_dll(dll_path: Path):  # type: ignore[no-untyped-def]
    """加载 wx_key.dll 并配置导出函数签名。

    Returns:
        ctypes.WinDLL 实例 (函数签名已配置)。
    """
    dll = ctypes.WinDLL(str(dll_path))

    # InitializeHook(DWORD targetPid) -> bool
    dll.InitializeHook.argtypes = [ctypes.c_uint32]
    dll.InitializeHook.restype = ctypes.c_bool

    # PollKeyData(char* keyBuf, int size) -> bool
    dll.PollKeyData.argtypes = [ctypes.c_char_p, ctypes.c_int]
    dll.PollKeyData.restype = ctypes.c_bool

    # GetStatusMessage(char* buf, int size, int* outLevel) -> bool
    dll.GetStatusMessage.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)]
    dll.GetStatusMessage.restype = ctypes.c_bool

    # CleanupHook() -> bool
    dll.CleanupHook.argtypes = []
    dll.CleanupHook.restype = ctypes.c_bool

    # GetLastErrorMsg() -> const char*
    dll.GetLastErrorMsg.argtypes = []
    dll.GetLastErrorMsg.restype = ctypes.c_char_p

    return dll


def _drain_status(dll, log_fn: Callable[[str], None]) -> None:  # type: ignore[no-untyped-def]
    """读取并输出 DLL 内部所有积压日志。"""
    buf = ctypes.create_string_buffer(_STATUS_BUF_SIZE)
    level_map = {0: "INFO", 1: "OK", 2: "ERROR"}
    while True:
        level = ctypes.c_int(0)
        if not dll.GetStatusMessage(buf, _STATUS_BUF_SIZE, ctypes.byref(level)):
            break
        msg = buf.value.decode("utf-8", errors="replace")
        log_fn(f"[wx_key/{level_map.get(level.value, '?')}] {msg}")


def extract_key_with_wxkey(
    *,
    pid: int | None = None,
    progress: Callable[[str], None] | None = None,
    timeout: float = _POLL_TIMEOUT,
) -> str | None:
    """用 wx_key.dll 通过 DLL 注入 Hook 提取微信 master key。

    流程:
        1. 加载 wx_key.dll
        2. 找到 Weixin.exe PID
        3. ``InitializeHook(pid)`` 注入 + Hook
        4. 后台轮询 ``PollKeyData`` 直到拿到 64hex key (微信读 db 时触发)
        5. ``CleanupHook()`` 卸载 (finally 必调)

    Args:
        pid: 微信进程 PID。None 自动查找。
        progress: 进度回调。
        timeout: 轮询超时秒数。

    Returns:
        64hex master key, 或 None (失败/超时/非 Windows)。
    """
    if sys.platform != "win32":
        log.warning("wx_key.dll 仅支持 Windows")
        return None

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            with contextlib.suppress(Exception):
                progress(msg)

    dll_path = find_wxkey()
    if dll_path is None:
        _log("✗ wx_key.dll 未安装")
        return None

    # 找微信 PID
    if pid is None:
        from silo.datasources.wechat.key_extractor import find_weixin_pid

        pid = find_weixin_pid()
    if pid is None:
        _log("✗ 未找到 Weixin.exe 进程, 请确认微信正在运行")
        return None

    _log(f"🔑 加载 wx_key.dll, 注入 Weixin.exe (pid={pid})...")

    # 加载前 fail-closed 校验 (防下载后被替换 / 用户手动放置的投毒 DLL)
    if not verify_wxkey_sha256(dll_path):
        _log("✗ wx_key.dll 完整性校验失败, 拒绝加载 (供应链保护)")
        return None

    try:
        dll = _load_dll(dll_path)
    except OSError as e:
        _log(f"✗ 加载 wx_key.dll 失败: {e}")
        _log("  (DLL 可能损坏, 或与当前系统架构不匹配)")
        return None

    # InitializeHook
    try:
        ok = dll.InitializeHook(ctypes.c_uint32(pid))
    except Exception as e:
        _log(f"✗ InitializeHook 异常: {e}")
        return None

    if not ok:
        err = dll.GetLastErrorMsg()
        err_msg = err.decode("utf-8", errors="replace") if err else "未知错误"
        _log(f"✗ InitializeHook 失败: {err_msg}")
        _log("  常见原因: 1) 需要管理员权限 2) 微信版本不支持 3) DLL 已被 Hook")
        # 即使失败也要尝试清理
        with contextlib.suppress(Exception):
            dll.CleanupHook()
        return None

    # 输出初始化日志
    _drain_status(dll, _log)

    # 轮询 PollKeyData (微信读 db 时触发 Hook, key 写入共享内存)
    # wx_key.dll 的 Hook 是被动的: 必须微信自己调用 setCipherKey 才能捕获。
    # 这发生在: ① 刚登录时 ② 打开新聊天/收发消息时 ③ 微信重启后首次读 db。
    # 已登录很久的微信不会主动触发, 需要用户在微信里操作一下。
    _log(f"⏳ 等待微信触发密钥调用 (轮询 {timeout:.0f}s)...")
    _log("   👆 请在微信里: 点开一个聊天 / 收发一条消息 / 或重启微信")
    key_hex: str | None = None
    deadline = time.time() + timeout
    poll_start = time.time()
    last_hint = poll_start
    # P1-3 (密钥卫生): key_buf 提前创建到 try 外, 确保 finally 能可靠擦除它。
    # 该 ctypes buffer 是 master key 的唯一直接载体 (可变内存, 可 memset 清零)。
    key_buf = ctypes.create_string_buffer(_KEY_BUF_SIZE)
    try:
        while time.time() < deadline:
            # 先排空日志
            _drain_status(dll, _log)

            key_buf.value = b""
            if dll.PollKeyData(key_buf, _KEY_BUF_SIZE):
                raw = key_buf.value.decode("utf-8", errors="replace").strip()
                # 校验: 64 位 hex
                if len(raw) == 64 and all(c in "0123456789abcdefABCDEF" for c in raw):
                    key_hex = raw.lower()
                    _log(f"✓ master key 提取成功: {key_hex[:16]}...")
                    break
                # 格式异常, 继续轮询
                log.debug("PollKeyData 返回非 hex 数据: %r", raw[:40])

            # 每 8 秒提醒一次 (用户可能没注意到需要在微信里操作)
            now = time.time()
            if now - last_hint >= 8.0:
                remaining = int(deadline - now)
                _log(f"   ⏳ 还在等待... (剩余 {remaining}s) 请在微信里点开聊天或发条消息")
                last_hint = now

            time.sleep(_POLL_INTERVAL)
    finally:
        # P1-3 (密钥卫生): 擦除含 master key 的 ctypes buffer, 防止密钥内存残留。
        # (Python bytes/str 不可变, raw/key_hex 无法可靠擦除 — 这是 interpreter 限制;
        #  唯一可可靠清零的是 ctypes 可变 buffer, 故聚焦此处。)
        with contextlib.suppress(Exception):
            ctypes.memset(key_buf, 0, _KEY_BUF_SIZE)
        # ★ 关键: CleanupHook 必调, 否则微信进程残留 shellcode 会崩溃
        with contextlib.suppress(Exception):
            dll.CleanupHook()
        _log("✓ Hook 已卸载")

    if key_hex is None:
        _log(f"✗ 轮询超时 ({timeout:.0f}s) 未捕获到 key")
        _log("  请确保: 1) 微信已登录 2) 在微信里点开聊天触发 db 读取 3) 重试")

    return key_hex


__all__ = [
    "WXKEY_PINNED_SHA256",
    "WXKEY_PINNED_VERSION",
    "WXKEY_REPO",
    "download_wxkey",
    "extract_key_with_wxkey",
    "find_wxkey",
    "is_wxkey_available",
    "verify_wxkey_sha256",
]
