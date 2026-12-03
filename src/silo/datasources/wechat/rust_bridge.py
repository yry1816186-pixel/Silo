"""Rust 后端桥接层 (调用预编译二进制完成 db 解密)。

职责:
- 调用 ``silo-backend decrypt <db_dir> --passphrase <hex> --out <decrypted_dir>``
- 解析输出, 报告进度/错误
- 失败时提供清晰的诊断信息 (二进制缺失/权限/版本不匹配)

本模块**不含**任何解密算法, 仅是 subprocess 桥接。
解密算法在上游 Rust 项目, 密钥派生在 :mod:`key_provider`。
"""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from silo.datasources.wechat import binary_manager
from silo.platform.paths import rust_backend_path

log = logging.getLogger(__name__)

# 调用超时 (秒)
DECRYPT_TIMEOUT = 600  # 10 分钟, 大数据库需要


@dataclass(slots=True)
class DecryptResult:
    """解密结果。"""

    ok: bool
    output_dir: str = ""
    decrypted_count: int = 0
    failed_count: int = 0
    errors: list[str] | None = None
    stdout: str = ""
    stderr: str = ""

    @property
    def error_summary(self) -> str:
        """简要错误描述。"""
        if self.ok:
            return ""
        if self.stderr:
            return self.stderr.split("\n")[0][:200]
        if self.errors:
            return self.errors[0][:200]
        return "未知错误"


class BackendError(RuntimeError):
    """Rust 后端调用错误。"""


class BackendNotInstalledError(BackendError):
    """后端未安装。"""


def ensure_backend() -> Path:
    """确保后端已安装, 未安装则尝试下载。

    Returns:
        后端可执行文件路径。

    Raises:
        BackendNotInstalledError: 未安装且无法下载。
    """
    if binary_manager.is_backend_installed():
        return rust_backend_path()
    log.info("Rust 后端未安装, 尝试下载...")
    try:
        return binary_manager.download_backend()
    except RuntimeError as e:
        msg = f"Rust 后端下载失败: {e}"
        raise BackendNotInstalledError(msg) from e


def decrypt_databases(
    db_dir: str | Path,
    passphrase_hex: str,
    output_dir: str | Path,
    *,
    incremental: bool = True,
    timeout: int = DECRYPT_TIMEOUT,
) -> DecryptResult:
    """调用 Rust 后端解密 db 目录。

    Args:
        db_dir: 加密的 db_storage 目录。
        passphrase_hex: 64hex passphrase (wx_key 输出格式)。
        output_dir: 解密产物输出目录。
        incremental: 增量模式 (只解密变化的 db)。
        timeout: 超时秒数。

    Returns:
        :class:`DecryptResult`。

    Raises:
        BackendNotInstalledError: 后端未安装。
        BackendError: 调用失败。

    Note:
        安全: passphrase 通过 stdin 传入, **绝不**走命令行 argv
        (避免被进程列表/杀软/EDR/WMI 捕获); 详见 ``--passphrase-stdin`` 约定。
        后端二进制从 stdin 读取一行 hex, 读完即清空 stdin 缓冲。

    F3+ 修复: 优先用 wechat-dump-rs (成熟 Rust 工具), 因上游 silo-backend
    release 长期 404 不可用。纯 Python 解密器作为无外部依赖的兜底。
    """
    db_dir = Path(db_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # ---- 最优先: wechat-dump-rs (成熟工具, Rust 实现, 快且准) ----
    try:
        from silo.datasources.wechat.wdr_backend import decrypt_with_wdr, is_wdr_available

        if is_wdr_available():
            log.info("优先用 wechat-dump-rs 解密...")
            ok = decrypt_with_wdr(db_dir, output_dir, passphrase_hex)
            if ok:
                return DecryptResult(
                    ok=True,
                    output_dir=str(output_dir),
                    decrypted_count=1,  # wdr 不返回精确计数
                    failed_count=0,
                )
            log.warning("wechat-dump-rs 解密失败, 降级到纯 Python")
    except Exception as e:
        log.debug("wechat-dump-rs 解密异常, 降级: %s", e)

    # ---- 次优先: 纯 Python 解密 (无外部依赖) ----
    try:
        from silo.datasources.wechat.db_decryptor import decrypt_db_dir

        stats = decrypt_db_dir(db_dir, output_dir, passphrase_hex, incremental=incremental)
        if stats.decrypted > 0:
            return DecryptResult(
                ok=True,
                output_dir=str(output_dir),
                decrypted_count=stats.decrypted,
                failed_count=stats.failed,
                errors=stats.errors or None,
            )
        if stats.total > 0 and stats.decrypted == 0:
            log.error("纯 Python 解密全部失败 (%d 个 db), 密钥可能错误", stats.total)
            return DecryptResult(
                ok=False,
                output_dir=str(output_dir),
                decrypted_count=0,
                failed_count=stats.failed,
                errors=stats.errors or ["解密失败: 密钥错误或格式不匹配"],
            )
    except Exception as e:
        log.warning("纯 Python 解密异常, 尝试 silo-backend: %s", e)

    # ---- 回退: Rust 后端 (若已安装) ----
    if not binary_manager.is_backend_installed():
        msg = "微信数据库解密失败: 纯 Python 解密异常且 Rust 后端未安装"
        return DecryptResult(ok=False, output_dir=str(output_dir), errors=[msg])

    backend = ensure_backend()
    # 安全: passphrase 走 stdin, 不出现在 argv 里
    cmd = [
        str(backend),
        "decrypt",
        "--db-dir",
        str(db_dir),
        "--passphrase-stdin",
        "--out",
        str(output_dir),
        "--format",
        "json",
    ]
    if incremental:
        cmd.append("--incremental")

    # 日志: 永远不打印完整命令 (含路径可能含敏感目录, 但本行无 passphrase)
    log.info("调用 Rust 后端: decrypt --db-dir %s --out %s", db_dir, output_dir)
    # 注意: 不再 log.debug 完整命令; passphrase 不在任何 argv/日志路径中

    try:
        r = subprocess.run(
            cmd,
            input=passphrase_hex + "\n",  # 通过 stdin 传递, 子进程读完即丢
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired as e:
        msg = f"解密超时 ({timeout}s)"
        return DecryptResult(ok=False, output_dir=str(output_dir), errors=[msg], stderr=str(e))
    except OSError as e:
        msg = f"执行后端失败: {e}"
        raise BackendError(msg) from e

    # 解析输出
    return _parse_backend_output(r.stdout, r.stderr, r.returncode, str(output_dir))


def _parse_backend_output(
    stdout: str, stderr: str, returncode: int, output_dir: str
) -> DecryptResult:
    """解析后端 JSON 输出。"""
    ok = returncode == 0
    decrypted = 0
    failed = 0
    errors: list[str] = []

    # 尝试从 stdout 解析 JSON 结果
    try:
        result = json.loads(stdout)
        if isinstance(result, dict):
            decrypted = int(result.get("decrypted", 0))
            failed = int(result.get("failed", 0))
            if isinstance(result.get("errors"), list):
                errors = [str(e) for e in result["errors"][:20]]
    except json.JSONDecodeError:
        # 非 JSON 输出 (老版本二进制), 从文本启发式解析
        for line in stdout.splitlines():
            if "OK:" in line or "OK!" in line:
                decrypted += 1
            elif "FAIL" in line or "ERROR" in line:
                failed += 1
                if len(errors) < 20:
                    errors.append(line.strip())

    if not ok and not errors and stderr:
        errors = [line.strip() for line in stderr.splitlines()[:10] if line.strip()]

    if ok:
        log.info("解密完成: %d 成功, %d 失败", decrypted, failed)
    else:
        log.error("解密失败 (rc=%d): %s", returncode, stderr[:500])

    return DecryptResult(
        ok=ok,
        output_dir=output_dir,
        decrypted_count=decrypted,
        failed_count=failed,
        errors=errors or None,
        stdout=stdout,
        stderr=stderr,
    )


def backend_version() -> str | None:
    """查询后端版本。"""
    return binary_manager.get_installed_version()


def backend_health() -> dict[str, object]:
    """健康检查 (供 doctor 命令用)。"""
    installed = binary_manager.is_backend_installed()
    # 同时检测 wechat-dump-rs (推荐的后端)
    wdr_available = False
    wdr_path = None
    try:
        from silo.datasources.wechat.wdr_backend import find_wdr

        wdr = find_wdr()
        wdr_available = wdr is not None
        wdr_path = str(wdr) if wdr else None
    except Exception:
        pass
    return {
        "installed": installed,
        "version": backend_version() if installed else None,
        "path": str(rust_backend_path()) if installed else None,
        "platform": str(binary_manager.detect_platform().key),
        "pinned_version": binary_manager.PINNED_VERSION,
        "wdr_available": wdr_available,
        "wdr_path": wdr_path,
    }


__all__ = [
    "DECRYPT_TIMEOUT",
    "BackendError",
    "BackendNotInstalledError",
    "DecryptResult",
    "backend_health",
    "backend_version",
    "decrypt_databases",
    "ensure_backend",
]
