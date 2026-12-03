"""Ollama 模型下载引擎 (``/api/pull`` 流式)。

封装 Ollama 的 ``POST /api/pull`` 端点, 逐行读取 NDJSON 进度流,
支持进度回调 + 后台线程非阻塞下载。

典型用法 (启动时自动下载缺失模型)::

    from silo.llm.ollama_pull import pull_model_async

    def on_progress(completed, total):
        pct = completed * 100 // total if total else 0
        log.info("下载中 %d%%", pct)

    def on_done(ok):
        if ok:
            log.info("模型下载完成")

    pull_model_async(host, "qwen2.5:7b-instruct-q4_K_M",
                     on_progress=on_progress, on_done=on_done)

设计:
- 纯 stdlib (urllib + threading + json), 无新依赖
- 失败静默 (daemon 线程, 不抛到主流程), 由 on_done(ok=False) 通知
- 大模型 (7B q4 ≈ 4.7GB) 下载可能数分钟~十几分钟, 默认 1800s 超时
"""

from __future__ import annotations

import contextlib
import json
import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

# 默认超时: 大模型首次下载可能很慢 (网速 + 4.7GB)
DEFAULT_PULL_TIMEOUT = 1800

# 进度回调签名: (completed_bytes, total_bytes) -> None
ProgressCallback = Callable[[int, int], None]
# 完成回调签名: (ok: bool, error: str) -> None
DoneCallback = Callable[[bool, str], None]


def pull_model(
    host: str,
    model_name: str,
    *,
    on_progress: ProgressCallback | None = None,
    timeout: int = DEFAULT_PULL_TIMEOUT,
) -> bool:
    """同步下载一个 Ollama 模型 (阻塞, 直到完成或超时)。

    Args:
        host: Ollama 服务地址 (如 ``http://localhost:11434``)。
        model_name: 模型 ID (如 ``qwen2.5:7b-instruct-q4_K_M``)。
        on_progress: 进度回调 ``(completed_bytes, total_bytes)``; None 不回调。
        timeout: 总超时秒数 (默认 1800s = 30 分钟)。

    Returns:
        True = 下载成功; False = 失败/超时/模型不存在。
    """
    url = f"{host.rstrip('/')}/api/pull"
    payload = json.dumps({"name": model_name, "stream": True}).encode("utf-8")
    log.info("开始下载 Ollama 模型 %s (从 %s)", model_name, url)

    try:
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}
        )
        # 流式读取: urlopen 返回的 response 是个 file-like, 逐行 readline
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                log.warning("Ollama /api/pull 返回 HTTP %d", resp.status)
                return False
            return _consume_pull_stream(resp, model_name, on_progress)
    except urllib.error.HTTPError as e:
        body = ""
        try:
            with contextlib.suppress(Exception):
                body = e.read().decode("utf-8", errors="replace")[:200]
        finally:
            with contextlib.suppress(Exception):
                e.close()
        log.warning("下载模型 %s 失败 (HTTPError %d): %s", model_name, e.code, body)
        return False
    except Exception as e:
        log.warning("下载模型 %s 异常: %s", model_name, e)
        return False


def _consume_pull_stream(resp: Any, model_name: str, on_progress: ProgressCallback | None) -> bool:
    """逐行读取 /api/pull 的 NDJSON 流, 解析进度 + 判定成功。

    Ollama pull 的流每行是一个 JSON, 典型序列:
        {"status":"pulling manifest"}
        {"status":"downloading","digest":"sha256:...","total":4700000000,"completed":123456}
        ... (多次 downloading, completed 递增)
        {"status":"verifying sha256 digest"}
        {"status":"writing manifest"}
        {"status":"success"}
    """
    success = False
    for raw_line in resp:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            chunk = json.loads(line)
        except json.JSONDecodeError:
            log.debug("pull 流解析失败 (跳过): %s", line[:100])
            continue

        status = chunk.get("status", "")
        if status == "success":
            success = True
            break
        if status == "downloading" and on_progress is not None:
            total = int(chunk.get("total", 0))
            completed = int(chunk.get("completed", 0))
            try:
                on_progress(completed, total)
            except Exception:
                log.debug("进度回调异常 (忽略)", exc_info=True)
        # 其他 status (pulling manifest / verifying / writing) 不需要特殊处理

    if success:
        log.info("模型 %s 下载完成", model_name)
    else:
        log.warning("模型 %s 下载未收到 success 状态 (可能已存在或中断)", model_name)
    return success


def pull_model_async(
    host: str,
    model_name: str,
    *,
    on_progress: ProgressCallback | None = None,
    on_done: DoneCallback | None = None,
    timeout: int = DEFAULT_PULL_TIMEOUT,
) -> threading.Thread:
    """非阻塞下载 (后台 daemon 线程)。

    立即返回 thread 对象; 下载在后台跑, 完成后调 ``on_done(ok, error)``。
    进度通过 ``on_progress(completed, total)`` 回调 (在下载线程内调用,
    UI 层如需更新 widget 应自行 marshal 到主线程)。

    Args:
        host: Ollama 服务地址。
        model_name: 模型 ID。
        on_progress: 进度回调 (下载线程内)。
        on_done: 完成回调 (下载线程内); ok=True 成功, error 为空串时成功。
        timeout: 总超时秒数。

    Returns:
        已 start 的 daemon Thread。
    """

    def _run() -> None:
        error = ""
        try:
            ok = pull_model(host, model_name, on_progress=on_progress, timeout=timeout)
        except Exception as e:
            ok = False
            error = str(e)
        if on_done is not None:
            try:
                on_done(ok, error)
            except Exception:
                log.debug("on_done 回调异常 (忽略)", exc_info=True)

    t = threading.Thread(target=_run, name="silo-llm-pull", daemon=True)
    t.start()
    return t


__all__ = [
    "DEFAULT_PULL_TIMEOUT",
    "pull_model",
    "pull_model_async",
]
