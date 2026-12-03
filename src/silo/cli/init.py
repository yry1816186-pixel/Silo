"""``silo init`` — 首次运行初始化向导。

从原 ``silo.cli_handlers`` 拆分而来 (B2: 巨型模块拆分); 向后兼容由
``silo.cli_handlers`` 的 re-export shim 保证。
"""

from __future__ import annotations

import argparse
import sys

from silo.cli._common import _print_banner
from silo.ui.i18n import tr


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
            print(tr("✓ 配置已保存, 即将启动 Silo..."))
            return 0
        print(tr("已取消初始化"))
        return 1
    except Exception as e:
        # 无 GUI 环境: 文本兜底
        print(tr("\n(GUI 向导不可用: {error})").format(error=e), file=sys.stderr)
        print(tr("请在桌面环境运行 `silo` 启动向导, 或手动编辑配置:"), file=sys.stderr)
        from silo.platform.paths import config_path

        print(f"  {config_path()}", file=sys.stderr)
        print(tr("\n最小配置示例:"), file=sys.stderr)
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
