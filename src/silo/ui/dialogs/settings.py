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

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from silo.core.config import SiloSettings

log = logging.getLogger(__name__)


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
        self.setWindowTitle("设置 — 思路 Silo")
        self.setMinimumSize(520, 480)
        self._build_ui(settings)
        self._populate(settings)

    def _build_ui(self, settings: SiloSettings) -> None:
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        tabs.addTab(self._build_general_tab(settings), "通用")
        tabs.addTab(self._build_llm_tab(settings), "LLM")
        tabs.addTab(self._build_datasources_tab(settings), "数据源")
        tabs.addTab(self._build_companion_tab(settings), "微信联动")
        tabs.addTab(self._build_privacy_tab(settings), "隐私")
        layout.addWidget(tabs)

        # 确定/取消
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
        form.addRow("语言:", self._lang_combo)

        self._theme_combo = QComboBox()
        self._theme_combo.addItems(["dark", "light", "midnight", "system"])
        form.addRow("主题:", self._theme_combo)

        self._minimize_check = QCheckBox("启动时最小化到托盘")
        form.addRow(self._minimize_check)

        self._refresh_spin = QSpinBox()
        self._refresh_spin.setRange(5, 1440)
        self._refresh_spin.setSuffix(" 分钟")
        form.addRow("刷新间隔:", self._refresh_spin)

        self._lookback_spin = QSpinBox()
        self._lookback_spin.setRange(10, 10080)
        self._lookback_spin.setSuffix(" 分钟")
        form.addRow("首次回看时长:", self._lookback_spin)

        # F6: 免打扰时段
        self._quiet_hours_edit = QLineEdit()
        self._quiet_hours_edit.setPlaceholderText("如 23:00-07:00 (留空=关闭)")
        form.addRow("免打扰时段:", self._quiet_hours_edit)

        self._quiet_urgent_check = QCheckBox("免打扰时段内, 紧急待办仍提醒")
        form.addRow(self._quiet_urgent_check)

        return tab

    def _build_llm_tab(self, settings: SiloSettings) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)

        self._provider_combo = QComboBox()
        from silo.llm.provider import available_providers

        for p in list(available_providers()):
            self._provider_combo.addItem(p.value)
        # 加上 "none" 选项
        self._provider_combo.insertItem(0, "none")
        form.addRow("Provider:", self._provider_combo)

        self._model_edit = QLineEdit()
        form.addRow("模型:", self._model_edit)

        self._host_edit = QLineEdit()
        form.addRow("Host (本地):", self._host_edit)

        self._apikey_edit = QLineEdit()
        self._apikey_edit.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("API Key (云端):", self._apikey_edit)

        self._temp_spin = QSpinBox()
        self._temp_spin.setRange(0, 200)
        self._temp_spin.setSingleStep(5)
        self._temp_spin.setValue(int(settings.llm.temperature * 100))
        self._temp_spin.setSuffix(" %")
        form.addRow("Temperature:", self._temp_spin)

        hint = QLabel("⚠️ 云端 provider 启用后, 消息内容将离开本机 (会自动 PII 脱敏)")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #E67E22; padding: 8px;")
        form.addRow(hint)

        return tab

    def _build_datasources_tab(self, settings: SiloSettings) -> QWidget:
        """G6: 数据源页现在可增删 (原只读, 必须重启跑 init 或手编 TOML)。"""
        tab = QWidget()
        layout = QVBoxLayout(tab)

        group = QGroupBox("已配置数据源")
        gl = QVBoxLayout(group)

        # G6: 用 QListWidget 展示, 支持选中后删除
        from PySide6.QtWidgets import QListWidget, QListWidgetItem

        self._ds_list = QListWidget()
        self._ds_entries: list[dict] = [
            e.model_dump() for e in settings.datasources
        ]
        self._refresh_ds_list()
        gl.addWidget(self._ds_list)

        # 增删按钮行
        btn_row = QHBoxLayout()
        self._ds_add_wechat = QPushButton("+ 微信")
        self._ds_add_manual = QPushButton("+ 手动导入")
        self._ds_remove = QPushButton("− 删除选中")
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
            "💡 添加微信后建议运行 `silo setup` 自动提取密钥; "
            "手动导入支持 .json/.csv/.txt (GBK/UTF-8 自动识别)。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #5DADE2; padding: 4px;")
        layout.addWidget(hint)
        layout.addStretch()
        return tab

    def _refresh_ds_list(self) -> None:
        """刷新数据源列表显示。"""
        self._ds_list.clear()
        for e in self._ds_entries:
            status = "✓" if e.get("enabled", True) else "✗"
            item = QListWidgetItem(
                f"{status} {e['backend']}: {e.get('display_name') or '(未命名)'}"
            )
            self._ds_list.addItem(item)

    def _on_add_datasource(self, backend: str) -> None:
        """G6: 添加数据源。"""
        if backend == "wechat":
            self._ds_entries.append(
                {"backend": "wechat", "enabled": True, "display_name": "微信"}
            )
        else:
            # 手动: 弹文件选择器
            from PySide6.QtWidgets import QFileDialog

            path, _ = QFileDialog.getExistingDirectory(
                self, "选择导入文件所在目录"
            ), None
            if path:
                self._ds_entries.append(
                    {
                        "backend": "manual",
                        "enabled": True,
                        "display_name": "手动导入",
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

        self._comp_launch_wechat = QCheckBox("启动 Silo 时自动拉起微信")
        self._comp_launch_wechat.setChecked(comp.launch_wechat_with_silo)
        form.addRow(self._comp_launch_wechat)

        self._comp_follow_wechat = QCheckBox("微信启动时自动拉起 Silo (需开机自启)")
        self._comp_follow_wechat.setChecked(comp.launch_silo_with_wechat)
        form.addRow(self._comp_follow_wechat)

        self._comp_quit_with_wechat = QCheckBox("微信退出时同步退出 Silo")
        self._comp_quit_with_wechat.setChecked(comp.quit_silo_when_wechat_exits)
        form.addRow(self._comp_quit_with_wechat)

        self._comp_wechat_exe = QLineEdit()
        self._comp_wechat_exe.setPlaceholderText("(留空自动发现)")
        form.addRow("微信路径:", self._comp_wechat_exe)

        hint = QLabel(
            "💡 联动让你的微信和 Silo 总是一起出现: 点开任意一个, 另一个自动跟上。"
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #5DADE2; padding: 8px;")
        form.addRow(hint)
        return tab

    def _build_privacy_tab(self, settings: SiloSettings) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)

        self._cloud_confirm_check = QCheckBox("我已了解云端 LLM 会发送消息到外部服务器")
        form.addRow(self._cloud_confirm_check)

        # F4: PII 开关现在真正可配置并持久化 (修复 v2 装饰控件 bug)
        self._pii_check = QCheckBox("启用 PII 脱敏 (手机/邮箱/身份证等, 仅云端生效)")
        self._pii_check.setChecked(True)
        form.addRow(self._pii_check)

        # F4: Token/成本预算现在真正持久化 (修复 v2 装饰控件 bug)
        budget_group = QGroupBox("Token / 成本预算 (防超支)")
        bl = QFormLayout(budget_group)
        self._budget_tokens_spin = QSpinBox()
        self._budget_tokens_spin.setRange(10000, 10000000)
        self._budget_tokens_spin.setSingleStep(50000)
        self._budget_tokens_spin.setSuffix(" tokens/天")
        bl.addRow("Token 上限:", self._budget_tokens_spin)

        self._budget_cost_spin = QSpinBox()
        self._budget_cost_spin.setRange(0, 1000)
        self._budget_cost_spin.setSuffix(" 元/天")
        bl.addRow("成本上限:", self._budget_cost_spin)
        form.addRow(budget_group)

        return tab

    # ---- 填充与提取 ----

    def _populate(self, s: SiloSettings) -> None:
        self._lang_combo.setCurrentText(s.language)
        self._theme_combo.setCurrentText(s.ui.theme.value)
        self._minimize_check.setChecked(s.ui.start_minimized)
        self._refresh_spin.setValue(s.scheduler.refresh_interval_minutes)
        self._lookback_spin.setValue(s.scheduler.initial_lookback_minutes)

        self._provider_combo.setCurrentText(s.llm.provider.value)
        self._model_edit.setText(s.llm.model)
        self._host_edit.setText(s.llm.host)
        self._apikey_edit.setText(s.llm.api_key)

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
        self._comp_wechat_exe.setText(comp.wechat_exe_path)

        # F6: 免打扰时段回填
        self._quiet_hours_edit.setText(s.ui.quiet_hours)
        self._quiet_urgent_check.setChecked(s.ui.quiet_hours_allow_urgent)

    def _on_accept(self) -> None:
        """确定按钮: 构造新 settings, 校验通过则接受。"""
        try:
            new_settings = self._build_settings()
        except Exception as e:
            QMessageBox.critical(self, "配置错误", f"配置校验失败: {e}")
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
        data["llm"]["model"] = self._model_edit.text().strip()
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
        data["wechat_companion"]["wechat_exe_path"] = self._comp_wechat_exe.text().strip()

        return SiloSettings(**data)

    def get_settings(self) -> SiloSettings | None:
        """获取用户保存的新配置 (取消则 None)。"""
        return self._result


__all__ = ["SettingsDialog"]
