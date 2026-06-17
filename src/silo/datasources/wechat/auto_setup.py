"""微信一键自动配置 (R6 新增)。

解决 v2 用户的核心痛点: 手动提取 master key、手动启动微信、手动配置
太繁琐。本模块实现完整闭环:

    1. 检测微信是否运行 → 没运行则自动启动
    2. 等待微信进程就绪 (key 加载到内存)
    3. 扫描进程内存提取 32 字节 master key
    4. 用 key_provider 验证 key 正确性
    5. 存到 OS keyring (或 config.toml)
    6. 返回结果供 UI 展示进度

用户视角: 只需启动 Silo, 其它全自动。如果需要扫码登录微信, Silo 会提示。

用法::

    from silo.datasources.wechat.auto_setup import auto_setup_wechat
    result = auto_setup_wechat(progress_callback=print)
    if result.ok:
        print(f"key 已配置: {result.key_hex[:16]}...")
"""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(slots=True)
class SetupResult:
    """自动配置结果。"""

    ok: bool = False
    key_hex: str = ""
    db_dir: str = ""
    wxid: str = ""
    wechat_started: bool = False  # 是否由我们启动的微信
    error: str = ""
    elapsed_seconds: float = 0.0
    steps_completed: list[str] = field(default_factory=list)


def _find_weixin_exe() -> Path | None:
    """查找 Weixin.exe 安装路径。"""
    # 1. 注册表
    if sys.platform == "win32":
        try:
            r = subprocess.run(
                ["reg", "query", r"HKCU\SOFTWARE\Tencent\Weixin", "/v", "InstallPath"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            if r.returncode == 0:
                import re

                m = re.search(r"REG_SZ\s+(.+)$", r.stdout, re.MULTILINE)
                if m:
                    exe = Path(m.group(1).strip()) / "Weixin.exe"
                    if exe.exists():
                        return exe
        except Exception:
            pass
        # 2. 默认路径
        for p in [
            Path("C:/Program Files/Tencent/Weixin/Weixin.exe"),
            Path("C:/Program Files (x86)/Tencent/Weixin/Weixin.exe"),
            Path(os.environ.get("LOCALAPPDATA", ""))
            / "Programs"
            / "Tencent"
            / "Weixin"
            / "Weixin.exe",
        ]:
            if p.exists():
                return p
    return None


def _is_wechat_running() -> bool:
    """微信是否在运行。"""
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
        return r.returncode == 0 and "Weixin.exe" in r.stdout
    except Exception:
        return False


def _start_wechat(exe_path: Path) -> bool:
    """启动微信进程。"""
    try:
        subprocess.Popen(
            [str(exe_path)],
            creationflags=subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0,
        )
        log.info("已启动微信: %s", exe_path)
        return True
    except Exception as e:
        log.error("启动微信失败: %s", e)
        return False


def _wait_wechat_ready(timeout: int = 60) -> bool:
    """等待微信进程启动并加载 key 到内存。

    微信启动后需要几秒初始化, 期间 key 可能还没加载。
    等待标准: 进程存在 + 持续运行超过 8 秒 (经验值)。
    """
    deadline = time.time() + timeout
    seen = False
    seen_since = 0.0

    while time.time() < deadline:
        if _is_wechat_running():
            if not seen:
                seen = True
                seen_since = time.time()
                log.info("检测到微信进程, 等待 key 加载...")
            elif time.time() - seen_since >= 8:
                log.info("微信已就绪 (运行 %d 秒)", int(time.time() - seen_since))
                return True
        elif seen:
            # 进程消失了 (可能崩溃或用户关闭)
            log.warning("微信进程消失了, 可能需要扫码登录")
            seen = False
        time.sleep(1)

    return seen  # 超时但至少见过进程


def _check_existing_valid_key(
    db_dir: str,
    verify_db: str,
    *,
    progress: Callable[[str], None] | None = None,
) -> str | None:
    """检查已有 key (config / keyring) 是否对当前 db 仍有效。

    微信 4.x 的 master key 在重新登录后不变, 所以之前提取的 key 通常长期有效。
    如果有效, 直接复用, 跳过重新提取 (避免 wx_key.dll Hook 超时)。

    Args:
        db_dir: db_storage 目录。
        verify_db: 用于 HMAC 验证的 db 文件路径。
        progress: 进度回调。

    Returns:
        有效的 64hex key, 或 None (无已有 key / 已失效)。
    """
    # 1. 从 config 读
    from silo.core.config import load_settings

    settings = load_settings()
    existing = ""
    for entry in settings.datasources:
        if entry.backend == "wechat":
            existing = getattr(entry, "passphrase_hex", "") or ""
            break

    # 2. 从 keyring 读 (config 没有时)
    if not existing:
        try:
            from silo.platform.secret_store import load_wechat_passphrase

            existing = load_wechat_passphrase(str(db_dir)) or ""
        except Exception:
            log.debug("keyring 读取失败", exc_info=True)

    if not existing:
        return None

    # 3. HMAC 验证
    try:
        from silo.datasources.wechat.key_provider import (
            parse_passphrase,
            verify_passphrase_against_dbs,
        )

        result, _ = verify_passphrase_against_dbs(parse_passphrase(existing), db_dir)
        if result.verified > 0:
            log.info("已有 key 仍有效 (%d/%d db 通过), 复用", result.verified, result.total)
            return existing
        log.info("已有 key 已失效 (%d/%d), 需重新提取", result.verified, result.total)
    except Exception:
        log.debug("已有 key 验证异常", exc_info=True)

    return None


def _extract_key_from_memory(
    db_path: str, *, progress: Callable[[str], None] | None = None
) -> str | None:
    """从微信进程内存提取 master key (调用包内 key_extractor)。

    微信 4.x 的 key 提取优先级:
        1. wx_key.dll (DLL 注入 Hook, 推荐) — 首次运行自动下载
        2. wechat-dump-rs (Rust 暴力扫描, 兜底)
        3. 纯 Python 内存扫描 (最后兜底)

    修复 v2 关键 bug:
    - 原 ``from scripts.extract_wechat_key import ...`` 在打包/安装时无法解析
      (scripts 不在包内), 改用包内 :mod:`key_extractor`。
    - 原 ``collect_db_salts([db_path])`` 传入 list 包裹的文件路径,
      而 ``collect_db_salts`` 期望目录 → 静默失败。现已兼容文件入参。
    """
    # 首次运行: 确保 wx_key.dll 可用 (DLL Hook 方式, 最快最准)
    try:
        from silo.datasources.wechat.wxkey_backend import (
            download_wxkey,
            is_wxkey_available,
        )

        if not is_wxkey_available():
            if progress:
                with contextlib.suppress(Exception):
                    progress("首次运行: 正在下载 wx_key.dll (密钥提取工具)...")
            download_wxkey(progress=progress)
    except Exception:
        log.debug("wx_key.dll 自动下载失败, 降级到其它提取方法", exc_info=True)

    try:
        from silo.datasources.wechat.key_extractor import extract_key

        return extract_key(db_path, progress=progress)
    except Exception:
        log.exception("key 提取异常")
        return None


def auto_setup_wechat(
    *,
    db_dir: str | None = None,
    wxid: str | None = None,
    progress: Callable[[str], None] | None = None,
    timeout: int = 120,
) -> SetupResult:
    """一键自动配置微信数据源。

    流程:
        1. 找 db_dir (None 用 discovery 自动发现)
        2. 检查微信是否运行 → 没运行则启动
        3. 等待微信就绪
        4. 提取 master key
        5. 验证 + 持久化

    Args:
        db_dir: 微信 db_storage 目录 (None 自动发现)
        wxid: G5 多账号场景下指定账号 wxid (None 用最近活跃的主账号)
        progress: 进度回调 (每步调用)
        timeout: 总超时秒数

    Returns:
        :class:`SetupResult`
    """

    def _log(msg: str) -> None:
        log.info(msg)
        if progress:
            with contextlib.suppress(Exception):
                progress(msg)

    result = SetupResult()
    start = time.time()

    # Step 1: 定位 db_dir
    if not db_dir:
        _log("🔍 正在定位微信数据目录...")
        from silo.datasources.wechat.discovery import discover

        inst = discover()
        if not inst.primary_account:
            result.error = "未找到微信数据目录, 请确认微信已安装并登录过"
            result.elapsed_seconds = time.time() - start
            return result

        # G5: 多账号选择 —— 若指定 wxid 则匹配, 否则用 primary
        account = inst.primary_account
        all_accounts = getattr(inst, "accounts", None) or []
        if wxid and len(all_accounts) > 1:
            for acc in all_accounts:
                if getattr(acc, "wxid", None) == wxid:
                    account = acc
                    _log(f"✓ 已选择账号: {wxid}")
                    break
            else:
                _log(f"⚠ 未找到指定账号 {wxid}, 使用默认账号 {account.wxid}")
        elif len(all_accounts) > 1:
            _log(
                f"ℹ 发现 {len(all_accounts)} 个微信账号, 使用最近活跃的: {account.wxid}"
                " (可用 --wxid 指定)"
            )

        db_dir = str(account.db_storage_dir)
        result.wxid = account.wxid
        result.db_dir = db_dir
    else:
        result.db_dir = db_dir

    # 找一个实际的 db 文件用于 key 验证
    db_path_obj = Path(db_dir)
    db_files = list(db_path_obj.rglob("*.db")) if db_path_obj.is_dir() else []
    # 优先用 contact.db (小, 快)
    contact_dbs = [f for f in db_files if "contact" in f.name.lower()]
    verify_db = str(contact_dbs[0]) if contact_dbs else (str(db_files[0]) if db_files else "")
    if not verify_db:
        result.error = f"db_dir 下没有 .db 文件: {db_dir}"
        result.elapsed_seconds = time.time() - start
        return result

    result.steps_completed.append("定位数据目录")
    _log(f"✓ 数据目录: {db_dir}")

    # Step 2: 检查/启动微信
    if _is_wechat_running():
        _log("✓ 微信已在运行")
    else:
        _log("🚀 微信未运行, 正在自动启动...")
        exe = _find_weixin_exe()
        if exe is None:
            result.error = "未找到 Weixin.exe, 无法自动启动。请手动打开微信后重试。"
            result.elapsed_seconds = time.time() - start
            return result
        if not _start_wechat(exe):
            result.error = "启动微信失败"
            result.elapsed_seconds = time.time() - start
            return result
        result.wechat_started = True
        _log("⏳ 等待微信就绪 (如需扫码登录请在手机上确认)...")
        if not _wait_wechat_ready(timeout=timeout):
            result.error = (
                "微信未在超时内就绪。可能原因: 需要扫码登录、启动失败、或权限不足。"
                "请确认微信已登录后重试。"
            )
            result.elapsed_seconds = time.time() - start
            return result

    result.steps_completed.append("微信就绪")
    _log("✓ 微信已就绪")

    # Step 3: 提取 master key
    # 优化: 先检查已有 key (config / keyring) 是否仍有效, 有效就跳过提取
    # (wx_key.dll 的 Hook 是被动的 — 只有微信再次调用 setCipherKey 时才能捕获,
    #  已登录很久的微信不会再触发, 所以重复提取必然超时失败)
    key_hex = _check_existing_valid_key(db_dir, verify_db, progress=_log)
    if key_hex:
        _log(f"✓ 已有密钥仍有效, 跳过提取: {key_hex[:16]}...")
    else:
        _log("🔑 已有密钥无效或不存在, 重新提取 (优先 wx_key.dll Hook)...")
        key_hex = _extract_key_from_memory(verify_db, progress=_log)
        if not key_hex:
            result.error = (
                "密钥提取失败。可能原因:\n"
                "  1. 需要管理员权限 (wx_key.dll 注入需要 PROCESS_ALL_ACCESS)\n"
                "  2. 微信未在窗口里点开聊天触发 db 读取 (wx_key.dll Hook 是被动的)\n"
                "  3. 微信版本不兼容\n"
                "提示: 如果之前 setup 成功过, 密钥已保存, 直接运行 `silo` 即可。"
            )
            result.elapsed_seconds = time.time() - start
            return result

    result.key_hex = key_hex
    result.steps_completed.append("提取密钥")
    _log(f"✓ 密钥提取成功: {key_hex[:16]}...")

    # Step 4: 持久化 (优先 keyring, 降级 config)
    try:
        from silo.platform.secret_store import store_wechat_passphrase

        if store_wechat_passphrase(db_dir, key_hex):
            _log("✓ 密钥已安全存入 OS 密钥链")
        else:
            _log("⚠ keyring 不可用, 密钥将存入 config.toml")
    except Exception:
        log.debug("密钥存储异常 (非致命)", exc_info=True)
        _log("⚠ 密钥存储异常 (非致命)")

    result.ok = True
    result.elapsed_seconds = time.time() - start
    _log(f"✅ 微信自动配置完成 (耗时 {result.elapsed_seconds:.1f}s)")
    return result


__all__ = [
    "SetupResult",
    "auto_setup_wechat",
]
