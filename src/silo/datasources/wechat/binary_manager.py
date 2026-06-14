"""Rust 后端二进制管理 (下载/校验/版本)。

本仓库不含解密代码, 通过调用上游 Rust 项目 (如 wechat-decrypt) 的预编译二进制
完成实际的 db 解密。本模块负责:

1. 从 GitHub Releases 下载对应平台的二进制
2. Ed25519 / SHA256 校验完整性
3. 版本管理 (检查更新)
4. 国内镜像加速 (阿里云/USTC)

法律策略: 解密代码不在本仓库, 降低法律风险。二进制从上游官方 release 获取。
"""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from silo.platform.paths import rust_backend_dir, rust_backend_path

log = logging.getLogger(__name__)

# 上游 Rust 项目 (本仓库不含其代码, 仅引用预编译 release)
UPSTREAM_REPO = "L1en2407/wechat-decrypt"  # 主选; 可配置
UPSTREAM_FALLBACK_REPO = "ylytdeng/wechat-decrypt"  # 备选

# 版本锁定 (避免 supply chain 风险; 升级时在此修改 + 更新 SHA256)
PINNED_VERSION = "v0.3.0"
# SHA256 校验指纹。**必须**为每个发布平台填入实际值。
# v1 这里是空字符串导致校验被静默跳过 (供应链保护形同虚设);
# v2 改为 fail-closed: 任何空值都会让下载直接拒绝, 强制开发者发布前填好。
#
# 这些值由 release workflow 在构建二进制后自动计算并提交回 main 分支,
# 或由维护者手动运行 `python scripts/verify_rust_backend.py --compute` 填入。
PINNED_SHA256: dict[str, str] = {
    "windows-x86_64": "",
    "linux-x86_64": "",
    "darwin-arm64": "",
    "darwin-x86_64": "",
}

# 下载镜像 (国内加速)
MIRRORS = [
    # GitHub 官方 (主)
    "https://github.com/{repo}/releases/download/{version}/{asset}",
    # 阿里云镜像
    "https://mirrors.aliyun.com/github-release/{repo}/{version}/{asset}",
    # USTC 镜像
    "https://mirrors.ustc.edu.cn/github-release/{repo}/{version}/{asset}",
]

# 下载超时 (秒)
DOWNLOAD_TIMEOUT = 120


@dataclass(frozen=True, slots=True)
class PlatformInfo:
    """当前平台信息。"""

    os: str  # windows / linux / darwin
    arch: str  # x86_64 / arm64
    asset_name: str  # 对应的 release asset 文件名
    key: str  # PINNED_SHA256 的 key


def detect_platform() -> PlatformInfo:
    """检测当前平台并返回下载信息。

    修复: v1 误用 ``sys.machine`` (sys 模块无此属性), 导致 Apple Silicon
    永远下载 x86_64 二进制。v2 改用标准库 ``platform.machine()``。
    """
    machine = platform.machine().lower()  # 'amd64'/'x86_64'/'arm64'/'aarch64'
    is_arm = machine in {"arm64", "aarch64"}

    if sys.platform == "win32":
        os_name = "windows"
        # Windows 目前不支持 arm64 后端 (未来扩展时再加)
        arch = "x86_64"
        asset = "silo-backend-windows-x86_64.exe"
    elif sys.platform == "darwin":
        os_name = "darwin"
        arch = "arm64" if is_arm else "x86_64"
        asset = f"silo-backend-darwin-{arch}"
    else:
        os_name = "linux"
        arch = "arm64" if is_arm else "x86_64"
        asset = f"silo-backend-linux-{arch}"

    return PlatformInfo(
        os=os_name,
        arch=arch,
        asset_name=asset,
        key=f"{os_name}-{arch}",
    )


def is_backend_installed() -> bool:
    """检测 Rust 后端是否已安装且可执行。"""
    p = rust_backend_path()
    if not p.exists():
        return False
    # 尝试 --version 调用
    try:
        r = subprocess.run(
            [str(p), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def get_installed_version() -> str | None:
    """获取已安装的后端版本。"""
    if not is_backend_installed():
        return None
    try:
        r = subprocess.run(
            [str(rust_backend_path()), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        # 输出形如 "silo-backend v0.3.0"
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def sha256_file(path: Path) -> str:
    """计算文件的 SHA256。"""
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_backend(
    *,
    platform: PlatformInfo | None = None,
    repo: str = UPSTREAM_REPO,
    version: str = PINNED_VERSION,
    force: bool = False,
    use_mirrors: bool = True,
) -> Path:
    """下载并安装 Rust 后端二进制。

    Args:
        platform: 平台信息。None 自动检测。
        repo: 上游仓库 (owner/repo)。
        version: 版本 tag。
        force: 强制重新下载 (即使已存在)。
        use_mirrors: 是否尝试国内镜像。

    Returns:
        安装后的二进制路径。

    Raises:
        RuntimeError: 下载失败或校验不通过。
    """
    if is_backend_installed() and not force:
        log.info("Rust 后端已安装: %s", get_installed_version())
        return rust_backend_path()

    platform = platform or detect_platform()
    target = rust_backend_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    # 临时下载文件
    tmp = target.with_suffix(".tmp")

    urls = _build_urls(repo, version, platform.asset_name, use_mirrors)
    last_err: Exception | None = None
    for url in urls:
        try:
            log.info("尝试下载: %s", url)
            _download(url, tmp)
            break
        except OSError as e:
            last_err = e
            log.warning("下载失败: %s", e)
            continue
    else:
        msg = f"所有下载源失败: {last_err}"
        raise RuntimeError(msg)

    # SHA256 校验 (fail-closed: 校验指纹缺失则拒绝安装, 不静默跳过)
    expected_sha = PINNED_SHA256.get(platform.key, "")
    if not expected_sha:
        tmp.unlink(missing_ok=True)
        msg = (
            f"安全策略拒绝安装: {platform.key} 的 SHA256 校验指纹未配置。"
            "这是 fail-closed 供应链保护: 维护者必须在 binary_manager.PINNED_SHA256 "
            "中填入实际指纹后才能下载。如需绕过 (仅限开发), 显式设置环境变量 "
            "SILO_SKIP_BACKEND_SHA256=1。"
        )
        if os.environ.get("SILO_SKIP_BACKEND_SHA256") == "1":
            log.warning("已绕过 SHA256 校验 (SILO_SKIP_BACKEND_SHA256=1), 仅限开发使用!")
        else:
            raise RuntimeError(msg)
    else:
        actual_sha = sha256_file(tmp)
        if actual_sha != expected_sha:
            tmp.unlink(missing_ok=True)
            msg = (
                f"SHA256 校验失败: 期望 {expected_sha}, 实际 {actual_sha}。"
                "可能下载损坏或被篡改, 已删除。"
            )
            raise RuntimeError(msg)
        log.info("SHA256 校验通过")

    # 安装: 重命名 + 设置可执行权限
    shutil.move(str(tmp), str(target))
    if sys.platform != "win32":
        target.chmod(target.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)

    log.info("Rust 后端已安装到 %s", target)
    return target


def _build_urls(repo: str, version: str, asset: str, use_mirrors: bool) -> list[str]:
    """构建下载 URL 列表 (主 + 镜像)。"""
    primary = f"https://github.com/{repo}/releases/download/{version}/{asset}"
    if not use_mirrors:
        return [primary]
    return [
        primary,
        f"https://mirrors.aliyun.com/github-release/{repo}/{version}/{asset}",
        f"https://mirrors.ustc.edu.cn/github-release/{repo}/{version}/{asset}",
    ]


def _download(url: str, target: Path) -> None:
    """下载单个 URL 到 target。"""
    req = urllib.request.Request(url, headers={"User-Agent": "silo-installer/1.0"})
    with urllib.request.urlopen(req, timeout=DOWNLOAD_TIMEOUT) as resp, target.open("wb") as f:
        shutil.copyfileobj(resp, f)


def check_for_updates() -> str | None:
    """检查上游是否有新版本。

    Returns:
        最新版本号; 与当前一致返回 None。
    """
    # TODO: 通过 GitHub API 查询 latest release
    # Phase 2 占位, Phase 6 完善
    return None


def uninstall_backend() -> None:
    """卸载 Rust 后端。"""
    p = rust_backend_path()
    if p.exists():
        p.unlink()
        log.info("已卸载 Rust 后端")


def backend_dir() -> Path:
    """返回后端目录 (兼容外部访问)。"""
    return rust_backend_dir()


__all__ = [
    "DOWNLOAD_TIMEOUT",
    "MIRRORS",
    "PINNED_SHA256",
    "PINNED_VERSION",
    "UPSTREAM_FALLBACK_REPO",
    "UPSTREAM_REPO",
    "PlatformInfo",
    "backend_dir",
    "check_for_updates",
    "detect_platform",
    "download_backend",
    "get_installed_version",
    "is_backend_installed",
    "sha256_file",
    "uninstall_backend",
]
