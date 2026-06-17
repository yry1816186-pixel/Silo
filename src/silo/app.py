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
from pathlib import Path
from typing import Any

from silo.core.config import SiloSettings, load_settings
from silo.core.repository import Repository
from silo.datasources.registry import load_builtin_backends, registry
from silo.llm.analyzer import Analyzer
from silo.llm.provider import create_provider
from silo.platform.paths import db_path
from silo.scheduler.engine import RefreshResult, Scheduler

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
    settings = settings or load_settings()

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
    settings = settings or load_settings()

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

    # 连接: 刷新请求 -> 调度器 (在后台线程跑, 避免 LLM 阻塞 UI)
    # 用 threading 而非 QThread 是因为 Scheduler.refresh 内部已自带锁与状态,
    # 不需要 Qt worker 的取消/进度特性 (那是 R2/R4 才做的事)
    def _do_refresh() -> None:
        import threading

        def _run() -> None:
            scheduler.refresh()

        threading.Thread(target=_run, name="silo-manual-refresh", daemon=True).start()

    window.refresh_requested.connect(_do_refresh)

    # 连接: 调度器刷新完成 -> 更新 UI
    # 关键 (修复 v1 头号崩溃): 用 MainWindow 暴露的线程安全 relay,
    # 调度器后台线程调用 ``refresh_callback`` 时会通过 Qt 信号自动 marshal
    # 到主线程, 不再跨线程操作 widget。
    scheduler.on_refreshed = window.refresh_callback

    # 连接: 待办操作 -> feedback (v3: 增加 copy / postpone 支持)
    def _handle_todo_action(todo_id: int, action: str) -> None:
        from silo.core.events import EventType, get_event_bus
        from silo.core.feedback import (
            record_todo_dismiss_by_id,
            record_todo_done_by_id,
        )

        if action == "done":
            record_todo_done_by_id(repo, todo_id)
        elif action == "dismiss":
            record_todo_dismiss_by_id(repo, todo_id)
        elif action == "copy":
            # v3: 复制标题到剪贴板
            todo = repo.get_todo(todo_id)
            if todo is not None:
                try:
                    from PySide6.QtGui import QGuiApplication

                    QGuiApplication.clipboard().setText(todo.title)
                except Exception:
                    log.debug("复制到剪贴板失败", exc_info=True)
        elif action.startswith("postpone:"):
            # v3: 推迟 N 小时, 通过 repo.update_todo_due 落库
            try:
                hours = int(action.split(":", 1)[1])
            except (ValueError, IndexError):
                hours = 1
            todo = repo.get_todo(todo_id)
            if todo is not None:
                import time as _time

                base = todo.due_at or _time.time()
                try:
                    repo.update_todo_due(todo_id, base + hours * 3600)
                except Exception:
                    log.debug("推迟待办失败", exc_info=True)
        elif action == "view":
            # R4 实现: 打开上下文查看器
            todo = repo.get_todo(todo_id)
            if todo is not None:
                try:
                    from silo.ui.dialogs.context_viewer import ContextViewerDialog

                    dlg = ContextViewerDialog(
                        todo=todo,
                        data_sources=components["data_sources"],
                        parent=window,
                    )
                    dlg.exec()
                except Exception:
                    log.exception("打开上下文查看器失败")
            else:
                log.warning("查看原文: todo #%d 不存在", todo_id)
        get_event_bus().publish(EventType.TODOS_UPDATED, todo_id=todo_id, action=action)

    window.todo_action.connect(_handle_todo_action)

    def _handle_file_action(file_id: int, action: str) -> None:
        from silo.core.models import FileStatus

        status = {
            "handled": FileStatus.HANDLED,
            "dismissed": FileStatus.DISMISSED,
        }.get(action)
        if status is None:
            log.warning("未知文件操作: file=%s action=%s", file_id, action)
            return
        try:
            repo.set_file_status(file_id, status)
        except Exception:
            log.exception("更新文件状态失败: file=%s action=%s", file_id, action)

    window.file_action.connect(_handle_file_action)

    # 启动调度器
    scheduler.start(run_immediately=True)

    from silo.core.models import TodoStatus

    # 注册单实例 IPC 服务端 (修复 v1: serve() 从未被调用导致 cmd_refresh 永远失败)
    try:
        from silo.platform.single_instance import SingleInstance

        si = SingleInstance(port=components["settings"].single_instance_port)
        if si.acquire():

            def _ipc_refresh() -> RefreshResult:
                return scheduler.refresh()

            def _ipc_status() -> dict[str, object]:
                return {
                    "todos_open": repo.count_todos(status=TodoStatus.OPEN),
                    "running": scheduler.is_running(),
                }

            def _ipc_show() -> None:
                window.show()
                window.raise_()
                window.activateWindow()

            si.serve(
                commands={
                    "REFRESH": _ipc_refresh,
                    "STATUS": _ipc_status,
                    "QUIT": app.quit,
                    "SHOW": _ipc_show,
                }
            )
            # 把 si 挂在 app 上, 避免 GC
            app.setProperty("_single_instance", si)
        # 如果 acquire 失败: 理论上不该发生 (cmd_run 入口已检查),
        # 这里只记日志, 不阻塞启动
    except Exception:
        log.exception("单实例 IPC 启动失败, 跳过 (不影响主功能)")

    # ---- R4: 系统托盘 + 原生通知 + 提醒服务 ----
    try:
        from silo.platform.notifications import get_notifier, notify
        from silo.platform.tray import TrayController

        tray = TrayController(app=app, palette=window.palette)
        if tray.start():
            # 托盘信号 -> 主窗口动作
            tray.show_window_requested.connect(window.show)
            tray.refresh_requested.connect(window.refresh_requested.emit)
            tray.quit_requested.connect(app.quit)
            # 初始 badge
            open_count = repo.count_todos(status=TodoStatus.OPEN)
            tray.update_badge(open_count)
            app.setProperty("_tray", tray)
            get_notifier(tray=tray.tray_icon)

            # 调度器刷新完成时更新 badge + 新待办通知
            def _update_tray_and_notify(result: RefreshResult) -> None:
                open_count = repo.count_todos(status=TodoStatus.OPEN)  # G8: 不再截断到 999
                tray.update_badge(open_count)
                if result.todos_added > 0:
                    notify(
                        f"✨ 新增 {result.todos_added} 个待办",
                        "点击查看",
                        level="info",
                    )

            def _refresh_badge_only(**_kwargs: object) -> None:
                """G2: todo 状态变更时即时刷新 badge (不等 60min 调度 tick)。"""
                try:
                    tray.update_badge(repo.count_todos(status=TodoStatus.OPEN))
                except Exception:
                    log.debug("badge 即时刷新失败", exc_info=True)

            # G2: 订阅 TODOS_UPDATED (用户标记 DONE/DISMISSED 后 badge 立即变)
            try:
                from silo.core.events import EventType, get_event_bus

                get_event_bus().subscribe(EventType.TODOS_UPDATED, _refresh_badge_only)
            except Exception:
                log.debug("TODOS_UPDATED 订阅失败", exc_info=True)

            # 注意: window.refresh_callback 已经 marshal 到主线程,
            # 这里通过包装再叠一层 badge 更新 (仍在主线程)
            original_callback = window.refresh_callback

            def _combined_callback(result: RefreshResult) -> None:
                original_callback(result)
                _update_tray_and_notify(result)

            scheduler.on_refreshed = _combined_callback

            # 关闭窗口默认最小化到托盘 (而非退出)
            window._minimize_to_tray_on_close = True  # type: ignore[attr-defined]  # noqa: SLF001
    except Exception:
        log.exception("托盘/通知启动失败 (不影响主功能)")

    # ---- R4: 提醒服务 (定时扫描 due_at, 发通知) ----
    try:
        from PySide6.QtCore import QTimer

        from silo.core.reminder import ReminderConfig, ReminderService
        from silo.platform.notifications import notify as _notify_fn

        # F6: 从 UIConfig 读免打扰时段
        ui_cfg = components["settings"].ui
        reminder_cfg = ReminderConfig(
            quiet_hours=ui_cfg.quiet_hours,
            quiet_hours_allow_urgent=ui_cfg.quiet_hours_allow_urgent,
        )

        def _notify_reminder(title: str, body: str) -> None:
            _notify_fn(title, body, level="warning")

        reminder_svc = ReminderService(repo=repo, notify_fn=_notify_reminder, config=reminder_cfg)
        reminder_timer = QTimer()
        reminder_timer.timeout.connect(reminder_svc.scan_once)
        reminder_timer.start(reminder_svc._config.scan_interval_seconds * 1000)  # noqa: SLF001
        app.setProperty("_reminder_timer", reminder_timer)
        # 启动后 5 秒先扫一次
        QTimer.singleShot(5000, reminder_svc.scan_once)
    except Exception:
        log.exception("提醒服务启动失败 (不影响主功能)")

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

    # 退出时可选关闭微信。默认不关闭, 避免误关用户正在使用的微信。
    def _on_quit_close_wechat() -> None:
        if not components["settings"].wechat_companion.close_wechat_with_silo:
            return
        try:
            from silo.platform.companion import close_wechat

            close_wechat()
        except Exception:
            log.debug("退出时关闭微信失败", exc_info=True)

    app.aboutToQuit.connect(_on_quit_close_wechat)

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
