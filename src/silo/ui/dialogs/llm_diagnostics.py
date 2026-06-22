"""LLM 诊断对话框 — 检测 LLM 可用性 + 一键修复入口。

当 AI 助手按钮检测到 LLM 不可用时, 点击按钮弹出本对话框:
    - 检测 Ollama 服务是否运行 (HTTP GET /api/tags, 2s 超时)
    - 检测 Ollama 是否安装 (shutil.which)
    - 检测云端 provider 配置 (api_key 是否在 keyring)
    - 显示诊断结果 (✓/✗ + 说明)
    - "一键修复" 按钮: Ollama 未运行 → 启动 ``ollama serve``;
                      API key 缺失 → 跳转设置对话框 LLM Tab
    - "重新检测" 按钮: 重跑诊断
    - "关闭" 按钮

线程模型: 诊断检测在 Python 后台线程跑 (避免 2s 超时阻塞 UI),
结果通过 QObject 信号回主线程 (Qt 自动 marshal)。
"""

from __future__ import annotations

import contextlib
import logging
import shutil
import subprocess
import threading
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING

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

from silo.ui.themes.manager import TOKENS, get_palette

if TYPE_CHECKING:
    from silo.core.config import SiloSettings

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# 诊断检测函数 (纯函数, 便于单元测试)
# ---------------------------------------------------------------------------


def check_ollama_running(host: str = "http://localhost:11434") -> tuple[bool, str]:
    """检测 Ollama 是否运行。

    Args:
        host: Ollama 服务地址 (默认 ``http://localhost:11434``)。

    Returns:
        (是否运行, 说明文案)。
    """
    base = host.rstrip("/")
    try:
        req = urllib.request.Request(
            f"{base}/api/tags",
            headers={"User-Agent": "silo-diagnostics"},
        )
        with urllib.request.urlopen(req, timeout=2) as resp:
            if resp.status == 200:
                return True, "Ollama 服务运行中"
            return False, f"Ollama 服务响应异常 (HTTP {resp.status})"
    except Exception:
        return False, "Ollama 服务未启动"


def check_ollama_installed() -> tuple[bool, str]:
    """检测 Ollama 是否安装 (PATH 中可找到 ``ollama`` 可执行文件)。"""
    if shutil.which("ollama"):
        return True, "Ollama 已安装"
    return False, "Ollama 未安装 (未在 PATH 找到 ollama)"


def check_cloud_provider(settings: SiloSettings | None) -> tuple[bool, str]:
    """检测云端 LLM 配置是否就绪。

    判定逻辑:
        - 未配置 settings / provider 为 none / 本地 provider → 返回 (True, "未启用云端")
        - 云端 provider 但无 api_key → (False, "API key 缺失")
        - 云端 provider 且有 api_key → (True, "云端 provider 已配置")

    Args:
        settings: 全局配置 (None 时按"未配置"处理)。

    Returns:
        (是否就绪, 说明文案)。
    """
    if settings is None:
        return True, "未启用云端 provider"
    try:
        llm = settings.llm
    except AttributeError:
        return True, "未启用云端 provider"

    if llm.provider.value == "none" or llm.is_local:
        return True, "未启用云端 provider"

    # 云端 provider: 检查 api_key (优先从 keyring 读)
    api_key = llm.api_key or ""
    if not api_key:
        try:
            from silo.platform.secret_store import load_llm_api_key

            stored = load_llm_api_key(llm.provider.value)
            if stored:
                api_key = stored
        except Exception:
            log.debug("从 keyring 读取 api_key 失败", exc_info=True)

    if not api_key:
        return False, f"云端 {llm.provider.value} 未配置 API key"
    if not llm.cloud_confirmed:
        return False, f"云端 {llm.provider.value} 未确认 (需用户同意数据出本机)"
    return True, f"云端 {llm.provider.value} 已配置"


# ---------------------------------------------------------------------------
# 诊断结果模型
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DiagnosticItem:
    """单条诊断结果。"""

    name: str
    ok: bool
    message: str


@dataclass(frozen=True, slots=True)
class DiagnosticReport:
    """完整诊断报告。"""

    items: list[DiagnosticItem]

    @property
    def all_ok(self) -> bool:
        """是否所有项都通过 (即 LLM 可用)。

        注意: ``check_cloud_provider`` 在"未启用云端"时返回 ok=True,
        所以这里只要 Ollama 运行 OR 云端配置就绪即视为可用。
        """
        # 至少一项关键检测通过 (Ollama 运行 OR 云端就绪) 即认为 LLM 可用
        for item in self.items:
            if item.ok and ("Ollama 服务运行中" in item.message or "已配置" in item.message):
                return True
        return False

    @property
    def llm_available(self) -> bool:
        """LLM 是否可用 (Ollama 运行中 或 云端已配置)。"""
        for item in self.items:
            if item.ok and "Ollama 服务运行中" in item.message:
                return True
            if item.ok and "云端" in item.message and "已配置" in item.message:
                return True
        return False


# ---------------------------------------------------------------------------
# 跨线程信号中转 (后台线程 -> 主线程)
# ---------------------------------------------------------------------------


class _DiagnosticRelay(QObject):
    """跨线程诊断结果中转 (后台线程 -> 主线程信号)。"""

    finished = Signal(object)  # DiagnosticReport

    def forward(self, report: DiagnosticReport) -> None:
        """从任意线程调用, Qt 自动 marshal 到主线程。"""
        self.finished.emit(report)


# ---------------------------------------------------------------------------
# 对话框
# ---------------------------------------------------------------------------


class LLMDiagnosticsDialog(QDialog):
    """LLM 诊断对话框。

    用法::

        dlg = LLMDiagnosticsDialog(settings=settings, parent=window)
        dlg.exec()
    """

    def __init__(
        self,
        settings: SiloSettings | None = None,
        *,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._palette = get_palette("midnight")
        try:
            from silo.core.config import load_settings

            self._palette = get_palette(load_settings().ui.theme)
        except Exception:  # noqa: S110 - 主题解析失败用 midnight 兜底
            pass
        # 继承父窗口主题 (优先级最高)
        if parent is not None:
            import contextlib

            with contextlib.suppress(Exception):
                win = parent.window()
                if hasattr(win, "palette"):
                    self._palette = win.palette  # type: ignore[assignment]

        self._relay = _DiagnosticRelay()
        self._relay.finished.connect(self._on_diagnostics_finished)
        self._thread: threading.Thread | None = None
        self._report: DiagnosticReport | None = None

        self.setWindowTitle("LLM 诊断 — 思路 Silo")
        self.setMinimumSize(440, 360)
        self.resize(480, 420)
        self._build_ui()
        # 启动后立即跑一次诊断
        self._run_diagnostics()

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

        title = QLabel("LLM 诊断")
        title.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_lg}px; "
            f"font-weight: {t.fw_semibold}; border: none; background: transparent;"
        )
        h_layout.addWidget(title)

        subtitle = QLabel("检测 AI 助手可用性, 提供一键修复")
        subtitle.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; border: none; background: transparent;"
        )
        h_layout.addWidget(subtitle)
        layout.addWidget(header)

        # ---- 诊断结果区 ----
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

        self._fix_btn = QPushButton("🔧 一键修复")
        self._fix_btn.setObjectName("primary")
        self._fix_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fix_btn.setToolTip("尝试自动修复检测到的问题")
        self._fix_btn.clicked.connect(self._on_fix_clicked)
        self._fix_btn.setEnabled(False)  # 检测完成后根据结果启用
        bl.addWidget(self._fix_btn)

        self._retry_btn = QPushButton("🔄 重新检测")
        self._retry_btn.setObjectName("ghost")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.clicked.connect(self._run_diagnostics)
        bl.addWidget(self._retry_btn)

        bl.addStretch()

        close_btn = QPushButton("关闭")
        close_btn.setObjectName("ghost")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        bl.addWidget(close_btn)
        layout.addWidget(bottom)

    def _clear_results(self) -> None:
        """清空诊断结果区。"""
        while self._result_layout.count() > 1:
            item = self._result_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _add_result_row(self, item: DiagnosticItem) -> None:
        """添加一行诊断结果。"""
        p = self._palette
        t = TOKENS
        row = QFrame()
        row.setObjectName("card")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(t.sp_3, t.sp_2, t.sp_3, t.sp_2)
        row_layout.setSpacing(t.sp_2)

        icon_label = QLabel("✓" if item.ok else "✗")
        icon_color = p.green if item.ok else p.red
        icon_label.setStyleSheet(
            f"color: {icon_color}; font-size: {t.fs_lg}px; "
            f"font-weight: {t.fw_bold}; border: none; background: transparent;"
        )
        icon_label.setFixedWidth(20)
        row_layout.addWidget(icon_label)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(2)

        name_label = QLabel(item.name)
        name_label.setStyleSheet(
            f"color: {p.text}; font-size: {t.fs_sm}px; "
            f"font-weight: {t.fw_medium}; border: none; background: transparent;"
        )
        text_layout.addWidget(name_label)

        msg_label = QLabel(item.message)
        msg_label.setWordWrap(True)
        msg_label.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_xs}px; border: none; background: transparent;"
        )
        text_layout.addWidget(msg_label)
        row_layout.addLayout(text_layout, 1)
        self._result_layout.insertWidget(self._result_layout.count() - 1, row)

    def _show_loading(self) -> None:
        """显示检测中占位。"""
        p = self._palette
        t = TOKENS
        lbl = QLabel("检测中…")
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            f"color: {p.text_dim}; font-size: {t.fs_sm}px; border: none; background: transparent;"
        )
        self._result_layout.insertWidget(self._result_layout.count() - 1, lbl)

    # ==================================================================
    # 诊断检测 (后台线程)
    # ==================================================================

    def _run_diagnostics(self) -> None:
        """启动后台线程跑诊断检测 (非阻塞)。

        用 Python threading + QObject 信号中转 (与项目现有 SignalRelay 模式一致),
        避免 QThread 在阻塞 I/O 下的清理问题。
        """
        self._clear_results()
        self._show_loading()
        self._fix_btn.setEnabled(False)

        # 启动后台线程 (daemon=True, 随主进程退出)
        self._thread = threading.Thread(
            target=self._run_diagnostics_worker,
            name="silo-llm-diagnostics",
            daemon=True,
        )
        self._thread.start()

    def _run_diagnostics_worker(self) -> None:
        """后台线程: 执行诊断检测, 结果通过信号回主线程。"""
        items: list[DiagnosticItem] = []

        # 1. Ollama 是否安装
        installed, installed_msg = check_ollama_installed()
        items.append(DiagnosticItem(name="Ollama 安装", ok=installed, message=installed_msg))

        # 2. Ollama 是否运行
        host = "http://localhost:11434"
        if self._settings is not None:
            with contextlib.suppress(AttributeError):
                host = self._settings.llm.host or host
        running, running_msg = check_ollama_running(host)
        items.append(DiagnosticItem(name="Ollama 服务", ok=running, message=running_msg))

        # 3. 云端 provider 配置
        cloud_ok, cloud_msg = check_cloud_provider(self._settings)
        items.append(DiagnosticItem(name="云端 LLM", ok=cloud_ok, message=cloud_msg))

        # 通过信号回主线程
        self._relay.forward(DiagnosticReport(items=items))

    def _on_diagnostics_finished(self, report: DiagnosticReport) -> None:
        """诊断检测完成槽 (主线程)。"""
        self._report = report
        self._clear_results()
        for item in report.items:
            self._add_result_row(item)

        # 根据结果决定是否启用"一键修复"
        self._fix_btn.setEnabled(self._can_fix(report))

    # ==================================================================
    # 一键修复
    # ==================================================================

    def _can_fix(self, report: DiagnosticReport) -> bool:
        """判断当前诊断结果是否可一键修复。"""
        for item in report.items:
            # Ollama 已安装但未运行 → 可启动
            if "Ollama 服务" in item.name and not item.ok:
                installed_item = next((i for i in report.items if i.name == "Ollama 安装"), None)
                if installed_item and installed_item.ok:
                    return True
            # API key 缺失 → 跳转设置
            if "API key" in item.message or "未确认" in item.message:
                return True
        return False

    def _on_fix_clicked(self) -> None:
        """一键修复: 根据诊断结果尝试自动修复。"""
        if self._report is None:
            return
        fixed_anything = False
        for item in self._report.items:
            # Ollama 未运行 → 尝试启动
            if "Ollama 服务" in item.name and not item.ok and self._try_start_ollama():
                fixed_anything = True
                break  # 启动后等重新检测验证
            # API key 缺失 / 未确认 → 跳转设置
            if "API key" in item.message or "未确认" in item.message:
                self._open_settings_llm_tab()
                return  # 设置对话框打开后等用户操作

        if fixed_anything:
            # 等待 1.5 秒后重新检测 (ollama serve 启动需要时间)
            from PySide6.QtCore import QTimer

            QTimer.singleShot(1500, self._run_diagnostics)
        else:
            self._toast("未能自动修复, 请手动处理")

    def _try_start_ollama(self) -> bool:
        """尝试启动 ``ollama serve`` (非阻塞)。

        Returns:
            是否成功发起启动命令 (不代表服务已就绪, 仅表示进程已启动)。
        """
        try:
            # subprocess.Popen 非阻塞, 不等待 ollama serve 完成
            # stdout/stderr 重定向避免污染 Silo 控制台
            subprocess.Popen(
                ["ollama", "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=self._subprocess_creation_flags(),
            )
            log.info("已发起 ollama serve 启动命令")
            self._toast("正在启动 Ollama 服务…")
            return True
        except FileNotFoundError:
            self._toast("Ollama 未安装, 请先安装 ollama")
            return False
        except Exception:
            log.exception("启动 ollama serve 失败")
            self._toast("启动 Ollama 失败, 请手动运行 ollama serve")
            return False

    @staticmethod
    def _subprocess_creation_flags() -> int:
        """Windows 下用 CREATE_NO_WINDOW 避免弹出控制台窗口。"""
        import sys

        if sys.platform == "win32":
            try:
                import subprocess as _sp

                return _sp.CREATE_NO_WINDOW  # type: ignore[attr-defined]
            except AttributeError:
                return 0
        return 0

    def _open_settings_llm_tab(self) -> None:
        """打开设置对话框并定位到 LLM Tab。"""
        try:
            from silo.core.config import load_settings
            from silo.ui.dialogs.settings import SettingsDialog

            settings = self._settings or load_settings()
            dlg = SettingsDialog(settings=settings, parent=self)
            # 尝试切换到 LLM Tab (索引 1)
            try:
                from PySide6.QtWidgets import QTabWidget

                tabs = dlg.findChild(QTabWidget)
                if tabs is not None and tabs.count() > 1:
                    tabs.setCurrentIndex(1)
            except Exception:  # noqa: S110 - 找不到 Tab 不影响打开设置
                pass
            dlg.exec()
        except Exception:
            log.exception("打开设置对话框失败")
            self._toast("打开设置失败")

    # ==================================================================
    # 辅助
    # ==================================================================

    def _toast(self, message: str) -> None:
        """在对话框内显示简短提示 (用状态栏式 QLabel)。"""
        # 简化: 用 log + 父窗口 ToastHost (如果有的话)
        log.info("LLM 诊断: %s", message)
        parent = self.parent()
        if parent is not None and hasattr(parent, "_toast_host"):
            with contextlib.suppress(Exception):  # Toast 失败不影响主流程
                parent._toast_host.show(message, severity="info")  # type: ignore[attr-defined]  # noqa: SLF001

    def _cleanup_thread(self) -> None:
        """清理后台诊断线程 (等待完成, daemon 线程最多等 2s)。"""
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    def closeEvent(self, event: object) -> None:  # noqa: N802
        """关闭时清理后台线程。"""
        self._cleanup_thread()
        super().closeEvent(event)  # type: ignore[arg-type]


__all__ = [
    "DiagnosticItem",
    "DiagnosticReport",
    "LLMDiagnosticsDialog",
    "check_cloud_provider",
    "check_ollama_installed",
    "check_ollama_running",
]
