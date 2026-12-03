"""``silo setup`` — 一键自动配置微信数据源。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner
from silo.ui.i18n import tr


def cmd_setup(args: argparse.Namespace) -> int:
    """``silo setup`` — 一键自动配置微信数据源。

    修复 v2 关键缺陷: CLI 注册了 ``setup`` 子命令但 ``dispatch`` 无对应分支,
    导致 argparse 落到默认 ``cmd_run`` → 启动完整 GUI → 挂死。
    """
    _print_banner()
    print(tr("\n🔧 微信数据源自动配置\n"))

    from silo.datasources.wechat.auto_setup import auto_setup_wechat

    # 进度回调 (CLI 实时输出)
    def _progress(msg: str) -> None:
        print(tr("  {msg}").format(msg=msg))

    db_dir_arg = getattr(args, "db_dir", None)
    wxid_arg = getattr(args, "wxid", None)
    result = auto_setup_wechat(db_dir=db_dir_arg, wxid=wxid_arg, progress=_progress)

    print()
    if not result.ok:
        print(tr("✗ 配置失败: {error}").format(error=result.error), file=sys.stderr)
        print(tr("\n💡 故障排查:"), file=sys.stderr)
        print(tr("  1. 确认微信已安装并至少登录过一次"), file=sys.stderr)
        print(tr("  2. 以管理员身份运行本命令 (DLL 注入需要 PROCESS_ALL_ACCESS)"), file=sys.stderr)
        print(tr("  3. 微信需在前台运行 (确保触发 db 读取)"), file=sys.stderr)
        print(tr("  4. 在微信里点开任意聊天 (触发 setCipherKey, Hook 才能捕获 key)"), file=sys.stderr)
        print(tr("  5. 若 wx_key.dll 自动下载失败, 手动下载:"), file=sys.stderr)
        print("     https://github.com/ycccccccy/wx_key/releases", file=sys.stderr)
        print("     解压后把 wx_key.dll 放到 %APPDATA%/silo/backends/", file=sys.stderr)
        return 1

    # 把配置写入 config.toml
    print(tr("\n✅ 微信配置成功 (耗时 {seconds}s)").format(seconds=f"{result.elapsed_seconds:.1f}"))
    print(tr("   账号目录: {dir}").format(dir=result.db_dir))
    print(tr("   密钥: {key}... (已存 OS 密钥链)").format(key=result.key_hex[:16]))
    try:
        from silo.core.config import DataSourceEntry, load_settings, save_settings

        settings = load_settings()
        # 去掉已存在的 wechat 源, 避免重复
        settings.datasources = [e for e in settings.datasources if e.backend != "wechat"]
        settings.datasources.append(
            DataSourceEntry(
                backend="wechat",
                enabled=True,
                display_name="微信 (自动配置)",
                db_dir=result.db_dir,
                wxid=result.wxid,
                passphrase_hex=result.key_hex,  # 修复: 之前漏写导致数据源无法解密
            )
        )
        if settings.first_run:
            settings.first_run = False
        save_settings(settings)
        print(tr("   ✓ 已写入 config.toml"))
    except Exception as e:
        print(tr("   ⚠ 写入配置文件失败 ({error}), 密钥已在密钥链中").format(error=e), file=sys.stderr)
        print(tr('     手动配置: silo config set datasources.0.backend "wechat"'), file=sys.stderr)

    print(tr("\n现在运行 `silo` 即可启动。"))

    # Step 6 (新): 自动检测本地 Ollama, 若可用则配置为 LLM provider
    _maybe_auto_configure_ollama()

    # Step 7 (新): 触发首次解密, 避免用户启动后看到空界面
    print(tr("\n🔐 正在首次解密微信数据库 (首次约 10-60 秒)..."))
    try:
        from silo.datasources.wechat.db_decryptor import decrypt_db_dir
        from silo.platform.paths import cache_dir

        out_dir = cache_dir() / "wechat_decrypted"
        out_dir.mkdir(parents=True, exist_ok=True)
        stats = decrypt_db_dir(result.db_dir, out_dir, result.key_hex, incremental=True)
        failed_str = tr(" ({n} 失败)").format(n=stats.failed) if stats.failed else ""
        print(tr("   ✓ 解密完成: {decrypted}/{total} 个 db 成功{failed}").format(decrypted=stats.decrypted, total=stats.total, failed=failed_str))
        if stats.decrypted > 0:
            print(tr("   ✓ 现在运行 `silo` 即可看到你的聊天数据"))
    except Exception as e:
        print(tr("   ⚠ 首次解密失败 ({error}), silo 启动时会自动重试").format(error=e), file=sys.stderr)
    return 0


def _maybe_auto_configure_ollama() -> None:
    """检测本地 Ollama 是否在运行, 若是且 LLM 未配置则自动设为 provider。

    隐私优先: 只在用户当前 provider=none 时介入 (不覆盖用户已有的云端配置)。
    """
    from silo.core.config import LLMProvider, load_settings, save_settings

    settings = load_settings()
    if settings.llm.provider != LLMProvider.NONE:
        return  # 用户已配置, 不覆盖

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
        # Ollama 不可达, 不阻断 setup
        print(tr("\n💡 未检测到 LLM。推荐安装 Ollama 实现本地智能分析:"))
        print("   https://ollama.com/download")
        print("   ollama pull qwen2.5:7b-instruct-q4_K_M")
        return

    # Ollama 可达, 自动配置
    settings.llm.provider = LLMProvider.OLLAMA
    if models:
        qwen = [m for m in models if "qwen" in m.lower()]
        settings.llm.model = qwen[0] if qwen else models[0]
    save_settings(settings)
    print(tr("\n🧠 检测到本地 Ollama, 已自动配置为 LLM:"))
    print("   provider: ollama")
    print(tr("   model: {model}").format(model=settings.llm.model))
    print(tr("   (数据全程本地, 绝不出本机)"))
