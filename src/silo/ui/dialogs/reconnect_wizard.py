"""数据源重连向导 — 检测 + 一键修复入口。

当微信数据源离线时 (微信未运行 / db 锁定 / 密钥失效), 主窗口顶部
"离线 banner" 上的"重连"按钮弹出本对话框:

    - 显示当前健康状态 (✓/✗ 列表: 微信运行 / db 可访问 / 密钥有效)
    - "重新检测" 按钮: 重跑 :meth:`WeChatDataSource.health_check_detailed`
    - "一键修复" 按钮:
        * 微信未运行 → 尝试启动微信 (subprocess.Popen, 非阻塞)
        * db 锁定     → 提示关闭其他占用 db 的进程
        * key 失效    → 跳转 ``silo setup`` (重新初始化)
    - "关闭" 按钮

线程模型: 健康检测在 Python 后台线程跑 (避免阻塞 UI),
结果通过 QObject 信号回主线程 (Qt 自动 marshal)。
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import sys
import threading
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from silo.ui.i18n import tr
from silo.ui.themes.manager import TOKENS, Palette, get_palette

if TYPE_CHECKING:
    from silo.datasources.wechat.backend import WeChatDataSource

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 跨线程信号中转 (后台线程 -> 主线程)
# ---------------------------------------------------------------------------


class _HealthCheckRelay(QObject):
    """跨线程健康检查结果中转 (后台线程 -> 主线程信号)。"""

    finished = Signal(object)  # dict[str, Any]

    def forward(self, report: dict[str, Any]) -> None:
        """从任意线程调用, Qt 自动 marshal 到主线程。"""
        self.finished.emit(report)


# ---------------------------------------------------------------------------
# 对话框
# ---------------------------------------------------------------------------


class ReconnectWizard(QDialog):
    """数据源重连向导对话框。

    用法::

        dlg = ReconnectWizard(data_source=wechat_ds, parent=window)
        dlg.exec()
    """

    def __init__(
        self,
        data_source: WeChatDataSource | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._data_source = data_source
        self._palette: Palette = get_palette("midnight")
        try:
            from silo.core.config import load_settings

            self._palette = get_palette(load_settings().ui.theme)
        except Exception:  # noqa: S110 - 主题解析失败用 midnight 兜底
            pass
        # 继承父窗口主题 (优先级最高)
        if parent is not None:
            with contextlib.suppress(Exception):
                win = parent.window()
                if hasattr(win, "palette"):
                    self._palette = win.palette  # type: ignore[assignment]

        self._relay = _HealthCheckRelay()
        self._relay.finished.connect(self._on_check_finished)
        self._thread: threading.Thread | None = None
        self._report: dict[str, Any] | None = None

        self.setWindowTitle(tr("数据源重连 — 思路 Silo"))
        self.setMinimumSize(440, 360)
        self.resize(480, 420)
        self._build_ui()
        # 启动后立即跑一次检测
        self._run_check()

    # ==================================================================
    # UI
    # ==================================================================

    def _build_ui(self) -> None:
        p = self._palette
        t = TOKENS
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- 顶部标题 ----
        header = QFrame()
        header.setObjectName("inset")
        h_layout = QVBoxLayout(header)
        h_layout.setContentsMargins(t.sp_4, t.sp_3, t.sp_4, t.sp_3)
        h_layout.setSpacing(t.sp_1)

        title = QLabel(tr("数据源重连"))
        title.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_lg}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        h_layout.addWidget(title)

        subtitle = QLabel(tr("检测数据源健康状态, 提供一键修复"))
        subtitle.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            "border: none; background: transparent;"
        )
        h_layout.addWidget(subtitle)
        layout.addWidget(header)

        # ---- 健康状态结果区 ----
        self._result_frame = QFrame()
        self._result_layout = QVBoxLayout(self._result_frame)
        self._result_layout.setContentsMargins(t.sp_4, t.sp_3, t.sp_4, t.sp_3)
        self._result_layout.setSpacing(t.sp_2)
        self._result_layout.addStretch()
        layout.addWidget(self._result_frame, 1)

        # ---- 底部按钮栏 ----
        bottom = QFrame()
        bottom.setObjectName("inset")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(t.sp_4, t.sp_2, t.sp_4, t.sp_2)
        bl.setSpacing(t.sp_2)

        self._fix_btn = QPushButton(tr("🔧 一键修复"))
        self._fix_btn.setObjectName("primary")
        self._fix_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fix_btn.setToolTip(tr("尝试自动修复检测到的问题"))
        self._fix_btn.clicked.connect(self._on_fix_clicked)
        self._fix_btn.setEnabled(False)
        bl.addWidget(self._fix_btn)

        self._retry_btn = QPushButton(tr("🔄 重新检测"))
        self._retry_btn.setObjectName("ghost")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self._run_check)
        bl.addWidget(self._retry_btn)

        bl.addStretch()

        close_btn = QPushButton(tr("关闭"))
        close_btn.setObjectName("ghost")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bl.addWidget(close_btn)
        layout.addWidget(bottom)

    def _clear_results(self) -> None:
        """清空健康状态结果区。"""
        while self._result_layout.count() > 1:
            item = self._result_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _show_loading(self) -> None:
        """显示检测中占位。"""
        p = self._palette
        t = TOKENS
        lbl = QLabel(tr("检测中…"))
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; "
            "border: none; background: transparent;"
        )
        self._result_layout.insertWidget(self._result_layout.count() - 1, lbl)

    def _add_check_row(self, name: str, ok: bool, message: str) -> None:
        """添加一行健康状态结果。"""
        p = self._palette
        t = TOKENS
        row = QFrame()
        row.setObjectName("card")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        row_layout.setSpacing(t.sp_2)

        icon_label = QLabel("✓" if ok else "✗")
        icon_color = p.green if ok else p.red
        icon_label.setStyleSheet(
            f"color: {icon_color}; font-size: {t.fs_lg}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        icon_label.setFixedWidth(20)
        row_layout.addWidget(icon_label)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        name_label = QLabel(name)
        name_label.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_sm}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        text_layout.addWidget(name_label)

        msg_label = QLabel(message)
        msg_label.setWordWrap(True)
        msg_label.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_xs}px; "
            "border: none; background: transparent;"
        )
        text_layout.addWidget(msg_label)
        row_layout.addLayout(text_layout, 1)
        self._result_layout.insertWidget(self._result_layout.count() - 1, row)

    # ==================================================================
    # 健康检测 (后台线程)
    # ==================================================================

    def _run_check(self) -> None:
        """启动后台线程跑健康检测 (非阻塞)。"""
        self._clear_results()
        self._show_loading()
        self._fix_btn.setEnabled(False)

        self._thread = threading.Thread(
            target=self._run_check_worker,
            name="silo-reconnect-wizard",
            daemon=True,
        )
        self._thread.start()

    def _run_check_worker(self) -> None:
        """后台线程: 执行健康检测, 结果通过信号回主线程。"""
        report: dict[str, Any]
        if self._data_source is None:
            # 无数据源 → 全部不通过
            report = {
                "healthy": False,
                "wechat_running": False,
                "db_accessible": False,
                "key_valid": False,
                "issues": ["no_data_source"],
                "fix_suggestions": [tr("重新运行 silo setup")],
            }
        else:
            try:
                report = self._data_source.health_check_detailed()
            except Exception as exc:
                log.exception("健康检测异常")
                report = {
                    "healthy": False,
                    "wechat_running": False,
                    "db_accessible": False,
                    "key_valid": False,
                    "issues": ["check_failed"],
                    "fix_suggestions": [tr("查看日志, 错误: {err}").format(err=str(exc))],
                }
        self._relay.forward(report)

    def _on_check_finished(self, report: dict[str, Any]) -> None:
        """健康检测完成槽 (主线程)。"""
        self._report = report
        self._clear_results()

        # 微信运行状态
        self._add_check_row(
            tr("微信运行"),
            bool(report.get("wechat_running")),
            tr("微信客户端正在运行") if report.get("wechat_running") else tr("微信未运行"),
        )
        # db 可访问
        self._add_check_row(
            tr("数据库可访问"),
            bool(report.get("db_accessible")),
            tr("db 目录可读") if report.get("db_accessible") else tr("db 目录不存在或被锁定"),
        )
        # 密钥有效
        self._add_check_row(
            tr("密钥有效"),
            bool(report.get("key_valid")),
            tr("passphrase 验证通过") if report.get("key_valid") else tr("密钥缺失或失效"),
        )

        # 根据结果决定是否启用"一键修复"
        self._fix_btn.setEnabled(self._can_fix(report))

    # ==================================================================
    # 一键修复
    # ==================================================================

    def _can_fix(self, report: dict[str, Any]) -> bool:
        """判断当前健康结果是否可一键修复。"""
        issues = report.get("issues", [])
        # 微信未运行 / db 锁定 / key 失效 都可尝试修复
        return any(
            issue in {"wechat_not_running", "db_locked", "key_invalid"}
            for issue in issues
        )

    def _on_fix_clicked(self) -> None:
        """一键修复: 根据健康结果尝试自动修复。"""
        if self._report is None:
            return
        issues = self._report.get("issues", [])
        fixed_anything = False

        if "wechat_not_running" in issues and self._try_start_wechat():
            fixed_anything = True

        if "db_locked" in issues:
            # db 锁定只能提示用户手动关闭其他进程
            self._toast(tr("请关闭其他占用 db 的进程 (如另一个 Silo 实例)"))

        if "key_invalid" in issues:
            # key 失效 → 跳转 silo setup
            self._run_silo_setup()
            return

        if fixed_anything:
            # 等待 1.5 秒后重新检测 (微信启动需要时间)
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1500, self._run_check)
        else:
            self._toast(tr("未能自动修复, 请手动处理"))

    def _try_start_wechat(self) -> bool:
        """尝试启动微信进程 (非阻塞)。

        Returns:
            是否成功发起启动命令 (不代表微信已就绪, 仅表示进程已启动)。
        """
        try:
            from silo.platform.companion import start_wechat

            ok = start_wechat()
            if ok:
                self._toast(tr("正在启动微信…"))
                return True
            self._toast(tr("未找到微信, 请手动启动"))
            return False
        except Exception:
            log.exception("启动微信失败")
            self._toast(tr("启动微信失败, 请手动启动"))
            return False

    def _run_silo_setup(self) -> None:
        """跳转 silo setup (重新初始化微信数据源)。

        在独立子进程跑 ``silo setup``, 避免影响当前 Silo 实例。
        """
        try:
            kwargs: dict[str, Any] = {}
            if sys.platform == "win32":
                kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
            subprocess.Popen(
                [sys.executable, "-m", "silo", "setup"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kwargs,
            )
            self._toast(tr("已启动 silo setup, 请在弹出窗口中完成配置"))
        except Exception:
            log.exception("启动 silo setup 失败")
            self._toast(tr("启动 silo setup 失败, 请手动运行"))

    # ==================================================================
    # 辅助
    # ==================================================================

    def _toast(self, message: str) -> None:
        """在对话框内显示简短提示 (用父窗口 ToastHost 如果有的话)。"""
        log.info("重连向导: %s", message)
        parent = self.parent()
        if parent is not None and hasattr(parent, "_toast_host"):
            with contextlib.suppress(Exception):
                parent._toast_host.show(message, severity="info")  # type: ignore[attr-defined]  # noqa: SLF001

    def _cleanup_thread(self) -> None:
        """清理后台检测线程 (等待完成, daemon 线程最多等 2s)。"""
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def closeEvent(self, event: object) -> None:  # noqa: N802
        """关闭时清理后台线程。"""
        self._cleanup_thread()
        super().closeEvent(event)  # type: ignore[arg-type]


__all__ = ["ReconnectWizard"]
