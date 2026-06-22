"""QApplication 装配根 (整合所有组件)。

创建 QApplication, 装配 MainWindow + Scheduler + Tray,
启动事件循环。

用法::

    from silo.app import run_app
    run_app(settings)
"""

from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from silo.core.config import SiloSettings, load_settings_with_recovery
from silo.core.repository import Repository
from silo.datasources.registry import load_builtin_backends, registry
from silo.llm.analyzer import Analyzer
from silo.llm.provider import create_provider
from silo.platform.paths import crash_flag_path, db_path
from silo.scheduler.engine import Scheduler

log = logging.getLogger(__name__)


def create_app() -> Any:
    """创建并配置 QApplication。

    Returns:
        :class:`QApplication` 实例。
    """
    import contextlib

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    # v4: HiDPI 圆角策略 PassThrough, 避免 1.25x/1.5x DPI 窗口尺寸跳变
    with contextlib.suppress(Exception):
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
        app.setApplicationName("思路 Silo")
        # v4: 版本单一来源 (原硬编码 "3.0.0" 陈旧)
        try:
            from silo import __version__

            app.setApplicationVersion(__version__)
        except Exception:
            app.setApplicationVersion("0.0.0")
        app.setOrganizationName("Silo")
        # v4: 注册 bundled 字体 (Inter / HarmonyOS Sans SC, 跨机器一致)
        try:
            from silo.ui.fonts import register_bundled_fonts

            register_bundled_fonts()
        except Exception:
            pass
    # Phase 3: 装载 i18n 翻译 (按 settings.language 加载 .qm)
    try:
        from silo.core.config import load_settings
        from silo.ui.i18n import install_translator

        install_translator(app, load_settings().language)
    except Exception:
        log.debug("i18n 翻译装载失败 (非致命)", exc_info=True)
    return app


def assemble_components(
    settings: SiloSettings | None = None,
) -> dict[str, Any]:
    """装配所有组件 (不含 UI)。

    Args:
        settings: 配置。None 加载默认。

    Returns:
        包含 ``settings``, ``repo``, ``data_sources``, ``analyzer``,
        ``scheduler`` 的字典。
    """
    settings = settings or load_settings_with_recovery()

    # 数据库
    repo = Repository(db_path())

    # 数据源
    load_builtin_backends()
    data_sources = []
    for entry in settings.datasources:
        if not entry.enabled:
            continue
        cls = registry.get(entry.backend)
        if cls is None:
            log.warning("未知数据源后端: %s", entry.backend)
            continue
        # 合并 entry 的所有字段为 config dict。
        # Bug 修复: 原用 entry.__dict__, 但 DataSourceEntry 用 pydantic extra="allow"
        # 存后端专属字段 (db_dir / passphrase_hex / wxid 等), 这些在 pydantic v2 里
        # 存在 __pydantic_extra__ 而非 __dict__, 导致数据源收到空 config ->
        # passphrase_hex='' -> 刷新跳过解密 -> 永远抓不到新消息。必须用 model_dump。
        config = {
            k: v
            for k, v in entry.model_dump().items()
            if k not in {"backend", "enabled", "display_name"}
        }
        ds = cls(config)
        data_sources.append(ds)

    # 分析器
    analyzer = Analyzer(
        settings.llm,
        provider=create_provider(settings.llm),
        chat_threshold=settings.analysis.chat_analyze_threshold,
        msg_threshold=settings.analysis.msg_analyze_threshold,
        language=settings.language,
    )

    # 调度器
    scheduler = Scheduler(
        settings=settings,
        repo=repo,
        data_sources=data_sources,
        analyzer=analyzer,
    )

    # v3.1: AI Agent 引擎 (复用 provider + data_sources)
    agent_engine = None
    try:
        from silo.agent.engine import AgentEngine

        agent_engine = AgentEngine(
            provider=analyzer.provider,
            repo=repo,
            data_sources=data_sources,
            language=settings.language,
        )
    except Exception:
        log.debug("Agent 引擎装配失败 (非致命)", exc_info=True)

    return {
        "settings": settings,
        "repo": repo,
        "data_sources": data_sources,
        "analyzer": analyzer,
        "scheduler": scheduler,
        "agent": agent_engine,
    }


def _maybe_show_wizard(settings: SiloSettings, *, app: Any) -> None:
    """G3: 首次运行时弹出引导向导。

    触发条件: ``settings.first_run`` 为 True (新用户)。
    向导完成后写回 settings.first_run = False, 之后不再弹。
    失败不致命 (无 PySide6 / 向导异常都不影响主窗口)。
    """
    if not getattr(settings, "first_run", False):
        return
    try:
        from PySide6.QtCore import QTimer

        from silo.core.config import save_settings
        from silo.ui.dialogs.wizard import OnboardingWizard

        def _show() -> None:
            try:
                wiz = OnboardingWizard()
                if wiz.exec() == OnboardingWizard.DialogCode.Accepted:
                    new_settings = wiz.build_settings(settings)
                    new_settings.first_run = False
                    save_settings(new_settings)
                    log.info("向导完成, 已保存配置")
                else:
                    settings.first_run = False
                    save_settings(settings)
            except Exception:
                log.exception("向导显示失败 (不影响主窗口)")

        # 延迟 800ms 弹出, 让主窗口先渲染
        QTimer.singleShot(800, _show)
    except Exception:
        log.debug("首次运行向导装配失败", exc_info=True)


def _needs_wechat_init(settings: SiloSettings) -> bool:
    """判断是否需要自动初始化微信数据源。

    条件: 没有 enabled 的 wechat 数据源, 或有但配置不完整。

    Bug D 修复: 原实现每次启动都对**所有**微信 db 跑一遍密钥验证
    (打开几十个 SQLCipher db, 同步 ~4-5s), 直接卡死主线程、窗口出不来。
    现在改为: 只要配置字段齐全 (passphrase_hex + db_dir + 目录存在),
    就信任它直接返回 False; 真正解密失败由 refresh 时降级处理。
    昂贵的 verify 只在字段缺失或目录不存在时才作为"兜底"跑。
    """
    from pathlib import Path

    for entry in settings.datasources:
        if entry.backend != "wechat" or not getattr(entry, "enabled", True):
            continue
        passphrase = getattr(entry, "passphrase_hex", "") or ""
        db_dir = getattr(entry, "db_dir", "") or ""
        if not (passphrase and db_dir):
            return True  # 字段不全 → 需要初始化
        # 配置齐全 → 信任; 仅当目录已失效 (换机器/重装) 才重新发现
        return not Path(db_dir).is_dir()
    return True


def _ensure_initialized(settings: SiloSettings | None) -> SiloSettings:
    """首启自动初始化: 检测到未配置时, 同步跑 auto_setup_wechat。

    双击桌面图标 = 用户期望"一切自动完成", 不该手动跑命令行。
    此函数在窗口显示前同步执行, 成功后重新加载 config 返回。

    失败不阻断启动: 返回原始 settings, 主窗口正常显示。
    """
    settings = settings or load_settings_with_recovery()

    if not _needs_wechat_init(settings):
        log.info("微信数据源已配置且有效, 跳过自动初始化")
        return settings

    log.info("检测到未配置微信数据源, 启动自动初始化...")
    log.info("首次启动: 自动配置微信数据源 (发现目录 + 提取密钥 + 首次解密)")
    log.info("若等待密钥, 请在微信窗口里点开一个聊天触发捕获")

    try:
        from silo.datasources.wechat.auto_setup import auto_setup_wechat

        result = auto_setup_wechat(progress=log.info)

        if not result.ok:
            log.warning("微信自动初始化失败: %s", result.error)
            log.warning("主窗口仍会启动, 可后续手动运行 silo setup")
            return settings

        log.info("微信初始化成功 (密钥: %s...)", result.key_hex[:16])

        # 写入 config
        from silo.core.config import (
            DataSourceEntry,
            save_settings,
        )
        from silo.core.config import (
            load_settings as _load,
        )

        fresh = _load()
        new_datasources = [e for e in fresh.datasources if e.backend != "wechat"]
        new_datasources.append(
            DataSourceEntry(
                backend="wechat",
                enabled=True,
                display_name="微信",
                db_dir=result.db_dir,
                wxid=result.wxid or "",
                passphrase_hex=result.key_hex,
            )
        )
        fresh.datasources = new_datasources
        fresh.first_run = False
        save_settings(fresh)

        # 自动配置 ollama (如果在跑)
        _try_auto_configure_ollama(fresh)

        # 触发首次解密 (避免首启空界面)
        _try_first_decrypt(result.db_dir, result.key_hex)

        return _load()

    except Exception as e:
        log.warning("自动初始化异常 (非致命): %s", e, exc_info=True)
        return settings


def _try_auto_configure_ollama(settings: SiloSettings) -> None:
    """检测本地 Ollama, 若可用且 LLM 未配置则自动设为 provider。"""
    from silo.core.config import LLMProvider, save_settings

    if settings.llm.provider != LLMProvider.NONE:
        return
    try:
        import json
        import urllib.request

        host = settings.llm.host.rstrip("/")
        with urllib.request.urlopen(f"{host}/api/tags", timeout=3) as resp:
            if resp.status != 200:
                return
            data = json.loads(resp.read().decode("utf-8"))
            models = [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return

    settings.llm.provider = LLMProvider.OLLAMA
    if models:
        qwen = [m for m in models if "qwen" in m.lower()]
        settings.llm.model = qwen[0] if qwen else models[0]
    save_settings(settings)
    log.info("检测到本地 Ollama, 已自动配置: %s", settings.llm.model)


def _try_first_decrypt(db_dir: str, key_hex: str) -> None:
    """触发首次解密, 避免 silo 启动后看到空界面。"""
    try:
        from pathlib import Path

        from silo.datasources.wechat.db_decryptor import decrypt_db_dir
        from silo.platform.paths import cache_dir

        out_dir = cache_dir() / "wechat_decrypted"
        out_dir.mkdir(parents=True, exist_ok=True)
        stats = decrypt_db_dir(Path(db_dir), out_dir, key_hex, incremental=True)
        log.info("首次解密: %d/%d 个 db 成功", stats.decrypted, stats.total)
    except Exception as e:
        log.warning("首次解密失败 (非致命): %s", e)


def _ensure_wechat_for_refresh(settings: SiloSettings) -> bool:
    """Bug 修复: 装组件/首启刷新之前先把微信进程拉起 (非阻塞).

    Silo 的微信数据源读的是实时消息流, 微信没跑时任何 refresh 都只会从硬盘
    历史 db 快照读旧数据 (甚至被 scheduler 守门直接跳过). 所以 Silo 启动时
    若启用了联动, 先把微信进程拉起来.

    重要: 本函数**只负责启动微信进程, 不阻塞等待就绪**.
    原 ensure_wechat_running 有一个最多 15 秒的就绪等待 while 循环, 放在
    run_app 主流程里会冻结整个启动 (UI 迟迟不出现). 现在:
      - 微信已在跑 → 立即返回 True (用 fast 检测, psutil 毫秒级)
      - 微信没跑 → 调 start_wechat (Popen 非阻塞, 立即返回) → 返回
    微信真正起来需要几秒, 这期间:
      - 首启 refresh 的 scheduler 守门会跳过抓取 (读到空, 不生成待办)
      - UI 后台探测线程会追踪到微信起来, 自动翻转离线 banner
      - 下一个 scheduler tick 或用户手动点刷新时读到实时消息

    失败不阻断启动: 微信拉不起时返回 False, UI 显示离线 banner.
    """
    try:
        from silo.platform.companion import (
            is_wechat_running_fast,
            start_wechat,
        )
    except Exception:
        log.debug("companion 模块不可用, 跳过微信拉起", exc_info=True)
        return False

    cfg = settings.wechat_companion

    # 微信已在跑 → 无需任何动作 (用 fast 检测, 不阻塞主流程)
    try:
        if is_wechat_running_fast():
            log.info("微信已在运行, 首启可直接读实时消息")
            return True
    except Exception:
        log.debug("fast 微信检测异常, 继续走拉起流程", exc_info=True)

    if not cfg.launch_wechat_with_silo:
        # 用户关了联动: 不拉起, 由 UI 显示离线 banner
        log.info("未启用联动拉起微信, 微信未运行 → UI 将显示离线 banner")
        return False

    # 拉起微信进程 (start_wechat 内部 Popen 非阻塞, 立即返回)
    try:
        exe = None
        if cfg.wechat_exe_path:
            from pathlib import Path

            exe = Path(cfg.wechat_exe_path)
            if not exe.exists():
                log.warning("配置的微信路径不存在: %s, 尝试自动发现", exe)
                exe = None
        ok = start_wechat(exe)
        if ok:
            log.info("已发起微信启动 (非阻塞), UI 后台探测将自动追踪就绪状态")
        else:
            log.warning("微信联动拉起失败 (非致命), UI 显示离线 banner")
        return bool(ok)
    except Exception:
        log.exception("微信拉起异常 (非致命)")
        return False


def _ensure_llm_backend_running(settings: SiloSettings) -> bool:
    """确保本地 LLM 服务在运行 (Ollama / LM Studio), 没跑就非阻塞拉起 + 预热模型。

    设计原则 (与微信拉起一致):
    - 已在跑 → 立即返回 True (毫秒级 ping)
    - 没跑但可拉起 → Popen 非阻塞启动, 不等待就绪, 返回 True
    - 找不到可执行 / 拉起失败 → 返回 False, 不阻断启动
    - 服务就绪后 → 异步预热模型 (后台线程, 不阻塞 UI/启动)

    为什么需要这个: Silo 用本地 LLM (默认 Ollama) 分析微信消息生成待办。
    两个常见故障:
    1. Ollama 服务没跑 → scheduler 拿到消息后 LLM 调用直接连不上
    2. 服务在跑但模型冷启动 (7B 模型首次加载要 1-3 分钟) → 首次刷新
       LLM 调用超时 (默认 120s), 整批消息的分析静默失败, 不生成待办
    自动拉起 + 预热后, 首个 scheduler tick 就能正常、快速地分析。

    仅对本地 provider (ollama / lmstudio) 生效; 云端 provider 不处理。
    """
    from silo.core.config import LLMProvider

    provider = settings.llm.provider
    if provider not in {LLMProvider.OLLAMA, LLMProvider.LMSTUDIO}:
        return False  # 云端 provider 或 NONE, 不处理

    host = settings.llm.host.rstrip("/")
    service_up = False
    try:
        from silo.llm.provider import _ping_local_host

        service_up = _ping_local_host(provider, host)
        if service_up:
            log.info("本地 LLM 服务已在运行 (%s)", provider.value)
    except Exception:
        log.debug("本地 LLM ping 异常, 继续走拉起流程", exc_info=True)

    # 服务没跑 → 尝试拉起
    if not service_up:
        exe = _find_local_llm_executable(provider)
        if exe is None:
            log.info("未找到 %s 可执行文件, 跳过自动拉起 (用户需手动启动)", provider.value)
            return False
        try:
            import subprocess

            kwargs: dict[str, Any] = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            proc = subprocess.Popen(
                [str(exe), "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kwargs,
            )
            log.info("已发起 %s serve 启动 (PID %s, 非阻塞)", provider.value, proc.pid)
        except Exception:
            log.warning("%s 自动拉起失败 (非致命)", provider.value, exc_info=True)
            return False

    # 异步: 确保模型可用 (没装就自动下载最优) + 预热。
    # 全部在后台 daemon 线程, 不阻塞启动。
    model = settings.llm.model
    if model:
        import threading

        def _ensure_and_warmup() -> None:
            usable = _ensure_model_available(settings, host, provider, model)
            _warmup_llm_model(provider, host, usable)

        t = threading.Thread(target=_ensure_and_warmup, name="silo-llm-warmup", daemon=True)
        t.start()
    return True


def _ensure_model_available(
    settings: SiloSettings, host: str, provider: object, configured_model: str
) -> str:
    """确保配置的模型在 Ollama 已装; 没装就自动下载最优模型。

    在后台线程内同步执行, 不阻塞主流程/启动。
    """
    from silo.core.config import LLMProvider

    if provider != LLMProvider.OLLAMA:
        return configured_model

    from silo.llm.models import list_ollama_models

    try:
        installed = list_ollama_models(host, timeout=3.0)
    except Exception:
        installed = []

    if configured_model in installed:
        log.info("配置模型 %s 已安装, 跳过下载", configured_model)
        return configured_model

    from silo.llm.models import pick_best_ollama_model

    best = pick_best_ollama_model(host)
    target = best.id if best else configured_model

    if best and best.id in installed:
        log.info("最优模型 %s 已装但非当前配置, 切换 + 持久化", best.id)
        _switch_model_in_settings(settings, best.id)
        return best.id

    fallback = settings.llm.fallback_model
    interim = fallback if fallback and fallback in installed else ""

    log.info(
        "配置模型 %s 未安装, 开始后台下载最优模型 %s (fallback=%s)",
        configured_model,
        target,
        interim or "无",
    )

    from silo.llm.ollama_pull import pull_model

    def _on_progress(completed: int, total: int) -> None:
        if total > 0:
            pct = completed * 100 // total
            log.info("模型下载中: %d%%", pct)

    ok = pull_model(host, target, on_progress=_on_progress)
    if ok:
        log.info("模型 %s 下载完成, 切换为当前模型", target)
        _switch_model_in_settings(settings, target)
        return target
    log.warning("模型 %s 下载失败, 降级 fallback=%s", target, interim or "无")
    return interim or configured_model


def _switch_model_in_settings(settings: SiloSettings, new_model: str) -> None:
    """把新模型名写入配置并持久化 (下载完成后切换)。"""
    settings.llm.model = new_model
    try:
        from silo.core.config import save_settings

        save_settings(settings)
    except Exception:
        log.debug("持久化新模型名失败 (内存已更新)", exc_info=True)


def _warmup_llm_model(provider: object, host: str, model: str) -> None:
    """后台预热: 向 Ollama 发一个极简 chat 请求, 触发模型加载进内存。

    在独立 daemon 线程跑, 超时/失败都不影响主流程。Ollama 首次推理
    可能要 1-3 分钟 (从磁盘加载 4.7GB 模型权重), 这里给 300s 宽限。
    预热完成后, analyzer 的真实调用就能在几秒内完成。
    """
    import json
    import urllib.request

    from silo.core.config import LLMProvider

    if provider != LLMProvider.OLLAMA:
        return  # LM Studio / 其他: 预热策略不同, 暂不处理
    url = f"{host}/api/chat"
    payload = json.dumps(
        {"model": model, "messages": [{"role": "user", "content": "hi"}], "stream": False}
    ).encode("utf-8")
    log.info("预热 LLM 模型 %s (后台, 可能需 1-3 分钟首次加载)...", model)
    try:
        req = urllib.request.Request(
            url, data=payload, headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=300) as resp:
            if resp.status == 200:
                log.info("LLM 模型 %s 预热完成, 后续分析将快速响应", model)
            else:
                log.debug("LLM 预热返回非 200: %s", resp.status)
    except Exception:
        log.debug("LLM 预热失败 (非致命, 首次分析会自行重试)", exc_info=True)


def _find_local_llm_executable(provider: object) -> Path | None:
    """定位本地 LLM 可执行文件 (Ollama / LM Studio)。

    查找顺序:
    1. PATH 上的 ollama / lms
    2. Windows 默认安装目录 (%LOCALAPPDATA%\\Programs\\Ollama)
    3. macOS / Linux 常见路径
    """
    from silo.core.config import LLMProvider

    name = "ollama" if provider == LLMProvider.OLLAMA else "lms"
    # 1. PATH
    exe = shutil.which(name)
    if exe:
        return Path(exe)
    # 2. Windows 默认安装位置 (Ollama 安装器装到 %LOCALAPPDATA%\\Programs\\Ollama)
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        if local and provider == LLMProvider.OLLAMA:
            cand = Path(local) / "Programs" / "Ollama" / "ollama.exe"
            if cand.exists():
                return cand
        # PATH 上的 ollama.exe (which 在某些环境可能漏)
        if provider == LLMProvider.OLLAMA:
            for p in os.environ.get("PATH", "").split(os.pathsep):
                cand = Path(p) / "ollama.exe"
                if cand.exists():
                    return cand
    # 3. macOS
    if sys.platform == "darwin":
        for cand in (Path("/usr/local/bin/ollama"), Path("/opt/homebrew/bin/ollama")):
            if cand.exists():
                return cand
    return None


# ---- 崩溃恢复 (crash flag 哨兵) ---------------------------------------------


def _pid_alive(pid: int) -> bool:
    """跨平台判断 pid 进程是否存活。

    用于崩溃恢复哨兵校验: 残留哨兵的 pid 若仍存活, 说明是双开场景
    (另一实例在跑), 不应判定为崩溃。
    """
    if pid <= 0:
        return False
    try:
        import psutil

        return bool(psutil.pid_exists(pid))
    except ImportError:
        pass
    import sys

    if sys.platform == "win32":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000
            handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _parse_sentinel_pid(flag: Path) -> int | None:
    """从哨兵文件解析 pid 字段。

    Returns:
        pid 整数; 损坏/缺失返回 None。
    """
    try:
        content = flag.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("pid="):
            raw = line[4:].strip()
            try:
                pid = int(raw)
                if pid > 0:
                    return pid
            except ValueError:
                return None
    return None


def _write_sentinel_atomic(flag: Path, content: str) -> None:
    """原子写哨兵文件: 写到临时文件 + os.replace, 避免半截文件。

    os.replace 在同文件系统上是原子的 (POSIX 保证; Windows 上也原子)。
    写到一半崩溃时, 临时文件残留但目标文件不被破坏 → 下次启动读到的是
    完整的旧内容 (或不存在), 不会误判。
    """
    import tempfile

    flag.parent.mkdir(parents=True, exist_ok=True)
    # 在同目录建临时文件 (必须同文件系统, os.replace 才原子)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(flag.parent), prefix=".running-", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, flag)
    except OSError:
        # 清理临时文件
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _detect_crash_and_mark_running() -> bool:
    """检测上次是否异常退出, 并写入"正在运行"哨兵文件。

    v4 PID 校验:
    - 残留哨兵存在时, 解析其 pid 字段。
    - pid 仍存活 → 双开场景 (另一实例在跑), 不算崩溃。
    - pid 已死 / 损坏 / 缺失 → 算崩溃。
    - 写入用原子 replace, 避免半截文件。

    Returns:
        ``True`` = 上次异常退出; ``False`` = 正常启动 (或双开)。
    """
    try:
        flag = crash_flag_path()
    except Exception:
        log.debug("获取 crash_flag_path 失败, 跳过崩溃检测", exc_info=True)
        return False

    crashed = False
    if flag.exists():
        residual_pid = _parse_sentinel_pid(flag)
        if residual_pid is not None and _pid_alive(residual_pid):
            # 双开: 另一实例仍在跑, 不算崩溃
            log.info(
                "检测到残留哨兵但 pid=%d 仍存活 (双开场景), 不判定为崩溃",
                residual_pid,
            )
            crashed = False
        else:
            crashed = True
            pid_msg = f" (pid={residual_pid})" if residual_pid else " (无 pid, 损坏)"
            log.warning("检测到上次运行残留的哨兵文件%s: %s (上次异常退出)",
                        pid_msg, flag)

    # 原子写入当前实例哨兵 (覆盖任何残留, 标记当前实例正在运行)
    try:
        _write_sentinel_atomic(
            flag,
            f"silo-running\npid={os.getpid()}\nstarted={time.time()}\n",
        )
    except OSError:
        log.debug("写入崩溃哨兵文件失败 (非致命)", exc_info=True)
    return crashed


def _clear_crash_flag() -> None:
    """正常退出时清除崩溃哨兵文件 (aboutToQuit 信号触发)。

    v4 双开安全: 只删 pid == 当前 pid 的哨兵。若哨兵已被另一实例覆盖
    (pid 不同), 不删它 (否则另一实例崩溃时检测不到)。
    """
    try:
        flag = crash_flag_path()
        if not flag.exists():
            return
        # 校验哨兵是否仍是自己的 (双开时另一实例可能已覆盖)
        sentinel_pid = _parse_sentinel_pid(flag)
        if sentinel_pid is not None and sentinel_pid != os.getpid():
            log.info(
                "哨兵 pid=%d 非当前进程 (%d), 不删除 (双开安全)",
                sentinel_pid, os.getpid(),
            )
            return
        flag.unlink()
    except OSError:
        log.debug("清除崩溃哨兵文件失败 (非致命)", exc_info=True)


def _show_crash_recovery_prompt(window: object) -> None:
    """启动后弹对话框提示"上次异常退出"。

    用 QMessageBox (轻量, 不依赖 ToastHost 已就绪), 给两个按钮:
    - "查看日志": 打开 logs 目录 (Windows 用 os.startfile, 其他平台用 subprocess)
    - "忽略": 关闭对话框

    失败不致命 (无 PySide6 / 测试环境均静默)。
    """
    try:
        from PySide6.QtWidgets import QMessageBox

        from silo.platform.paths import logs_dir
        from silo.ui.i18n import tr

        # 测试 / headless 环境不弹模态框, 否则 dlg.exec() 永久阻塞
        if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("SILO_HEADLESS"):
            log.info("测试 / headless 环境, 跳过崩溃恢复对话框")
            return

        msg = QMessageBox(window)  # type: ignore[arg-type]
        msg.setIcon(QMessageBox.Icon.Warning)
        msg.setWindowTitle(tr("上次异常退出"))
        msg.setText(tr("Silo 上次运行时异常退出。你的数据是安全的。"))
        msg.setInformativeText(tr("如需排查原因, 可查看日志文件。"))
        view_btn = msg.addButton(tr("查看日志"), QMessageBox.ButtonRole.AcceptRole)
        ignore_btn = msg.addButton(tr("忽略"), QMessageBox.ButtonRole.RejectRole)
        msg.setDefaultButton(ignore_btn)
        msg.exec()

        if msg.clickedButton() is view_btn:
            _open_logs_dir(logs_dir())
    except Exception:
        log.debug("崩溃恢复对话框显示失败 (非致命)", exc_info=True)


def _open_logs_dir(logs_dir: Path) -> None:
    """跨平台打开日志目录 (Windows 用 explorer, macOS 用 open, Linux 用 xdg-open)。"""
    try:
        if sys.platform == "win32":
            # 优先 os.startfile (Windows 独有, 打开资源管理器)
            os.startfile(str(logs_dir))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            import subprocess

            subprocess.Popen(["open", str(logs_dir)])
        else:
            import subprocess

            subprocess.Popen(["xdg-open", str(logs_dir)])
    except Exception:
        log.debug("打开日志目录失败 (非致命)", exc_info=True)


def run_app(settings: SiloSettings | None = None) -> int:
    """启动完整应用 (UI + 调度器)。

    Args:
        settings: 配置。None 加载默认。

    Returns:
        Qt 退出码。
    """
    from silo.ui.main_window import MainWindow

    app = create_app()

    # R5: 安装全局崩溃处理器 (未处理异常 → 写本地 crash log + 弹对话框)
    try:
        from silo.platform.crash_reporter import install_crash_handler

        install_crash_handler()
    except Exception:
        log.debug("崩溃处理器安装失败 (非致命)", exc_info=True)

    # 崩溃恢复: 检测上次是否异常退出 (哨兵文件残留), 并写入本次启动哨兵
    crashed_last_time = _detect_crash_and_mark_running()

    # 正常退出时清除哨兵 (aboutToQuit 信号触发, 崩溃时残留)
    try:
        app.aboutToQuit.connect(_clear_crash_flag)
    except Exception:
        log.debug("aboutToQuit 连接失败 (非致命)", exc_info=True)

    # v3.0.3: 双击首启自动初始化 (无需命令行 setup)
    # 检测: 首次运行 OR 无有效 wechat 数据源 → 后台自动跑 auto_setup
    settings = _ensure_initialized(settings)

    # Bug 修复: 微信数据源读实时消息流, 必须在装组件/首启刷新之前先把微信拉起.
    # 原顺序装完组件才拉微信, 导致首启刷新时微信还没起来, scheduler 守门会跳过抓取.
    _ensure_wechat_for_refresh(settings)

    # 自动拉起本地 LLM 服务 (Ollama): 没跑时 scheduler 拿到消息也没法分析,
    # 永远不生成新待办。非阻塞启动, 不等待就绪。
    _ensure_llm_backend_running(settings)

    components = assemble_components(settings)
    scheduler: Scheduler = components["scheduler"]
    repo: Repository = components["repo"]

    # F2: 微信 ↔ Silo 联动启动 (拉起动作已前置到 _ensure_wechat_for_refresh;
    # 此处只装配退出监控, 不重复拉起 — 避免那个最多 15s 的就绪等待阻塞启动)
    try:
        from silo.platform.companion import apply_companion_config

        apply_companion_config(
            components["settings"].wechat_companion,
            launch=False,  # 拉起已在 _ensure_wechat_for_refresh 完成
        )
    except Exception:
        log.debug("联动启动装配失败 (非致命)", exc_info=True)

    # 创建主窗口
    window = MainWindow(
        repo=repo,
        scheduler=scheduler,
        initial_theme=components["settings"].ui.theme,
        agent_engine=components.get("agent"),
    )

    # 连接: 刷新请求 -> 调度器; 待办操作; 文件操作
    # (接线逻辑拆至 silo.app_wiring, 这里只做 connect)
    from silo import app_wiring

    app_wiring.wire_refresh(window, scheduler)

    window.todo_action.connect(
        lambda todo_id, action: app_wiring.handle_todo_action(
            repo, todo_id, action, window=window, components=components
        )
    )
    window.file_action.connect(
        lambda file_id, action: app_wiring.handle_file_action(repo, file_id, action)
    )
    # Phase 4 Task 18.3: 批量操作接线
    window.batch_action.connect(
        lambda todo_ids, action: app_wiring.handle_batch_action(
            repo, todo_ids, action, window=window
        )
    )

    # 启动调度器
    scheduler.start(run_immediately=True)

    # 注册单实例 IPC 服务端 (REFRESH/STATUS/QUIT/SHOW)
    app_wiring.setup_single_instance(app, components, window=window, scheduler=scheduler)

    # ---- R4: 系统托盘 + 原生通知 + badge 联动 ----
    app_wiring.setup_tray_and_notifications(app, window, scheduler, components)

    # ---- R4: 提醒服务 (定时扫描 due_at, 发通知) ----
    app_wiring.setup_reminder_service(app, repo, components)

    # 显示窗口 (居中 + 提到最前, 确保 pythonw/多显示器下可见)。
    # 用户显式选择启动最小化时不打扰工作流; 首次运行仍展示主窗口/向导。
    start_minimized = bool(components["settings"].ui.start_minimized) and not bool(
        getattr(components["settings"], "first_run", False)
    )
    if start_minimized:
        window.showMinimized()
        window.hide()
    else:
        window.bring_to_front()

    # G3: 首次运行自动弹引导向导 (原代码只在 silo init 才弹, 新用户直接看到空 UI)
    _maybe_show_wizard(components["settings"], app=app)

    # 崩溃恢复: 上次异常退出时弹对话框提示 (延迟到主窗口渲染后)
    if crashed_last_time:
        try:
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1200, lambda: _show_crash_recovery_prompt(window))
        except Exception:
            log.debug("崩溃恢复对话框调度失败 (非致命)", exc_info=True)

    # 1 秒后再确保一次置顶 (某些 WM 下 activateWindow 需要事件循环跑起来才生效)
    if not start_minimized:
        try:
            from PySide6.QtCore import QTimer

            def _ensure_visible() -> None:
                if not window.isVisible():
                    window.show()
                window.raise_()
                window.activateWindow()

            QTimer.singleShot(1000, _ensure_visible)
        except Exception:
            pass

    # 退出时按配置关闭微信 (默认不关, 避免误关用户正在用的微信)
    app_wiring.setup_quit_handler(app, components)

    log.info("思路 Silo 已启动")
    return int(app.exec())


def run_headless(settings: SiloSettings | None = None) -> int:
    """无界面模式 (仅调度器)。

    Args:
        settings: 配置。

    Returns:
        永不返回 (阻塞直到 Ctrl+C)。
    """
    import signal

    settings = _ensure_initialized(settings)

    # 无界面模式同样需要拉起本地 LLM (否则无待办生成)
    _ensure_llm_backend_running(settings)

    components = assemble_components(settings)
    scheduler: Scheduler = components["scheduler"]
    scheduler.start(run_immediately=True)

    log.info("无界面模式运行, Ctrl+C 退出")

    def _sigint(sig: int, frame: object) -> None:
        log.info("收到中断信号, 退出")
        scheduler.stop()
        sys.exit(0)

    signal.signal(signal.SIGINT, _sigint)
    # 永久阻塞 (signal.pause 在 Windows 不存在)
    import threading

    threading.Event().wait()
    return 0


__all__ = [
    "assemble_components",
    "create_app",
    "run_app",
    "run_headless",
]

# <<PATCH-APP-V2-MARKER>>

# <<PATCH-APP-LAUNCH-MARKER>>
