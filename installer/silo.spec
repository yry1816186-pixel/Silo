# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec — 思路 Silo Windows 打包配置。

构建命令:
    pyinstaller installer/silo.spec --clean --noconfirm

产物:
    dist/silo/silo.exe  (单目录, 含依赖)
    配合 Inno Setup 打成安装包, 或 zip 成便携版
"""

import sys
from pathlib import Path

block_cipher = None

a = Analysis(
    ["src/silo/__main__.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        # 打包资源 (主题 QSS / 图标等, 目前无外部资源文件)
        # ("src/silo/ui/resources/*", "silo/ui/resources"),
    ],
    hiddenimports=[
        # LiteLLM 需要的 provider 子模块
        "litellm",
        # PySide6 插件
        "PySide6.QtCore",
        "PySide6.QtGui",
        "PySide6.QtWidgets",
        # zstandard
        "zstandard",
        # 本项目所有子模块 (确保 PyInstaller 识别)
        "silo.core",
        "silo.core.config",
        "silo.core.models",
        "silo.core.repository",
        "silo.core.importance",
        "silo.core.feedback",
        "silo.core.events",
        "silo.datasources",
        "silo.datasources.base",
        "silo.datasources.registry",
        "silo.datasources.wechat.backend",
        "silo.datasources.wechat.key_provider",
        "silo.datasources.wechat.message_parser",
        "silo.datasources.wechat.rust_bridge",
        "silo.datasources.wechat.binary_manager",
        "silo.datasources.manual.backend",
        "silo.llm.provider",
        "silo.llm.prompts",
        "silo.llm.analyzer",
        "silo.scheduler.engine",
        "silo.platform.paths",
        "silo.platform.single_instance",
        "silo.platform.autostart",
        "silo.ui.main_window",
        "silo.ui.themes.manager",
        "silo.ui.widgets.todo_card",
        "silo.app",
        "silo.cli",
        "silo.cli_handlers",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 排除不必要的模块减小体积
        "tkinter",
        "unittest",
        "test",
        "tests",
        "pytest",
        "mypy",
        "ruff",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="silo",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[
        "vcruntime140.dll",
        "python3.dll",
        "Qt6Core.dll",
        "Qt6Gui.dll",
        "Qt6Widgets.dll",
    ],
    runtime_tmpdir=None,
    console=False,  # GUI 应用, 无控制台
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # TODO: 添加应用图标 installer/silo.ico
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[
        "vcruntime140.dll",
        "python3.dll",
        "Qt6Core.dll",
        "Qt6Gui.dll",
        "Qt6Widgets.dll",
    ],
    name="silo",
)
