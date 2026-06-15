"""CLI 子命令 handler。"""

from __future__ import annotations

import argparse
import sys
from typing import TextIO

from silo import IS_PRERELEASE, __version__


def _print_banner(out: TextIO = sys.stdout) -> None:
    """打印应用横幅。"""
    pre = " (预发布)" if IS_PRERELEASE else ""
    print("=" * 56, file=out)
    print(f"  思路 Silo v{__version__}{pre}", file=out)
    print("  本地优先的智能事务助手", file=out)
    print("=" * 56, file=out)


def cmd_run(args: argparse.Namespace) -> int:
    """默认: 正常启动应用 (UI + 调度器)。"""
    _print_banner()
    if args.headless:
        from silo.app import run_headless

        return run_headless()

    # 单实例检查: 已有实例在跑 → 发 SHOW 让它的窗口显示, 本进程退出
    # (修复"双击启动看不到窗口": 第二个实例不再静默启动第二个隐藏窗口)
    try:
        from silo.core.config import load_settings
        from silo.platform.single_instance import is_running, send_command

        port = load_settings().single_instance_port
        if is_running(port):
            print("✓ 检测到已有实例运行, 激活其窗口...")
            try:
                send_command("SHOW", port=port)
                print("✓ 已激活现有窗口")
            except Exception:
                # SHOW 可能不在白名单/旧版本不支持, 不阻断
                pass
            return 0
    except Exception:
        pass  # 单实例检测失败不阻断启动

    from silo.app import run_app

    return run_app()


def cmd_setup(args: argparse.Namespace) -> int:
    """``silo setup`` — 一键自动配置微信数据源。

    修复 v2 关键缺陷: CLI 注册了 ``setup`` 子命令但 ``dispatch`` 无对应分支,
    导致 argparse 落到默认 ``cmd_run`` → 启动完整 GUI → 挂死。
    """
    _print_banner()
    print("\n🔧 微信数据源自动配置\n")

    from silo.datasources.wechat.auto_setup import auto_setup_wechat

    # 进度回调 (CLI 实时输出)
    def _progress(msg: str) -> None:
        print(f"  {msg}")

    db_dir_arg = getattr(args, "db_dir", None)
    wxid_arg = getattr(args, "wxid", None)
    result = auto_setup_wechat(db_dir=db_dir_arg, wxid=wxid_arg, progress=_progress)

    print()
    if not result.ok:
        print(f"✗ 配置失败: {result.error}", file=sys.stderr)
        print("\n💡 故障排查:", file=sys.stderr)
        print("  1. 确认微信已安装并至少登录过一次", file=sys.stderr)
        print("  2. 以管理员身份运行本命令 (内存提取需要)", file=sys.stderr)
        print("  3. 微信需在前台运行 (确保 key 加载到内存)", file=sys.stderr)
        print("  4. 或手动提取 key: python -m silo.datasources.wechat.key_extractor <db>",
              file=sys.stderr)
        return 1

    # 把配置写入 config.toml
    print(f"\n✅ 微信配置成功 (耗时 {result.elapsed_seconds:.1f}s)")
    print(f"   账号目录: {result.db_dir}")
    print(f"   密钥: {result.key_hex[:16]}... (已存 OS 密钥链)")
    try:
        from silo.core.config import DataSourceEntry, load_settings, save_settings

        settings = load_settings()
        # 去掉已存在的 wechat 源, 避免重复
        settings.datasources = [
            e for e in settings.datasources if e.backend != "wechat"
        ]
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
        print("   ✓ 已写入 config.toml")
    except Exception as e:
        print(f"   ⚠ 写入配置文件失败 ({e}), 密钥已在密钥链中", file=sys.stderr)
        print(f'     手动配置: silo config set datasources.0.backend "wechat"', file=sys.stderr)

    print("\n现在运行 `silo` 即可启动。")
    return 0


def cmd_companion(args: argparse.Namespace) -> int:
    """``silo companion <status|install|uninstall|on|off>`` — 微信↔Silo 联动管理。"""
    from silo.platform import companion

    sub = getattr(args, "companion_cmd", None)
    if sub is None:
        print("用法: silo companion {status|install|uninstall|on|off}", file=sys.stderr)
        return 1

    if sub == "status":
        st = companion.companion_status()
        print("=" * 44)
        print(" 微信 ↔ Silo 联动状态")
        print("=" * 44)
        print(f"微信运行中:    {'是' if st['wechat_running'] else '否'}")
        print(f"微信路径:      {st['wechat_exe'] or '(未发现)'}")
        print(f"Silo 自启已装: {'是' if st['silo_autostart_installed'] else '否'}")
        print(f"退出监控运行:  {'是' if st['exit_monitor_running'] else '否'}")
        from silo.core.config import load_settings

        cfg = load_settings().wechat_companion
        print()
        print(f"Silo 启动带起微信:     {'开' if cfg.launch_wechat_with_silo else '关'}")
        print(f"微信启动带起 Silo:     {'开' if cfg.launch_silo_with_wechat else '关'}")
        print(f"微信退出同步退出 Silo: {'开' if cfg.quit_silo_when_wechat_exits else '关'}")
        return 0

    if sub in {"on", "off"}:
        from silo.core.config import load_settings, save_settings

        settings = load_settings()
        settings.wechat_companion.launch_wechat_with_silo = sub == "on"
        save_settings(settings)
        verb = "开启" if sub == "on" else "关闭"
        print(f"✓ 已{verb} '启动 Silo 时带起微信'")
        return 0

    if sub == "install":
        ok = companion.install_silo_follows_wechat()
        print("✓ 已安装联动" if ok else "✗ 安装失败 (仅 Windows 支持)", file=sys.stderr if not ok else sys.stdout)
        return 0 if ok else 1

    if sub == "uninstall":
        ok = companion.uninstall_silo_follows_wechat()
        print("✓ 已卸载联动" if ok else "✗ 卸载失败")
        return 0 if ok else 1

    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1


def cmd_init(args: argparse.Namespace) -> int:
    """``silo init`` — 首次运行初始化向导 (R4 实现)。

    有 GUI 环境启动 QWizard 向导; headless/无显示环境退回到交互式文本提示。
    """
    _print_banner()

    # 尝试启动 GUI 向导
    try:
        from PySide6.QtWidgets import QApplication

        QApplication.instance() or QApplication(sys.argv)
        from silo.core.config import load_settings
        from silo.ui.dialogs.wizard import OnboardingWizard

        base = load_settings()
        wizard = OnboardingWizard()
        if wizard.exec() == 1:  # QWizard.DialogCode.Accepted
            from silo.core.config import save_settings

            new_settings = wizard.build_settings(base)
            save_settings(new_settings)
            print("✓ 配置已保存, 即将启动 Silo...")
            return 0
        print("已取消初始化")
        return 1
    except Exception as e:
        # 无 GUI 环境: 文本兜底
        print(f"\n(GUI 向导不可用: {e})", file=sys.stderr)
        print("请在桌面环境运行 `silo` 启动向导, 或手动编辑配置:", file=sys.stderr)
        from silo.platform.paths import config_path

        print(f"  {config_path()}", file=sys.stderr)
        print("\n最小配置示例:", file=sys.stderr)
        print(
            "  [llm]\n"
            '  provider = "ollama"\n'
            '  model = "qwen2.5:7b-instruct-q4_K_M"\n'
            '  host = "http://localhost:11434"\n'
            "\n"
            "  [[datasources]]\n"
            '  backend = "wechat"\n'
            "  enabled = true",
            file=sys.stderr,
        )
        return 0


def cmd_status(args: argparse.Namespace) -> int:
    """``silo status`` — 查看 Silo 当前状态。"""
    from silo.platform.paths import app_data_dir, db_path

    print("=" * 40)
    print(" 思路 Silo 状态")
    print("=" * 40)
    print(f"版本:        {__version__}")
    print(f"数据目录:    {app_data_dir()}")
    print(f"数据库:      {db_path()}")

    try:
        from silo.core.repository import Repository

        repo = Repository(db_path())
        refresh_count = repo.get_state("refresh_count", 0)
        last_success = repo.get_state("last_success_ts", 0)
        last_error = repo.get_state("last_error", "")
        from silo.core.models import TodoStatus

        todos = repo.list_todos(status=(TodoStatus.OPEN,))
        files = repo.list_pending_files()
        repo.close()

        from datetime import datetime

        last_str = (
            datetime.fromtimestamp(last_success).strftime("%Y-%m-%d %H:%M:%S")
            if last_success
            else "(从未)"
        )
        print(f"刷新次数:    {refresh_count}")
        print(f"上次成功:    {last_str}")
        print(f"待办:        {len(todos)} open")
        print(f"待处理文件:  {len(files)}")
        if last_error:
            print(f"上次错误:    {last_error[:80]}")
    except Exception:
        print("(数据库未初始化)")
    return 0


def cmd_refresh(args: argparse.Namespace) -> int:
    """``silo refresh`` — 触发运行中实例刷新。"""
    from silo.platform.single_instance import send_command

    try:
        send_command("REFRESH")
    except Exception as e:
        print(f"✗ 无法触发刷新: {e}", file=sys.stderr)
        return 1
    print("✓ 已发送刷新指令到运行中的实例")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    """``silo stop`` — 让运行中的实例优雅退出。"""
    from silo.platform.single_instance import send_command

    try:
        send_command("QUIT")
    except Exception as e:
        print(f"✗ 无法停止: {e}", file=sys.stderr)
        return 1
    print("✓ 已发送退出指令")
    return 0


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

    # ---- Rust 后端 ----
    try:
        from silo.datasources.wechat.rust_bridge import backend_health

        health = backend_health()
        status_str = "已安装" if health.get("installed") else "未安装"
        ver = health.get("version") or ""
        print(f"Rust 后端:   {status_str} ({health.get('platform')}) {ver}")
        # wechat-dump-rs (推荐的解密后端)
        wdr = health.get("wdr_available")
        wdr_p = health.get("wdr_path") or ""
        print(f"wechat-dump-rs: {'✓ 已安装' if wdr else '✗ 未安装'} {wdr_p}")
        if not wdr:
            print("             (解密微信消息需要此工具, 请下载 wechat-dump-rs.exe)")
            print("             放到 %APPDATA%/silo/backends/ 或 Downloads/ 目录")
        if not health.get("installed") and not wdr:
            print("             (无任何解密后端, 微信消息无法解密)")
    except Exception as e:
        issues.append(f"Rust 后端检查失败: {e}")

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
        return 1
    print("\n✓ 一切就绪")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    """``silo test`` — 运行测试套件 (开发用)。"""
    import subprocess

    cmd_list = [sys.executable, "-m", "pytest"]
    if getattr(args, "quick", False):
        cmd_list.extend(["-m", "not slow"])
    if not getattr(args, "llm", False):
        cmd_list.extend(["-m", "not llm"])
    print(f"运行: {' '.join(cmd_list)}")
    return subprocess.call(cmd_list)


def cmd_data(args: argparse.Namespace) -> int:
    """``silo data <subcommand>`` — 数据管理。

    修复 v1: ``reset`` 无确认无备份 (一键清空全部待办/反馈/权重, 不可逆);
    v2 默认要求交互确认 + 自动备份。
    """
    sub = getattr(args, "data_cmd", None)
    if sub is None:
        print("用法: silo data {clear-cache|export|import|reset}", file=sys.stderr)
        return 1

    from silo.platform.paths import cache_dir, db_path

    if sub == "clear-cache":
        import shutil

        cache = cache_dir()
        if cache.exists():
            try:
                shutil.rmtree(cache)
                cache.mkdir()
                print(f"✓ 已清除缓存: {cache}")
            except OSError as e:
                print(f"✗ 清除缓存失败 (可能有进程占用): {e}", file=sys.stderr)
                return 1
        return 0

    if sub == "export":
        return _data_export(db_path())

    if sub == "import":
        return _data_import(getattr(args, "file", None))

    if sub == "reset":
        return _data_reset(
            db_path(),
            yes=getattr(args, "yes", False),
            no_backup=getattr(args, "no_backup", False),
        )

    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1


def _data_export(db) -> int:
    """导出为 JSON (脱敏: 不含 passphrase, 联系人字段保留以供恢复)。"""
    import json
    from datetime import datetime
    from pathlib import Path

    db = Path(db)
    if not db.exists():
        print(f"✗ 数据库不存在: {db}", file=sys.stderr)
        return 1
    from silo.core.repository import Repository

    repo = Repository(db)
    try:
        from silo.core.models import TodoStatus

        data = {
            "exported_at": datetime.now().isoformat(),
            "silo_version": __version__,
            "todos": [t.model_dump(mode="json") for t in repo.list_todos(status=None, limit=10000)],
            "open_todos": [
                t.model_dump(mode="json")
                for t in repo.list_todos(status=(TodoStatus.OPEN,), limit=10000)
            ],
            "pending_files": [
                f.model_dump(mode="json") for f in repo.list_pending_files(limit=10000)
            ],
            "sessions": [s.model_dump(mode="json") for s in repo.sessions_since(0)],
            "chat_weights": {
                k: v.model_dump(mode="json") for k, v in repo.get_all_chat_weights().items()
            },
            "feedback_rules": [r.model_dump(mode="json") for r in repo.get_feedback_rules()],
            "state": {
                "refresh_count": repo.get_state("refresh_count", 0),
                "last_success_ts": repo.get_state("last_success_ts", 0),
            },
        }
    finally:
        repo.close()

    out = db.parent / f"silo-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"✓ 已导出到: {out} ({len(data['todos'])} 待办, {len(data['pending_files'])} 文件)")
    return 0


def _data_import(path_str) -> int:
    """从 JSON 导入 (合并模式: 不删现有, 按 fingerprint 去重)。"""
    import json
    from pathlib import Path

    if not path_str:
        print("✗ 缺少导入文件路径", file=sys.stderr)
        return 1
    p = Path(path_str)
    if not p.exists():
        print(f"✗ 文件不存在: {p}", file=sys.stderr)
        return 1
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        print(f"✗ JSON 解析失败: {e}", file=sys.stderr)
        return 1

    from silo.core.repository import Repository
    from silo.platform.paths import db_path

    repo = Repository(db_path())
    added_todos = added_files = 0
    try:
        for t in data.get("todos", []):
            ok = repo.add_todo(
                fingerprint=t["fingerprint"],
                title=t.get("title", ""),
                detail=t.get("detail", ""),
                source_chat=t.get("source_chat", ""),
                source_wxid=t.get("source_wxid", ""),
                source_sender=t.get("source_sender", ""),
                source_msg_ts=t.get("source_msg_ts", 0),
                priority=t.get("priority", 3),
                due_hint=t.get("due_hint", ""),
            )
            added_todos += int(ok)
        for f in data.get("pending_files", []):
            ok = repo.add_pending_file(
                fingerprint=f["fingerprint"],
                file_name=f.get("file_name", ""),
                file_size=f.get("file_size", 0),
                sender=f.get("sender", ""),
                source_chat=f.get("source_chat", ""),
                source_wxid=f.get("source_wxid", ""),
                source_msg_ts=f.get("source_msg_ts", 0),
            )
            added_files += int(ok)
    finally:
        repo.close()
    print(f"✓ 导入完成: +{added_todos} 待办, +{added_files} 文件 (重复已跳过)")
    return 0


def _data_reset(db, *, yes: bool, no_backup: bool) -> int:
    """重置数据库: 默认要求交互确认 + 自动备份。"""
    import shutil
    from datetime import datetime
    from pathlib import Path

    db = Path(db)
    if not db.exists():
        print(f"✓ 数据库不存在, 无需重置: {db}")
        return 0

    # 交互式确认 (除非 --yes)
    if not yes:
        print("=" * 60, file=sys.stderr)
        print("⚠️  警告: 即将删除所有数据!", file=sys.stderr)
        print(f"   数据库: {db}", file=sys.stderr)
        print("   包含: 全部待办 / 反馈学习 / 会话权重 / 文件提醒", file=sys.stderr)
        print("=" * 60, file=sys.stderr)
        try:
            ans = input("输入 'DELETE' 确认彻底删除: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n已取消", file=sys.stderr)
            return 1
        if ans != "DELETE":
            print("已取消 (输入不是 'DELETE')", file=sys.stderr)
            return 1

    # 自动备份 (除非 --no-backup)
    if not no_backup:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = db.with_name(f"{db.stem}.backup-{ts}{db.suffix}")
        try:
            shutil.copy2(db, backup)
            print(f"✓ 已自动备份到: {backup}")
        except OSError as e:
            print(f"⚠ 备份失败 ({e}), 继续删除? 输入 'FORCE' 强制: ", file=sys.stderr, end="")
            try:
                if input().strip() != "FORCE":
                    print("已取消", file=sys.stderr)
                    return 1
            except (EOFError, KeyboardInterrupt):
                print("\n已取消", file=sys.stderr)
                return 1

    try:
        db.unlink()
        # 清理 WAL/SHM 旁车
        for suffix in ("-wal", "-shm", "-journal"):
            db.with_name(db.name + suffix).unlink(missing_ok=True)
        print(f"✓ 已重置数据库: {db}")
        print("  (如需恢复, 使用上一步的备份文件)")
        return 0
    except OSError as e:
        print(f"✗ 删除失败: {e}", file=sys.stderr)
        return 1


def cmd_config(args: argparse.Namespace) -> int:
    """``silo config <get|set|list|path>`` — 配置管理。"""
    sub = getattr(args, "config_cmd", None)
    if sub is None:
        print("用法: silo config {get|set|list|path}", file=sys.stderr)
        return 1

    from silo.platform.paths import config_path

    if sub == "path":
        print(str(config_path()))
        return 0

    from silo.core.config import iter_flat, load_settings

    if sub == "list":
        settings = load_settings()
        for k, v in iter_flat(settings):
            print(f"{k} = {v}")
        return 0

    if sub == "get":
        key = getattr(args, "key", None)
        if not key:
            print("✗ 缺少 key", file=sys.stderr)
            return 1
        settings = load_settings()
        for k, v in iter_flat(settings):
            if k == key:
                print(v)
                return 0
        print(f"✗ 未找到配置项: {key}", file=sys.stderr)
        return 1

    if sub == "set":
        key = getattr(args, "key", None)
        value = getattr(args, "value", None)
        if not key or value is None:
            print("✗ 用法: silo config set <key> <value>", file=sys.stderr)
            return 1
        from silo.core.config import SiloSettings, save_settings

        settings = load_settings()
        obj: dict = settings.model_dump()
        parts = key.split(".")
        cur: object = obj
        for p in parts[:-1]:
            if not isinstance(cur, dict) or p not in cur:
                print(f"✗ 无效路径: {key}", file=sys.stderr)
                return 1
            cur = cur[p]
        if not isinstance(cur, dict) or parts[-1] not in cur:
            print(f"✗ 无效路径: {key}", file=sys.stderr)
            return 1
        # 类型自动转换
        old = cur[parts[-1]]
        try:
            if isinstance(old, bool):
                new = value.lower() in {"1", "true", "yes", "on"}
            elif isinstance(old, int):
                new = int(value)
            elif isinstance(old, float):
                new = float(value)
            else:
                new = value
        except ValueError:
            new = value
        cur[parts[-1]] = new
        try:
            new_settings = SiloSettings(**obj)
        except Exception as e:
            print(f"✗ 配置校验失败: {e}", file=sys.stderr)
            return 1
        save_settings(new_settings)
        print(f"✓ {key} = {new}")
        return 0

    print(f"未知子命令: {sub}", file=sys.stderr)
    return 1


def cmd_upgrade(args: argparse.Namespace) -> int:
    """``silo upgrade`` — 检查并应用应用更新。"""
    _print_banner()
    print("\n🔄 检查更新...")
    try:
        from silo.platform.updater import apply_update, check_for_updates

        info = check_for_updates()
        if info is None:
            print("✓ 已是最新版本")
            return 0
        print(f"发现新版本: {info.version}")
        print(f"  发布时间: {info.released_at}")
        print(f"  更新说明: {info.notes[:200]}")
        ans = input("立即下载并安装? [y/N] ").strip().lower()
        if ans in {"y", "yes"}:
            apply_update(info)
            print("✓ 更新已下载, 下次启动生效")
            return 0
        print("已取消")
        return 0
    except ImportError:
        print("⚠ 更新器未实现 (R5 阶段补齐), 请前往 Releases 手动下载:")
        print("  https://github.com/silo-assistant/silo/releases")
        return 0
    except Exception as e:
        print(f"✗ 检查更新失败: {e}", file=sys.stderr)
        return 1


__all__: list[str] = [
    "cmd_companion",
    "cmd_config",
    "cmd_data",
    "cmd_doctor",
    "cmd_init",
    "cmd_refresh",
    "cmd_run",
    "cmd_setup",
    "cmd_status",
    "cmd_stop",
    "cmd_test",
    "cmd_upgrade",
]
