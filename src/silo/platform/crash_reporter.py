"""崩溃报告 (R5 新增)。

v1 没有任何异常捕获机制 —— 一个未处理的 traceback 直接让应用崩溃消失,
用户看不到错误, 无法反馈, 维护者也无法诊断。

v2 实现:
    1. :func:`install_crash_handler` 安装全局 ``sys.excepthook``
    2. 未处理异常 → 写本地 crash log (带时间戳 + 堆栈)
    3. GUI 模式弹对话框: 显示错误 + "复制到剪贴板" + "打开 issue" 按钮
    4. headless 模式打到 stderr

不发送任何数据到外部服务器 (隐私承诺)。
"""

from __future__ import annotations

import logging
import platform
import sys
import traceback
from datetime import datetime
from pathlib import Path
from types import TracebackType

log = logging.getLogger(__name__)

_CRASH_LOG_DIR: Path | None = None


def set_crash_log_dir(path: Path) -> None:
    """设置 crash log 存放目录 (启动时由 app.py 调用)。"""
    global _CRASH_LOG_DIR
    _CRASH_LOG_DIR = path
    path.mkdir(parents=True, exist_ok=True)


def _format_crash_report(
    exc_type: type[BaseException],
    exc_value: BaseException,
    tb: TracebackType | None,
) -> str:
    """格式化崩溃报告 (带环境信息)。"""
    from silo import __version__

    tb_str = "".join(traceback.format_exception(exc_type, exc_value, tb))
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return (
        f"思路 Silo 崩溃报告\n"
        f"================\n"
        f"时间: {ts}\n"
        f"版本: {__version__}\n"
        f"平台: {platform.platform()}\n"
        f"Python: {sys.version.split()[0]}\n"
        f"\n"
        f"异常类型: {exc_type.__name__}\n"
        f"异常信息: {exc_value}\n"
        f"\n"
        f"堆栈:\n{tb_str}\n"
    )


def _save_crash_log(report: str) -> Path | None:
    """保存崩溃报告到本地文件。"""
    if _CRASH_LOG_DIR is None:
        return None
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = _CRASH_LOG_DIR / f"crash-{ts}.log"
    try:
        path.write_text(report, encoding="utf-8")
        return path
    except OSError:
        log.warning("崩溃报告保存失败", exc_info=True)
        return None


def _show_crash_dialog(report: str, log_path: Path | None) -> None:
    """GUI 模式弹崩溃对话框 (best-effort, 失败则打 stderr)。"""
    try:
        from PySide6.QtWidgets import (
            QApplication,
            QDialog,
            QLabel,
            QPushButton,
            QTextEdit,
            QVBoxLayout,
        )

        app = QApplication.instance()
        if app is None:
            # 无 QApplication, 退回 stderr
            return

        # v4: 测试 / headless 环境不弹模态框, 否则 dlg.exec() 永久阻塞。
        # PYTEST_CURRENT_TEST 由 pytest 在测试运行时设置; SILO_HEADLESS 显式标记无头。
        import os

        if os.environ.get("PYTEST_CURRENT_TEST") or os.environ.get("SILO_HEADLESS"):
            log.warning("测试 / headless 环境, 崩溃对话框退回 stderr (报告: %s)", log_path)
            return

        dlg = QDialog()
        dlg.setWindowTitle("😱 Silo 遇到了一个错误")
        dlg.setMinimumSize(560, 420)
        layout = QVBoxLayout(dlg)

        msg = QLabel(
            "思路 Silo 遇到了一个未处理的错误。请将下面的信息复制并报告,"
            "帮助我们修复。你的数据是安全的。"
        )
        msg.setWordWrap(True)
        layout.addWidget(msg)

        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(report)
        layout.addWidget(text)

        from PySide6.QtGui import QGuiApplication

        def _copy() -> None:
            cb = QGuiApplication.clipboard()
            if cb:
                cb.setText(report)

        def _open_issue() -> None:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(
                QUrl("https://github.com/yry1816186-pixel/Silo/issues/new?template=bug_report.md")
            )

        copy_btn = QPushButton("📋 复制到剪贴板")
        copy_btn.clicked.connect(_copy)
        layout.addWidget(copy_btn)

        issue_btn = QPushButton("🐛 打开 GitHub 报告 Issue")
        issue_btn.clicked.connect(_open_issue)
        layout.addWidget(issue_btn)

        if log_path:
            log_label = QLabel(f"📁 报告已保存: {log_path}")
            log_label.setStyleSheet("color: #888;")
            layout.addWidget(log_label)

        dlg.exec()
    except Exception:
        # GUI 也挂了, 退回 stderr
        log.debug("GUI 崩溃对话框显示失败, 退回 stderr", exc_info=True)


def _crash_excepthook(
    exc_type: type[BaseException],
    exc_value: BaseException,
    tb: TracebackType | None,
) -> None:
    """全局异常钩子。"""
    # 先打到标准 logging
    log.critical("未处理异常", exc_info=(exc_type, exc_value, tb))

    # 格式化报告
    report = _format_crash_report(exc_type, exc_value, tb)
    log_path = _save_crash_log(report)

    # GUI 提示 (best-effort)
    _show_crash_dialog(report, log_path)


def install_crash_handler(*, crash_log_dir: Path | None = None) -> None:
    """安装全局崩溃处理器。

    Args:
        crash_log_dir: crash log 存放目录 (None 用默认 logs/)。
    """
    if crash_log_dir is not None:
        set_crash_log_dir(crash_log_dir)
    elif _CRASH_LOG_DIR is None:
        try:
            from silo.platform.paths import logs_dir

            set_crash_log_dir(logs_dir())
        except Exception:
            log.debug("设置默认 crash log 目录失败", exc_info=True)

    sys.excepthook = _crash_excepthook
    log.info("崩溃处理器已安装 (crash log dir: %s)", _CRASH_LOG_DIR)


__all__ = [
    "install_crash_handler",
    "set_crash_log_dir",
]
