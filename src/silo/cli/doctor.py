"""``silo doctor`` — 环境诊断。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner
from silo.ui.i18n import tr


def cmd_doctor(args: argparse.Namespace) -> int:
    """``silo doctor`` — 环境诊断 (v2 深化: DB 完整性 / Ollama 连通 / 端口 / 磁盘空间)。"""
    _print_banner()
    print(tr("\n🔍 环境诊断\n"))

    issues: list[str] = []
    print(f"Python:      {sys.version.split()[0]}")
    print(tr("平台:        {platform}").format(platform=sys.platform))

    from silo.core.config import load_settings

    try:
        settings = load_settings()
        print(tr("配置文件:    已加载"))
        print(tr("LLM:         {provider}").format(provider=settings.llm.provider.value))
        print(tr("数据源:      {count} 个").format(count=len(settings.datasources)))
        warns = settings.validate_runtime()
        issues.extend(warns)
    except Exception as e:
        issues.append(tr("配置加载失败: {error}").format(error=e))

    # ---- DB 完整性 ----
    try:
        from silo.platform.paths import db_path

        db = db_path()
        if db.exists():
            import sqlite3
            from contextlib import closing

            # sqlite3.Connection.__exit__ 只结束事务不关闭连接, 用 closing 确保 close。
            with closing(sqlite3.connect(str(db))) as conn:
                cur = conn.execute("PRAGMA integrity_check;")
                row = cur.fetchone()
                if row and row[0] != "ok":
                    issues.append(tr("数据库完整性检查失败: {error}").format(error=row[0]))
                else:
                    print(tr("数据库:      ✓ 完整 ({db})").format(db=db))
        else:
            print(tr("数据库:      (尚未创建, 首次运行后生成)"))
    except Exception as e:
        issues.append(tr("数据库检查失败: {error}").format(error=e))

    # ---- 数据源 ----
    try:
        from silo.datasources.registry import load_builtin_backends, registry

        load_builtin_backends()
        backends = ", ".join(registry.all().keys()) or tr("(无)")
        print(tr("已注册后端:  {backends}").format(backends=backends))
    except Exception as e:
        issues.append(tr("后端注册失败: {error}").format(error=e))

    # ---- 密钥提取后端 (wx_key.dll 是主方案) ----
    try:
        from silo.datasources.wechat.wxkey_backend import find_wxkey, is_wxkey_available

        wxkey_ok = is_wxkey_available()
        wxkey_p = find_wxkey()
        status = tr("✓ 已安装") if wxkey_ok else tr("✗ 未安装")
        print(tr("wx_key.dll:  {status} {path}").format(status=status, path=wxkey_p or ""))
        if not wxkey_ok:
            print(tr("             (推荐: 运行 silo setup 自动下载, 或从"))
            print(tr("              https://github.com/ycccccccy/wx_key/releases 手动下载)"))
    except Exception as e:
        issues.append(tr("wx_key.dll 检查失败: {error}").format(error=e))

    # ---- 解密后端 (纯 Python 已内置, 外部工具可选) ----
    try:
        from silo.datasources.wechat.rust_bridge import backend_health

        health = backend_health()
        # 纯 Python 解密器始终可用 (db_decryptor.py, v3.0.1 修复)
        print(tr("解密后端:    ✓ 纯 Python (内置, v3.0.1 算法)"))
        # wechat-dump-rs (可选加速)
        wdr = health.get("wdr_available")
        if wdr:
            print(tr("             + wechat-dump-rs (可选加速): {path}").format(path=health.get("wdr_path")))
    except Exception as e:
        issues.append(tr("解密后端检查失败: {error}").format(error=e))

    # ---- IPC 端口 ----
    try:
        from silo.platform.paths import DEFAULT_SINGLE_INSTANCE_PORT
        from silo.platform.single_instance import is_running

        running = is_running(DEFAULT_SINGLE_INSTANCE_PORT)
        status = tr("是 (IPC 正常)") if running else tr("否")
        print(tr("运行实例:    {status}").format(status=status))
    except Exception as e:
        issues.append(tr("IPC 检查失败: {error}").format(error=e))

    # ---- Ollama 连通性 (本地 LLM 用户最常踩的坑) ----
    try:
        from silo.core.config import LLMProvider

        if settings.llm.provider == LLMProvider.OLLAMA:
            import urllib.request

            host = settings.llm.host.rstrip("/")
            try:
                with urllib.request.urlopen(f"{host}/api/tags", timeout=3) as resp:
                    if resp.status == 200:
                        import json

                        data = json.loads(resp.read().decode("utf-8"))
                        models = [m.get("name", "?") for m in data.get("models", [])]
                        print(tr("Ollama:      ✓ 可达 ({count} 个模型)").format(count=len(models)))
                        if settings.llm.model not in models:
                            issues.append(
                                tr("配置的模型 '{model}' 未在 Ollama 中找到, 可用: {available}").format(
                                    model=settings.llm.model,
                                    available=", ".join(models[:5]) or tr("(无)"),
                                )
                            )
                    else:
                        issues.append(tr("Ollama 响应异常: HTTP {status}").format(status=resp.status))
            except Exception as e:
                issues.append(
                    tr("Ollama 不可达 ({host}): {error}。请确认 Ollama 已安装并运行 (https://ollama.com)").format(
                        host=host, error=e
                    )
                )
    except Exception as e:
        issues.append(tr("Ollama 检查异常: {error}").format(error=e))

    # ---- 磁盘空间 ----
    try:
        import shutil as _shutil

        from silo.platform.paths import app_data_dir

        usage = _shutil.disk_usage(str(app_data_dir()))
        free_gb = usage.free / (1024**3)
        print(tr("磁盘可用:    {gb:.1f} GB").format(gb=free_gb))
        if free_gb < 1.0:
            issues.append(tr("磁盘可用空间不足 ({gb:.1f} GB < 1 GB)").format(gb=free_gb))
    except Exception as e:
        issues.append(tr("磁盘检查失败: {error}").format(error=e))

    # ---- F7: 微信联动状态 ----
    try:
        from silo.platform.companion import companion_status

        st = companion_status()
        wechat_status = tr("是") if st["wechat_running"] else tr("否")
        wechat_exe = st["wechat_exe"] or tr("未发现")
        print(tr("微信运行:    {status} ({exe})").format(status=wechat_status, exe=wechat_exe))
        autostart = tr("已安装") if st["silo_autostart_installed"] else tr("未安装")
        print(tr("联动自启:    {status}").format(status=autostart))
    except Exception as e:
        issues.append(tr("微信联动检查失败: {error}").format(error=e))

    # ---- 依赖 ----
    try:
        import litellm  # noqa: F401

        print(tr("LiteLLM:     已安装"))
    except ImportError:
        issues.append(tr("litellm 未安装"))

    try:
        import PySide6

        print(tr("PySide6:     已安装 ({version})").format(version=PySide6.__version__))
    except ImportError:
        issues.append(tr("PySide6 未安装"))

    if issues:
        print(tr("\n⚠️ 发现问题:"))
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        print(tr("\n建议:"))
        print(tr("  - 先用 `silo add 明天10点交报告` 验证本地待办链路"))
        print(tr("  - 用 `silo setup` 自动配置微信数据源"))
        print(tr("  - 用 `silo eval --fail-under 0.95` 回归待办提取准确性"))
        return 1
    print(tr("\n✓ 一切就绪"))
    print(tr("提示: `silo add 明天10点交报告` 可在无微信/无模型时直接记录待办。"))
    return 0
