"""设置对话框 (R4 新增)。

v1 完全缺失 (ui/dialogs/__init__.py 是空 ``__all__=[]``), LLM/调度/数据源/
主题/自启没有任何一项可从 UI 改, 只能手动编辑 config.toml。

v2 实现分页式设置对话框:
    - 通用: 语言 / 主题 / 启动时最小化 / 刷新间隔
    - LLM: provider 选择 / model / host / api_key / 云端确认
    - 数据源: 列出已配置 + 健康状态
    - 隐私: 云端确认 / PII 脱敏开关 / token 预算

改动保存到 config.toml, 通过 :data:`EventType.CONFIG_CHANGED` 通知运行时热重载。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

# v4: 配色 token 化 (替代散落的硬编码 #3498DB / #E67E22 / #5DADE2)
from PySide6.QtCore import Qt as _Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from silo.ui.i18n import tr
from silo.ui.themes.manager import get_palette

if TYPE_CHECKING:
    from silo.core.config import SiloSettings

log = logging.getLogger(__name__)


# v4: 当前主题配色 (用于内联 hint 文字色)。主题切换时 QSS 会重算, 这里惰性解析。
def _current_accent_info() -> str:
    try:
        from silo.core.config import load_settings

        return get_palette(load_settings().ui.theme).accent_info
    except Exception:
        return "#2383E2"  # Notion blue 兜底


def _current_accent_warning() -> str:
    try:
        from silo.core.config import load_settings

        return get_palette(load_settings().ui.theme).accent_warning
    except Exception:
        return "#D9730D"


class SettingsDialog(QDialog):
    """设置对话框 (分页)。

    用法::

        dlg = SettingsDialog(settings=current_settings, parent=window)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            new_settings = dlg.get_settings()
            save_settings(new_settings)
    """

    def __init__(self, settings: SiloSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._original = settings
        self._result: SiloSettings | None = None
        self.setWindowTitle(tr("设置 — 思路 Silo"))
        self.setMinimumSize(520, 480)
        self._build_ui(settings)
        self._populate(settings)

    def _build_ui(self, settings: SiloSettings) -> None:
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(settings), tr("⚙️  通用"))
        tabs.addTab(self._build_llm_tab(settings), tr("🧠  LLM"))
        tabs.addTab(self._build_datasources_tab(settings), tr("🔌  数据源"))
        tabs.addTab(self._build_companion_tab(settings), tr("💬  微信联动"))
        tabs.addTab(self._build_privacy_tab(settings), tr("🔒  隐私"))
        # Phase 4 Task 21: 关于/更新 Tab
        tabs.addTab(self._build_about_tab(settings), tr("ℹ️  关于"))
        layout.addWidget(tabs)

        # 确定/取消 + 恢复默认 (v3)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ---- 各分页 ----

    def _build_general_tab(self, settings: SiloSettings) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)

        self._lang_combo = QComboBox()
        self._lang_combo.addItems(["zh-CN", "en-US"])
        form.addRow(tr("语言:"), self._lang_combo)

        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["dark", "light", "midnight", "system"])
        form.addRow(tr("主题:"), self._theme_combo)

        # Phase 3: 密度模式 (DensityMode 接线)
        self._density_combo = QComboBox()
        self._density_combo.addItems(["comfortable", "compact"])
        self._density_combo.setItemData(0, tr("宽松留白, 阅读舒适"), _Qt.ToolTipRole)
        self._density_combo.setItemData(1, tr("紧凑间距, 信息密集 (适合小屏)"), _Qt.ToolTipRole)
        form.addRow(tr("界面密度:"), self._density_combo)

        self._minimize_check = QCheckBox(tr("启动时最小化到托盘"))
        form.addRow(self._minimize_check)

        self._refresh_spin = QSpinBox()
        self._refresh_spin.setRange(5, 1440)
        self._refresh_spin.setSuffix(tr(" 分钟"))
        form.addRow(tr("刷新间隔:"), self._refresh_spin)

        self._lookback_spin = QSpinBox()
        self._lookback_spin.setRange(10, 10080)
        self._lookback_spin.setSuffix(tr(" 分钟"))
        form.addRow(tr("首次回看时长:"), self._lookback_spin)

        # F6: 免打扰时段
        self._quiet_hours_edit = QLineEdit()
        self._quiet_hours_edit.setPlaceholderText(tr("如 23:00-07:00 (留空=关闭)"))
        form.addRow(tr("免打扰时段:"), self._quiet_hours_edit)

        self._quiet_urgent_check = QCheckBox(tr("免打扰时段内, 紧急待办仍提醒"))
        form.addRow(self._quiet_urgent_check)

        return tab

    def _build_llm_tab(self, settings: SiloSettings) -> QWidget:
        """v3.2: 重做 LLM tab — 丰富模型选择 + 设备推荐 + 拉模型引导。"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(10)

        # ---- 设备信息 ----
        from silo.llm.models import detect_device_tier, get_device_ram_gb

        ram = get_device_ram_gb()
        tier = detect_device_tier()
        tier_name = {
            "low": tr("低配"),
            "mid": tr("中配"),
            "high": tr("高配"),
        }.get(tier, tr("未知"))
        dev_label = QLabel(tr("💻 设备: {ram}GB 内存 ({tier})").format(ram=ram, tier=tier_name))
        dev_label.setObjectName("dim")
        layout.addWidget(dev_label)

        # ---- Provider 选择 ----
        prov_box = QGroupBox(tr("模型来源"))
        prov_layout = QFormLayout(prov_box)

        self._provider_combo = QComboBox()
        from silo.llm.provider import available_providers

        for prov in list(available_providers()):
            self._provider_combo.addItem(prov.value)
        self._provider_combo.insertItem(0, "none")
        self._provider_combo.currentTextChanged.connect(self._on_llm_provider_changed)
        prov_layout.addRow(tr("来源:"), self._provider_combo)

        layout.addWidget(prov_box)

        # ---- 模型选择区 (随 provider 动态变化) ----
        self._model_box = QGroupBox(tr("模型选择"))
        self._model_layout = QVBoxLayout(self._model_box)

        # 模型下拉 (推荐模型 + 已装模型)
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)  # 允许手动输入自定义模型
        self._model_layout.addWidget(QLabel(tr("选择或输入模型:")))
        self._model_layout.addWidget(self._model_combo)

        # 拉模型引导 (仅 ollama 显示)
        self._pull_hint = QLabel()
        self._pull_hint.setWordWrap(True)
        self._pull_hint.setStyleSheet(f"color: {_current_accent_info()}; padding: 4px;")
        self._pull_hint.setTextInteractionFlags(_Qt.TextInteractionFlag.TextSelectableByMouse)
        self._model_layout.addWidget(self._pull_hint)

        # v4: 下载按钮 (后台下载推荐模型, 带实时进度)
        self._pull_btn = QPushButton(tr("⬇ 下载推荐模型"))
        self._pull_btn.clicked.connect(self._on_pull_clicked)
        self._model_layout.addWidget(self._pull_btn)
        self._pull_progress = QLabel()  # 进度文字 (下载时显示)
        self._pull_progress.setObjectName("dim")
        self._pull_progress.hide()
        self._model_layout.addWidget(self._pull_progress)

        # 已装模型状态
        self._installed_label = QLabel()
        self._installed_label.setObjectName("dim")
        self._model_layout.addWidget(self._installed_label)

        layout.addWidget(self._model_box)

        # ---- 连接参数 ----
        conn_box = QGroupBox(tr("连接参数"))
        conn_form = QFormLayout(conn_box)

        self._host_edit = QLineEdit()
        conn_form.addRow(tr("Host (本地服务):"), self._host_edit)

        self._apikey_edit = QLineEdit()
        self._apikey_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._apikey_edit.setPlaceholderText("sk-...")
        conn_form.addRow(tr("API Key (云端):"), self._apikey_edit)

        self._temp_spin = QSpinBox()
        self._temp_spin.setRange(0, 200)
        self._temp_spin.setSingleStep(5)
        self._temp_spin.setValue(int(settings.llm.temperature * 100))
        self._temp_spin.setSuffix(" %")
        conn_form.addRow("Temperature:", self._temp_spin)

        layout.addWidget(conn_box)

        # ---- 隐私警告 (动态) ----
        self._cloud_warning = QLabel()
        self._cloud_warning.setWordWrap(True)
        self._cloud_warning.setStyleSheet(f"color: {_current_accent_warning()}; padding: 8px;")
        layout.addWidget(self._cloud_warning)

        layout.addStretch()
        return tab

    def _on_llm_provider_changed(self, provider: str) -> None:
        """provider 切换时, 动态更新模型列表 + 引导 + 警告。"""
        from silo.core.config import LLMProvider
        from silo.llm.models import (
            format_ollama_pull_cmd,
            is_ollama_running,
            list_ollama_models,
            recommend_models,
        )

        # 清空模型下拉
        self._model_combo.clear()

        # 添加推荐模型
        recommended = recommend_models(provider)
        for m in recommended:
            label = f"{m.name} ({m.params}, {m.ram_gb}GB) — {m.desc}"
            self._model_combo.addItem(label, m.id)

        # 本地 ollama: 检测已装模型 + 拉模型引导
        if provider == "ollama":
            host = self._host_edit.text().strip() or "http://localhost:11434"
            if is_ollama_running(host):
                installed = list_ollama_models(host)
                if installed:
                    self._installed_label.setText(
                        tr("✓ 已装模型: {models}").format(models=", ".join(installed[:5]))
                    )
                    # 把已装但不在推荐里的也加入下拉
                    recommended_ids = {m.id for m in recommended}
                    for mid in installed:
                        if mid not in recommended_ids:
                            self._model_combo.addItem(
                                tr("📦 {model} (已安装)").format(model=mid), mid
                            )
                else:
                    self._installed_label.setText(tr("Ollama 运行中但无已装模型"))
            else:
                self._installed_label.setText(
                    tr("⚠ Ollama 未运行 (https://ollama.com/download)")
                )

            # 拉模型引导
            if recommended:
                best = recommended[0]
                self._pull_hint.setText(
                    tr("💡 拉取推荐模型 (终端运行):")
                    + "\n"
                    + f"   {format_ollama_pull_cmd(best.id)}\n"
                    + tr("   (约 {ram}GB 内存, 适合你的设备)").format(ram=best.ram_gb)
                )
            self._pull_hint.show()
        else:
            self._pull_hint.hide()
            self._installed_label.setText("")

        # 云端警告
        try:
            is_cloud = LLMProvider(provider) not in (
                LLMProvider.NONE,
                LLMProvider.OLLAMA,
                LLMProvider.LMSTUDIO,
            )
        except ValueError:
            is_cloud = False
        if is_cloud:
            self._cloud_warning.setText(
                tr("⚠️ 云端 provider 启用后, 消息内容将离开本机!")
                + "\n"
                + tr("   (会自动 PII 脱敏手机号/身份证等, 但聊天内容仍会上传)")
                + "\n"
                + tr("   在「隐私」标签页确认同意后生效。")
            )
        else:
            self._cloud_warning.setText(tr("🔒 本地推理, 数据全程不出本机"))

        # 默认选第一个推荐模型
        if self._model_combo.count() > 0:
            self._model_combo.setCurrentIndex(0)

        # v4: 下载按钮仅 ollama 显示
        self._pull_btn.setVisible(provider == "ollama")
        self._pull_progress.hide()

    def _on_pull_clicked(self) -> None:
        """点击下载推荐模型: 后台线程跑 pull, QTimer 轮询进度更新 UI。"""
        from PySide6.QtCore import QTimer

        from silo.llm.models import pick_best_ollama_model
        from silo.llm.ollama_pull import pull_model_async

        host = self._host_edit.text().strip() or "http://localhost:11434"
        best = pick_best_ollama_model(host)
        if best is None:
            QMessageBox.information(self, tr("无推荐"), tr("无法确定推荐模型。"))
            return
        model_id = best.id
        self._pull_btn.setEnabled(False)
        self._pull_btn.setText(tr("⏳ 下载中..."))
        self._pull_progress.setText(
            tr("正在下载 {name} ({params})...").format(name=best.name, params=best.params)
        )
        self._pull_progress.show()

        # 共享状态 (下载线程写, QTimer 读)
        state = {"completed": 0, "total": 0, "done": False, "ok": False}

        def _on_progress(completed: int, total: int) -> None:
            state["completed"] = completed
            state["total"] = total

        def _on_done(ok: bool, error: str) -> None:
            state["done"] = True
            state["ok"] = ok
            state["error"] = error

        pull_model_async(host, model_id, on_progress=_on_progress, on_done=_on_done)

        def _poll() -> None:
            if not state["done"]:
                c, t = state["completed"], state["total"]
                if t > 0:
                    pct = c * 100 // t
                    mb = c // 1_000_000
                    total_mb = t // 1_000_000
                    self._pull_progress.setText(
                        tr("下载中 {pct}% ({mb}/{total_mb} MB)").format(
                            pct=pct, mb=mb, total_mb=total_mb
                        )
                    )
                return
            # 完成
            timer.stop()
            self._pull_btn.setEnabled(True)
            self._pull_btn.setText(tr("⬇ 下载推荐模型"))
            if state["ok"]:
                self._pull_progress.setText(tr("✓ {model} 下载完成").format(model=model_id))
                self._on_llm_provider_changed(self._provider_combo.currentText())  # 刷新已装列表
            else:
                self._pull_progress.setText(
                    tr("✗ 下载失败: {error}").format(
                        error=state.get("error", tr("未知错误"))
                    )
                )

        timer = QTimer(self)
        timer.timeout.connect(_poll)
        timer.start(500)  # 每 0.5s 刷新进度

    def _build_datasources_tab(self, settings: SiloSettings) -> QWidget:
        """G6: 数据源页现在可增删 (原只读, 必须重启跑 init 或手编 TOML)。"""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        group = QGroupBox(tr("已配置数据源"))
        gl = QVBoxLayout(group)

        # G6: 用 QListWidget 展示, 支持选中后删除
        from PySide6.QtWidgets import QListWidget

        self._ds_list = QListWidget()
        self._ds_entries: list[dict] = [e.model_dump() for e in settings.datasources]
        self._refresh_ds_list()
        gl.addWidget(self._ds_list)

        # 增删按钮行
        btn_row = QHBoxLayout()
        self._ds_add_wechat = QPushButton(tr("+ 微信"))
        self._ds_add_manual = QPushButton(tr("+ 手动导入"))
        self._ds_remove = QPushButton(tr("− 删除选中"))
        self._ds_remove.clicked.connect(self._on_remove_datasource)
        self._ds_add_wechat.clicked.connect(lambda: self._on_add_datasource("wechat"))
        self._ds_add_manual.clicked.connect(lambda: self._on_add_datasource("manual"))
        btn_row.addWidget(self._ds_add_wechat)
        btn_row.addWidget(self._ds_add_manual)
        btn_row.addStretch()
        btn_row.addWidget(self._ds_remove)
        gl.addLayout(btn_row)

        layout.addWidget(group)

        hint = QLabel(
            tr("💡 添加微信后建议运行 `silo setup` 自动提取密钥; ")
            + tr("手动导入支持 .json/.csv/.txt (GBK/UTF-8 自动识别)。")
        )
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {_current_accent_info()}; padding: 4px;")
        layout.addWidget(hint)
        layout.addStretch()
        return tab

    def _refresh_ds_list(self) -> None:
        """刷新数据源列表显示。"""
        self._ds_list.clear()
        for e in self._ds_entries:
            status = "✓" if e.get("enabled", True) else "✗"
            item = QListWidgetItem(
                f"{status} {e['backend']}: {e.get('display_name') or tr('(未命名)')}"
            )
            self._ds_list.addItem(item)

    def _on_add_datasource(self, backend: str) -> None:
        """G6: 添加数据源。"""
        if backend == "wechat":
            self._ds_entries.append(
                {"backend": "wechat", "enabled": True, "display_name": tr("微信")}
            )
        else:
            # 手动: 弹文件选择器
            from PySide6.QtWidgets import QFileDialog

            path, _ = QFileDialog.getExistingDirectory(self, tr("选择导入文件所在目录")), None
            if path:
                self._ds_entries.append(
                    {
                        "backend": "manual",
                        "enabled": True,
                        "display_name": tr("手动导入"),
                        "import_dir": path,
                    }
                )
        self._refresh_ds_list()

    def _on_remove_datasource(self) -> None:
        """G6: 删除选中的数据源。"""
        row = self._ds_list.currentRow()
        if 0 <= row < len(self._ds_entries):
            del self._ds_entries[row]
            self._refresh_ds_list()

    def _build_companion_tab(self, settings: SiloSettings) -> QWidget:
        """微信联动设置 (F2 新增)。"""
        tab = QWidget()
        form = QFormLayout(tab)

        comp = settings.wechat_companion

        self._comp_launch_wechat = QCheckBox(tr("启动 Silo 时自动拉起微信"))
        self._comp_launch_wechat.setChecked(comp.launch_wechat_with_silo)
        form.addRow(self._comp_launch_wechat)

        self._comp_follow_wechat = QCheckBox(tr("微信启动时自动拉起 Silo (需开机自启)"))
        self._comp_follow_wechat.setChecked(comp.launch_silo_with_wechat)
        form.addRow(self._comp_follow_wechat)

        self._comp_quit_with_wechat = QCheckBox(tr("微信退出时同步退出 Silo"))
        self._comp_quit_with_wechat.setChecked(comp.quit_silo_when_wechat_exits)
        form.addRow(self._comp_quit_with_wechat)

        self._comp_close_wechat = QCheckBox(tr("退出 Silo 时同步关闭微信"))
        self._comp_close_wechat.setChecked(comp.close_wechat_with_silo)
        self._comp_close_wechat.setToolTip(tr("默认关闭, 避免误关正在使用的微信。"))
        form.addRow(self._comp_close_wechat)

        self._comp_wechat_exe = QLineEdit()
        self._comp_wechat_exe.setPlaceholderText(tr("(留空自动发现)"))
        form.addRow(tr("微信路径:"), self._comp_wechat_exe)

        hint = QLabel(tr("💡 联动让你的微信和 Silo 总是一起出现: 点开任意一个, 另一个自动跟上。"))
        hint.setWordWrap(True)
        hint.setStyleSheet(f"color: {_current_accent_info()}; padding: 8px;")
        form.addRow(hint)
        return tab

    def _build_privacy_tab(self, settings: SiloSettings) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)

        self._cloud_confirm_check = QCheckBox(tr("我已了解云端 LLM 会发送消息到外部服务器"))
        form.addRow(self._cloud_confirm_check)

        # F4: PII 开关现在真正可配置并持久化 (修复 v2 装饰控件 bug)
        self._pii_check = QCheckBox(tr("启用 PII 脱敏 (手机/邮箱/身份证等, 仅云端生效)"))
        self._pii_check.setChecked(True)
        form.addRow(self._pii_check)

        # F4: Token/成本预算现在真正持久化 (修复 v2 装饰控件 bug)
        budget_group = QGroupBox(tr("Token / 成本预算 (防超支)"))
        bl = QFormLayout(budget_group)
        self._budget_tokens_spin = QSpinBox()
        self._budget_tokens_spin.setRange(10000, 10000000)
        self._budget_tokens_spin.setSingleStep(50000)
        self._budget_tokens_spin.setSuffix(tr(" tokens/天"))
        bl.addRow(tr("Token 上限:"), self._budget_tokens_spin)

        self._budget_cost_spin = QSpinBox()
        self._budget_cost_spin.setRange(0, 1000)
        self._budget_cost_spin.setSuffix(tr(" 元/天"))
        bl.addRow(tr("成本上限:"), self._budget_cost_spin)
        form.addRow(budget_group)

        return tab

    def _build_about_tab(self, settings: SiloSettings) -> QWidget:
        """Phase 4 Task 21: 关于 + 检查更新 Tab。"""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setSpacing(12)

        try:
            from silo import __version__

            version = __version__
        except Exception:
            version = tr("未知")

        # 应用信息
        info = QLabel(
            tr("<h3>思路 Silo</h3>")
            + tr("<p>版本: <b>{version}</b></p>").format(version=version)
            + tr("<p>本地优先的智能事务助手</p>")
            + tr("<p style='color: gray;'>本地 LLM 从你的聊天源增量提取待办、文件与会话摘要</p>")
        )
        info.setTextFormat(_Qt.TextFormat.RichText)
        info.setWordWrap(True)
        layout.addWidget(info)

        # 检查更新按钮
        from PySide6.QtWidgets import QPushButton

        self._check_update_btn = QPushButton(tr("🔄 检查更新"))
        self._check_update_btn.setObjectName("primary")
        self._check_update_btn.setCursor(_Qt.CursorShape.PointingHandCursor)
        self._check_update_btn.clicked.connect(self._on_check_update_clicked)
        layout.addWidget(self._check_update_btn)

        self._update_status_label = QLabel("")
        self._update_status_label.setWordWrap(True)
        self._update_status_label.setStyleSheet("color: gray; padding: 4px;")
        layout.addWidget(self._update_status_label)

        # 链接
        links = QLabel(
            tr("<a href='https://github.com/yry1816186-pixel/Silo'>🏠 项目主页</a> · ")
            + tr("<a href='https://github.com/yry1816186-pixel/Silo/releases'>📦 下载</a> · ")
            + tr("<a href='https://github.com/yry1816186-pixel/Silo/issues'>🐛 反馈</a>")
        )
        links.setTextFormat(_Qt.TextFormat.RichText)
        links.setOpenExternalLinks(True)
        layout.addWidget(links)

        layout.addStretch()
        return tab

    def _on_check_update_clicked(self) -> None:
        """Phase 4 Task 21.2: 检查更新 (调用 updater, 显示结果)。"""
        self._check_update_btn.setEnabled(False)
        self._update_status_label.setText(tr("正在检查更新..."))
        self._update_status_label.setStyleSheet("color: gray;")

        try:
            from silo import __version__
            from silo.platform.updater import check_for_updates

            result = check_for_updates(current_version=__version__)
            if result.error:
                self._update_status_label.setText(
                    tr("✗ 检查失败: {error}").format(error=result.error)
                )
                self._update_status_label.setStyleSheet(f"color: {_current_accent_warning()};")
            elif result.available and result.latest is not None:
                info = result.latest
                self._update_status_label.setText(
                    tr("✓ 发现新版本: {version}\n  发布时间: {released_at}\n  更新说明: {notes}").format(
                        version=info.version,
                        released_at=info.released_at,
                        notes=info.notes[:200],
                    )
                )
                self._update_status_label.setStyleSheet(f"color: {_current_accent_info()};")
                # 提示用户去 Releases 下载 (apply_update 需要单独的下载对话框)
                from PySide6.QtWidgets import QMessageBox

                ret = QMessageBox.information(
                    self,
                    tr("发现新版本"),
                    tr("新版本 {version} 已发布。\n是否前往下载页?").format(version=info.version),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if ret == QMessageBox.StandardButton.Yes:
                    from PySide6.QtCore import QUrl
                    from PySide6.QtGui import QDesktopServices

                    QDesktopServices.openUrl(
                        QUrl("https://github.com/yry1816186-pixel/Silo/releases")
                    )
            else:
                self._update_status_label.setText(tr("✓ 已是最新版本"))
                self._update_status_label.setStyleSheet("color: green;")
        except ImportError:
            self._update_status_label.setText(
                tr("⚠ 更新器不可用, 请手动前往 Releases 检查")
            )
            self._update_status_label.setStyleSheet(f"color: {_current_accent_warning()};")
        except Exception as e:
            self._update_status_label.setText(tr("✗ 检查异常: {error}").format(error=e))
            self._update_status_label.setStyleSheet(f"color: {_current_accent_warning()};")
        finally:
            self._check_update_btn.setEnabled(True)

    # ---- 填充与提取 ----

    def _populate(self, s: SiloSettings) -> None:
        self._lang_combo.setCurrentText(s.language)
        self._theme_combo.setCurrentText(s.ui.theme.value)
        # Phase 3: 密度回填 (兼容旧 config 无 density 字段)
        self._density_combo.setCurrentText(getattr(s.ui, "density", "comfortable"))
        self._minimize_check.setChecked(s.ui.start_minimized)
        self._refresh_spin.setValue(s.scheduler.refresh_interval_minutes)
        self._lookback_spin.setValue(s.scheduler.initial_lookback_minutes)

        self._provider_combo.setCurrentText(s.llm.provider.value)
        self._host_edit.setText(s.llm.host)
        self._apikey_edit.setText(s.llm.api_key)
        # 模型: 先触发 provider 联动填充, 再设当前值
        self._on_llm_provider_changed(s.llm.provider.value)
        # 尝试匹配已保存的 model 到下拉项的 userData
        saved_model = s.llm.model
        matched = False
        for i in range(self._model_combo.count()):
            if self._model_combo.itemData(i) == saved_model:
                self._model_combo.setCurrentIndex(i)
                matched = True
                break
        if not matched:
            self._model_combo.setEditText(saved_model)

        self._cloud_confirm_check.setChecked(s.llm.cloud_confirmed)
        # F4: PII / 预算回填
        self._pii_check.setChecked(getattr(s.llm, "pii_redaction", True))
        self._budget_tokens_spin.setValue(getattr(s.llm, "daily_token_limit", 2_000_000))
        self._budget_cost_spin.setValue(int(getattr(s.llm, "daily_cost_limit_yuan", 10.0)))

        # F2: 微信联动回填
        comp = s.wechat_companion
        self._comp_launch_wechat.setChecked(comp.launch_wechat_with_silo)
        self._comp_follow_wechat.setChecked(comp.launch_silo_with_wechat)
        self._comp_quit_with_wechat.setChecked(comp.quit_silo_when_wechat_exits)
        self._comp_close_wechat.setChecked(comp.close_wechat_with_silo)
        self._comp_wechat_exe.setText(comp.wechat_exe_path)

        # F6: 免打扰时段回填
        self._quiet_hours_edit.setText(s.ui.quiet_hours)
        self._quiet_urgent_check.setChecked(s.ui.quiet_hours_allow_urgent)

    def _on_accept(self) -> None:
        """确定按钮: 构造新 settings, 校验通过则接受。"""
        try:
            new_settings = self._build_settings()
        except Exception as e:
            QMessageBox.critical(
                self, tr("配置错误"), tr("配置校验失败: {error}").format(error=e)
            )
            return
        self._result = new_settings
        self.accept()

    def _build_settings(self) -> SiloSettings:
        """从 UI 字段构造新的 :class:`SiloSettings`。"""
        from silo.core.config import (
            LLMProvider,
            SiloSettings,
            ThemeName,
        )

        data = self._original.model_dump()
        data["language"] = self._lang_combo.currentText()
        data["ui"]["theme"] = ThemeName(self._theme_combo.currentText())
        # Phase 3: 密度持久化
        data["ui"]["density"] = self._density_combo.currentText()
        data["ui"]["start_minimized"] = self._minimize_check.isChecked()
        data["scheduler"]["refresh_interval_minutes"] = self._refresh_spin.value()
        data["scheduler"]["initial_lookback_minutes"] = self._lookback_spin.value()

        # F6: 免打扰时段持久化
        data["ui"]["quiet_hours"] = self._quiet_hours_edit.text().strip()
        data["ui"]["quiet_hours_allow_urgent"] = self._quiet_urgent_check.isChecked()

        # G6: 数据源从可编辑列表读取 (而非原 settings)
        if hasattr(self, "_ds_entries"):
            data["datasources"] = self._ds_entries

        data["llm"]["provider"] = LLMProvider(self._provider_combo.currentText())
        # 模型: 优先取下拉的 userData (模型ID), 否则用文本
        model_idx = self._model_combo.currentIndex()
        model_id = self._model_combo.itemData(model_idx) if model_idx >= 0 else None
        data["llm"]["model"] = model_id or self._model_combo.currentText().strip()
        data["llm"]["host"] = self._host_edit.text().strip()
        data["llm"]["api_key"] = self._apikey_edit.text().strip()
        data["llm"]["temperature"] = self._temp_spin.value() / 100.0
        data["llm"]["cloud_confirmed"] = self._cloud_confirm_check.isChecked()
        # F4: PII / 预算持久化 (修复 v2 装饰控件 bug)
        data["llm"]["pii_redaction"] = self._pii_check.isChecked()
        data["llm"]["daily_token_limit"] = self._budget_tokens_spin.value()
        data["llm"]["daily_cost_limit_yuan"] = float(self._budget_cost_spin.value())

        # F2: 微信联动持久化
        data["wechat_companion"]["launch_wechat_with_silo"] = self._comp_launch_wechat.isChecked()
        data["wechat_companion"]["launch_silo_with_wechat"] = self._comp_follow_wechat.isChecked()
        data["wechat_companion"]["quit_silo_when_wechat_exits"] = (
            self._comp_quit_with_wechat.isChecked()
        )
        data["wechat_companion"]["close_wechat_with_silo"] = self._comp_close_wechat.isChecked()
        data["wechat_companion"]["wechat_exe_path"] = self._comp_wechat_exe.text().strip()

        return SiloSettings(**data)

    def get_settings(self) -> SiloSettings | None:
        """获取用户保存的新配置 (取消则 None)。"""
        return self._result


__all__ = ["SettingsDialog"]
