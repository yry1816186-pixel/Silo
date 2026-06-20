"""``silo doctor`` — 环境诊断。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner


def cmd_doctor(args: argparse.Namespace) -> int:
    """``silo doctor`` — 环境诊断 (v2 深化: DB 完整性 / Ollama 连通 / 端口 / 磁盘空间)。"""
    _print_banner()
    print("\n🔍 环境诊断\n")

    issues: list[str] = []
    print(f"Python:      {sys.version.split()[0]}")
    print(f"平台:        {sys.platform}")

    from silo.core.config import load_settings

    try:
        settings = load_settings()
        print("配置文件:    已加载")
        print(f"LLM:         {settings.llm.provider.value}")
        print(f"数据源:      {len(settings.datasources)} 个")
        warns = settings.validate_runtime()
        issues.extend(warns)
    except Exception as e:
        issues.append(f"配置加载失败: {e}")

    # ---- DB 完整性 ----
    try:
        from silo.platform.paths import db_path

        db = db_path()
        if db.exists():
            import sqlite3

            with sqlite3.connect(str(db)) as conn:
                cur = conn.execute("PRAGMA integrity_check;")
                row = cur.fetchone()
                if row and row[0] != "ok":
                    issues.append(f"数据库完整性检查失败: {row[0]}")
                else:
                    print(f"数据库:      ✓ 完整 ({db})")
        else:
            print("数据库:      (尚未创建, 首次运行后生成)")
    except Exception as e:
        issues.append(f"数据库检查失败: {e}")

    # ---- 数据源 ----
    try:
        from silo.datasources.registry import load_builtin_backends, registry

        load_builtin_backends()
        print(f"已注册后端:  {', '.join(registry.all().keys()) or '(无)'}")
    except Exception as e:
        issues.append(f"后端注册失败: {e}")

    # ---- 密钥提取后端 (wx_key.dll 是主方案) ----
    try:
        from silo.datasources.wechat.wxkey_backend import find_wxkey, is_wxkey_available

        wxkey_ok = is_wxkey_available()
        wxkey_p = find_wxkey()
        print(f"wx_key.dll:  {'✓ 已安装' if wxkey_ok else '✗ 未安装'} {wxkey_p or ''}")
        if not wxkey_ok:
            print("             (推荐: 运行 silo setup 自动下载, 或从")
            print("              https://github.com/ycccccccy/wx_key/releases 手动下载)")
    except Exception as e:
        issues.append(f"wx_key.dll 检查失败: {e}")

    # ---- 解密后端 (纯 Python 已内置, 外部工具可选) ----
    try:
        from silo.datasources.wechat.rust_bridge import backend_health

        health = backend_health()
        # 纯 Python 解密器始终可用 (db_decryptor.py, v3.0.1 修复)
        print("解密后端:    ✓ 纯 Python (内置, v3.0.1 算法)")
        # wechat-dump-rs (可选加速)
        wdr = health.get("wdr_available")
        if wdr:
            print(f"             + wechat-dump-rs (可选加速): {health.get('wdr_path')}")
    except Exception as e:
        issues.append(f"解密后端检查失败: {e}")

    # ---- IPC 端口 ----
    try:
        from silo.platform.paths import DEFAULT_SINGLE_INSTANCE_PORT
        from silo.platform.single_instance import is_running

        running = is_running(DEFAULT_SINGLE_INSTANCE_PORT)
        print(f"运行实例:    {'是 (IPC 正常)' if running else '否'}")
    except Exception as e:
        issues.append(f"IPC 检查失败: {e}")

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
                        print(f"Ollama:      ✓ 可达 ({len(models)} 个模型)")
                        if settings.llm.model not in models:
                            issues.append(
                                f"配置的模型 '{settings.llm.model}' 未在 Ollama 中找到, "
                                f"可用: {', '.join(models[:5]) or '(无)'}"
                            )
                    else:
                        issues.append(f"Ollama 响应异常: HTTP {resp.status}")
            except Exception as e:
                issues.append(
                    f"Ollama 不可达 ({host}): {e}。请确认 Ollama 已安装并运行 (https://ollama.com)"
                )
    except Exception as e:
        issues.append(f"Ollama 检查异常: {e}")

    # ---- 磁盘空间 ----
    try:
        import shutil as _shutil

        from silo.platform.paths import app_data_dir

        usage = _shutil.disk_usage(str(app_data_dir()))
        free_gb = usage.free / (1024**3)
        print(f"磁盘可用:    {free_gb:.1f} GB")
        if free_gb < 1.0:
            issues.append(f"磁盘可用空间不足 ({free_gb:.1f} GB < 1 GB)")
    except Exception as e:
        issues.append(f"磁盘检查失败: {e}")

    # ---- F7: 微信联动状态 ----
    try:
        from silo.platform.companion import companion_status

        st = companion_status()
        print(
            f"微信运行:    {'是' if st['wechat_running'] else '否'} "
            f"({st['wechat_exe'] or '未发现'})"
        )
        print(f"联动自启:    {'已安装' if st['silo_autostart_installed'] else '未安装'}")
    except Exception as e:
        issues.append(f"微信联动检查失败: {e}")

    # ---- 依赖 ----
    try:
        import litellm  # noqa: F401

        print("LiteLLM:     已安装")
    except ImportError:
        issues.append("litellm 未安装")

    try:
        import PySide6

        print(f"PySide6:     已安装 ({PySide6.__version__})")
    except ImportError:
        issues.append("PySide6 未安装")

    if issues:
        print("\n⚠️ 发现问题:")
        for i, issue in enumerate(issues, 1):
            print(f"  {i}. {issue}")
        print("\n建议:")
        print("  - 先用 `silo add 明天10点交报告` 验证本地待办链路")
        print("  - 用 `silo setup` 自动配置微信数据源")
        print("  - 用 `silo eval --fail-under 0.95` 回归待办提取准确性")
        return 1
    print("\n✓ 一切就绪")
    print("提示: `silo add 明天10点交报告` 可在无微信/无模型时直接记录待办。")
    return 0
