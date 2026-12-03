"""WeChat 安装与数据目录自动发现 (R3 新增)。

v1 的 WeChat 后端要求用户手填 ``db_dir`` 绝对路径, 普通用户根本不知道
``%APPDATA%\\..\\Documents\\xwechat_files\\<wxid>\\db_storage`` 在哪。
v2 自动发现:

    1. 扫注册表找 Weixin.exe 安装路径 (Windows)
    2. 枚举 ``xwechat_files/*/db_storage/`` (微信 4.x) 找所有账号
    3. 检测微信版本 (3.9.x vs 4.x), schema 不同
    4. 返回结构化 :class:`WeChatInstallation`

支持平台:
    - Windows: 注册表 + 文件系统扫描
    - macOS: ``/Applications/WeChat.app`` + ``~/Library/Containers/com.tencent.xinWeChat``
    - Linux: 微信官方 Linux 版 (``~/.config/wechat``)
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

log = logging.getLogger(__name__)


class WeChatVersion(StrEnum):
    """微信大版本 (schema 差异显著)。"""

    UNKNOWN = "unknown"
    V3 = "3.x"  # 微信 3.9.x 及更早 (MSG0.db / MicroMsg.db / Misc.db)
    V4 = "4.x"  # 微信 4.0+ (xwechat_files / message_N.db / contact.db)
    MAC = "mac"
    LINUX = "linux"


@dataclass(slots=True)
class WeChatAccount:
    """单个微信账号的发现结果。"""

    wxid: str  # 微信内部 id (目录名)
    db_storage_dir: Path  # db_storage 目录 (含加密 db)
    display_name: str = ""  # 备注名 (从 contact.db 无法解密时为空)
    db_count: int = 0  # db_storage 下的 .db 文件数
    last_modified: float = 0.0  # 最近修改时间 (判断哪个是活跃账号)


@dataclass(slots=True)
class WeChatInstallation:
    """WeChat 安装与账号发现结果。"""

    found: bool = False
    version: WeChatVersion = WeChatVersion.UNKNOWN
    install_dir: Path | None = None
    exe_path: Path | None = None
    is_running: bool = False
    accounts: list[WeChatAccount] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def primary_account(self) -> WeChatAccount | None:
        """最可能是当前活跃的账号 (按 last_modified 排序)。"""
        if not self.accounts:
            return None
        return max(self.accounts, key=lambda a: a.last_modified)

    @property
    def summary(self) -> str:
        """人类可读摘要 (CLI/UI 展示用)。"""
        if not self.found:
            return "未发现微信安装"
        parts = [f"{self.version.value}"]
        if self.is_running:
            parts.append("运行中")
        if self.accounts:
            parts.append(f"{len(self.accounts)} 个账号")
        if self.exe_path:
            parts.append(str(self.exe_path.parent))
        return ", ".join(parts)


# ---------------------------------------------------------------------------
# Windows 发现
# ---------------------------------------------------------------------------


_WIN_REGISTRY_KEYS = [
    r"HKLM\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Weixin",
    r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Weixin",
    r"HKCU\SOFTWARE\Tencent\Weixin",
    r"HKCU\SOFTWARE\Tencent\WeChat",
]

_WIN_DATA_DIRS = [
    # 微信 4.x: 用户可自定义数据目录, 按优先级尝试
    # 1. 环境变量显式指定 (最高优先级)
    *([Path(p) for p in [os.environ.get("SILO_WECHAT_DATA_DIR", "")] if p]),
    # 2. 默认 Documents/xwechat_files
    Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "xwechat_files",
    # 3. D 盘 (常见自定义位置)
    Path("D:/xwechat_files"),
    Path("D:/微信/xwechat_files"),
    Path("D:/微信chat/xwechat_files"),
    # 4. 兜底: APPDATA
    Path(os.environ.get("APPDATA", "")) / ".." / "Documents" / "xwechat_files",
]

_WIN_V3_DATA_DIRS = [
    # 微信 3.x: Documents/WeChat Files
    Path(os.environ.get("USERPROFILE", "~")) / "Documents" / "WeChat Files",
    Path("D:/WeChat Files"),
]


def _win_detect_install_dir() -> tuple[Path | None, WeChatVersion]:
    """通过注册表找 Weixin.exe 安装路径 (Windows)。"""
    if sys.platform != "win32":
        return None, WeChatVersion.UNKNOWN
    try:
        for key in _WIN_REGISTRY_KEYS:
            try:
                r = subprocess.run(
                    ["reg", "query", key, "/v", "InstallPath"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    check=False,
                )
                if r.returncode == 0:
                    # 输出含 "InstallPath    REG_SZ    C:\..."
                    m = re.search(r"REG_SZ\s+(.+)$", r.stdout, re.MULTILINE)
                    if m:
                        p = Path(m.group(1).strip())
                        exe = p / "Weixin.exe"
                        if exe.exists():
                            return p, WeChatVersion.V4
                        exe_v3 = p / "WeChat.exe"
                        if exe_v3.exists():
                            return p, WeChatVersion.V3
            except (OSError, subprocess.SubprocessError):
                continue
    except Exception:
        log.debug("Windows 注册表扫描失败", exc_info=True)
    return None, WeChatVersion.UNKNOWN


def _win_is_running() -> bool:
    """检测 Weixin.exe / WeChat.exe 是否在运行 (Windows)。"""
    if sys.platform != "win32":
        return False
    try:
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq Weixin.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if r.returncode == 0 and "Weixin.exe" in r.stdout:
            return True
        r = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq WeChat.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        return r.returncode == 0 and "WeChat.exe" in r.stdout
    except (OSError, subprocess.SubprocessError):
        return False


def _scan_accounts(data_root: Path, version: WeChatVersion) -> list[WeChatAccount]:
    """扫描 xwechat_files (v4) 或 WeChat Files (v3) 下的所有账号。"""
    accounts: list[WeChatAccount] = []
    if not data_root.exists():
        return accounts

    # v4: xwechat_files/<wxid>/db_storage/*.db
    # v3: WeChat Files/<wxid>/Msg/Multi/*.db + MicroMsg.db
    db_subdir = "db_storage" if version == WeChatVersion.V4 else "Msg"

    try:
        for wxid_dir in data_root.iterdir():
            if not wxid_dir.is_dir():
                continue
            wxid = wxid_dir.name
            # 跳过非账号目录 (如 All Users, Applet, Documents, all_users, Backup, Finderlive 等)
            if wxid.lower() in {
                "all users",
                "applet",
                "documents",
                "help",
                "remote",
                "backupfiles",
                "backup",
                "finderlive",
                "all_users",
            }:
                continue
            db_storage = wxid_dir / db_subdir
            if not db_storage.exists():
                # v3 的 db 可能直接在 wxid_dir 下
                if version == WeChatVersion.V3:
                    db_storage = wxid_dir
                    if not any(db_storage.glob("*.db")):
                        continue
                else:
                    continue
            # v4 实际布局: db_storage/<category>/*.db (message/, contact/, session/...)
            # 也兼容老布局: db_storage/*.db (直接在 db_storage 下)
            db_files = list(db_storage.glob("*.db"))
            if not db_files:
                # 尝试递归找子目录里的 db (微信 4.x 实际布局)
                db_files = list(db_storage.rglob("*.db"))
            if not db_files:
                continue
            # last_modified: 取最新的 db 文件 mtime
            try:
                latest_mtime = max(f.stat().st_mtime for f in db_files)
            except OSError:
                latest_mtime = 0.0
            accounts.append(
                WeChatAccount(
                    wxid=wxid,
                    db_storage_dir=db_storage,
                    db_count=len(db_files),
                    last_modified=latest_mtime,
                )
            )
    except (OSError, PermissionError) as e:
        log.warning("扫描账号目录失败: %s", e)

    return accounts


# ---------------------------------------------------------------------------
# 公共 API
# ---------------------------------------------------------------------------


def discover() -> WeChatInstallation:
    """自动发现微信安装与账号 (跨平台)。

    Returns:
        :class:`WeChatInstallation`。
    """
    result = WeChatInstallation()

    if sys.platform == "win32":
        _discover_windows(result)
    elif sys.platform == "darwin":
        _discover_macos(result)
    else:
        _discover_linux(result)

    result.found = bool(result.install_dir or result.accounts)
    return result


def _discover_windows(result: WeChatInstallation) -> None:
    """Windows 发现逻辑。"""
    install_dir, version = _win_detect_install_dir()
    result.install_dir = install_dir
    result.version = version
    result.is_running = _win_is_running()

    if install_dir:
        exe_name = "Weixin.exe" if version == WeChatVersion.V4 else "WeChat.exe"
        exe = install_dir / exe_name
        if exe.exists():
            result.exe_path = exe

    # 扫描账号: 遍历所有候选数据目录 (用户可能把数据放在 D 盘等自定义位置)
    # v4 和 v3 目录都尝试, 找到账号就停止
    all_dirs = _WIN_DATA_DIRS + _WIN_V3_DATA_DIRS
    for data_root in all_dirs:
        if not data_root.exists():
            continue
        detected_version = (
            WeChatVersion.V4 if "xwechat_files" in str(data_root).lower() else WeChatVersion.V3
        )
        accounts = _scan_accounts(data_root, detected_version)
        if accounts:
            result.accounts.extend(accounts)
            if result.version == WeChatVersion.UNKNOWN:
                result.version = detected_version
            break  # 找到账号就停止, 不继续扫其它目录

    if not result.accounts and not result.install_dir:
        result.errors.append("未找到微信安装或数据目录, 请确认微信已安装并登录过至少一次")


def _discover_macos(result: WeChatInstallation) -> None:
    """macOS 发现逻辑。"""
    apps = [Path("/Applications/WeChat.app"), Path.home() / "Applications" / "WeChat.app"]
    for app in apps:
        if app.exists():
            result.install_dir = app
            result.exe_path = app / "Contents" / "MacOS" / "WeChat"
            result.version = WeChatVersion.MAC
            break

    # macOS 数据目录 (沙盒)
    data_dirs = [
        Path.home() / "Library" / "Containers" / "com.tencent.xinWeChat" / "Data",
        Path.home() / "Library" / "Application Support" / "com.tencent.xinWeChat",
    ]
    for data_root in data_dirs:
        if data_root.exists():
            accounts = _scan_accounts(data_root, WeChatVersion.MAC)
            result.accounts.extend(accounts)


def _discover_linux(result: WeChatInstallation) -> None:
    """Linux 发现逻辑 (微信官方 Linux 版)。"""
    # 微信官方 Linux 版数据目录
    data_dirs = [
        Path.home() / ".config" / "wechat",
        Path.home() / ".local" / "share" / "wechat",
        Path("/opt/wechat"),
    ]
    for path in data_dirs:
        if path.exists() and any(path.glob("*.db")):
            result.install_dir = path
            result.version = WeChatVersion.LINUX
            accounts = _scan_accounts(path.parent, WeChatVersion.LINUX)
            result.accounts.extend(accounts)
            break


def suggest_db_dir() -> Path | None:
    """便捷封装: 返回最可能活跃账号的 db_storage 目录 (None=未发现)。"""
    live = sys.modules.get(__name__)
    current_discover = getattr(live, "discover", discover) if live is not None else discover
    inst = current_discover()
    primary = inst.primary_account
    return primary.db_storage_dir if primary else None


__all__ = [
    "WeChatAccount",
    "WeChatInstallation",
    "WeChatVersion",
    "discover",
    "suggest_db_dir",
]
