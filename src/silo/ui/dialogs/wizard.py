"""首次运行初始化向导 (R4 新增)。

v1 的 ``cmd_init`` 只打印 "[骨架] 初始化向导将在 Phase 5 完善" 就退出,
README 却宣传"首次运行向导会引导你完成配置"。

v2 实现 :class:`OnboardingWizard` (QWizard):
    1. 欢迎 + 隐私声明
    2. 数据源选择 (微信自动发现 / 手动导入 / 跳过)
    3. LLM 配置 (Ollama 检测 / 云端 provider 选择 + 确认)
    4. 完成 → 保存配置
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

if TYPE_CHECKING:
    from silo.core.config import SiloSettings

log = logging.getLogger(__name__)


class _WelcomePage(QWizardPage):
    """欢迎页 + 隐私声明。"""

    def __init__(self) -> None:
        super().__init__()
        self.setTitle("欢迎使用思路 Silo")
        layout = QVBoxLayout(self)
        label = QLabel(
            "思路 Silo 是一个本地优先的智能事务助手。\n\n"
            "🔐 隐私承诺:\n"
            "• 默认全程本地处理, 消息内容不离开你的电脑\n"
            "• 仅在你显式启用云端 LLM 时才会发送 (且会自动脱敏)\n"
            "• 所有数据存储在本地 SQLite, 你随时可导出/删除\n\n"
            "点击下一步开始配置。"
        )
        label.setWordWrap(True)
        layout.addWidget(label)


class _DataSourcePage(QWizardPage):
    """数据源选择页。"""

    def __init__(self) -> None:
        super().__init__()
        self.setTitle("选择数据源")
        self.setSubTitle("Silo 从哪些来源读取消息?")
        layout = QVBoxLayout(self)

        self._wechat_radio = QCheckBox("微信 (自动发现)")
        self._wechat_radio.setChecked(True)
        layout.addWidget(self._wechat_radio)

        # 自动发现按钮
        self._discover_btn = QPushButton("🔍 自动发现微信安装")
        self._discover_btn.clicked.connect(self._discover_wechat)
        layout.addWidget(self._discover_btn)

        self._discover_label = QLabel("")
        self._discover_label.setWordWrap(True)
        self._discover_label.setStyleSheet("color: #888; padding-left: 20px;")
        layout.addWidget(self._discover_label)

        self._manual_radio = QCheckBox("手动导入 (JSON/CSV)")
        layout.addWidget(self._manual_radio)

        self._skip_radio = QCheckBox("稍后配置")
        layout.addWidget(self._skip_radio)

        # 数据源选择结果存在 wizard 的 property 里
        self._wechat_radio.toggled.connect(lambda checked: self.completeChanged.emit())

    def _discover_wechat(self) -> None:
        """点击自动发现微信。"""
        try:
            from silo.datasources.wechat.discovery import discover

            inst = discover()
            if inst.found:
                self._discover_label.setText(f"✓ 发现: {inst.summary}")
                if inst.primary_account:
                    self._discover_label.setText(
                        self._discover_label.text()
                        + f"\n  主账号: {inst.primary_account.wxid} ({inst.primary_account.db_count} 个 db)"
                    )
            else:
                self._discover_label.setText(
                    "✗ 未发现微信安装。请确认微信已安装并登录过至少一次, 或选择手动导入。"
                )
        except Exception as e:
            self._discover_label.setText(f"发现失败: {e}")

    @property
    def use_wechat(self) -> bool:
        return self._wechat_radio.isChecked()

    @property
    def use_manual(self) -> bool:
        return self._manual_radio.isChecked()

    @property
    def use_skip(self) -> bool:
        """用户选择稍后配置 (不添加任何数据源, 仅保存 LLM 设置)。"""
        return self._skip_radio.isChecked()


class _LLMPage(QWizardPage):
    """LLM 配置页。"""

    def __init__(self) -> None:
        super().__init__()
        self.setTitle("配置 AI 模型")
        self.setSubTitle("Silo 用 AI 从消息中提取待办。推荐本地 Ollama (隐私最佳)。")
        layout = QVBoxLayout(self)

        self._provider_combo = QComboBox()

        self._provider_combo.addItem("none (仅规则模式, 无 AI)", "none")
        self._provider_combo.addItem("本地 Ollama (推荐)", "ollama")
        self._provider_combo.addItem("本地 LM Studio", "lmstudio")
        self._provider_combo.addItem("云端 DeepSeek (效果更好)", "deepseek")
        self._provider_combo.addItem("云端 通义千问", "qwen")
        self._provider_combo.setCurrentIndex(1)  # 默认 Ollama
        layout.addWidget(QLabel("选择 AI 模型来源:"))
        layout.addWidget(self._provider_combo)

        # Ollama host
        self._host_edit = QLineEdit("http://localhost:11434")
        layout.addWidget(QLabel("Ollama 服务地址:"))
        layout.addWidget(self._host_edit)

        # 云端字段
        self._apikey_edit = QLineEdit()
        self._apikey_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self._apikey_edit.setPlaceholderText("sk-... (仅云端需要)")
        layout.addWidget(QLabel("API Key (仅云端):"))
        layout.addWidget(self._apikey_edit)

        # 云端确认
        self._cloud_confirm = QCheckBox(
            "我了解启用云端后消息内容会发送到外部服务器 (会自动脱敏手机/邮箱等)"
        )
        layout.addWidget(self._cloud_confirm)

        self._provider_combo.currentTextChanged.connect(self._on_provider_changed)
        self._cloud_confirm.toggled.connect(self.completeChanged.emit)

    def _on_provider_changed(self) -> None:
        """provider 切换时显示/隐藏云端字段。"""
        is_cloud = self._provider_combo.currentData() not in {"none", "ollama", "lmstudio"}
        self._apikey_edit.setVisible(is_cloud)
        self._cloud_confirm.setVisible(is_cloud)

    def isComplete(self) -> bool:  # noqa: N802
        """云端 provider 必须勾选确认。"""
        data = self._provider_combo.currentData()
        if data not in {"none", "ollama", "lmstudio"}:
            return self._cloud_confirm.isChecked()
        return True

    @property
    def provider(self) -> str:
        return str(self._provider_combo.currentData())

    @property
    def host(self) -> str:
        return self._host_edit.text().strip()

    @property
    def api_key(self) -> str:
        return self._apikey_edit.text().strip()

    @property
    def cloud_confirmed(self) -> bool:
        return self._cloud_confirm.isChecked()


class OnboardingWizard(QWizard):
    """首次运行初始化向导。

    用法::

        wizard = OnboardingWizard(parent=window)
        if wizard.exec() == QWizard.DialogCode.Accepted:
            settings = wizard.build_settings(default_settings)
            save_settings(settings)
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("思路 Silo 初始化向导")
        self.setMinimumSize(600, 480)

        self._welcome = _WelcomePage()
        self._datasource = _DataSourcePage()
        self._llm = _LLMPage()
        self.addPage(self._welcome)
        self.addPage(self._datasource)
        self.addPage(self._llm)

    def build_settings(self, base: SiloSettings) -> SiloSettings:
        """根据向导选择构造配置。"""
        from silo.core.config import (
            DataSourceEntry,
            LLMProvider,
            SiloSettings,
        )

        data = base.model_dump()
        data["first_run"] = False

        # LLM
        provider = LLMProvider(self._llm.provider)
        data["llm"]["provider"] = provider
        data["llm"]["host"] = self._llm.host
        data["llm"]["api_key"] = self._llm.api_key
        data["llm"]["cloud_confirmed"] = self._llm.cloud_confirmed

        # 数据源
        # F4: 用户选"稍后配置"时保留原有 datasources 不动 (原代码会把它清空)
        if not self._datasource.use_skip:
            sources: list[dict] = []
            if self._datasource.use_wechat:
                sources.append(
                    DataSourceEntry(
                        backend="wechat", enabled=True, display_name="微信"
                    ).model_dump()
                )
            if self._datasource.use_manual:
                sources.append(
                    DataSourceEntry(
                        backend="manual", enabled=True, display_name="手动导入"
                    ).model_dump()
                )
            if sources:
                data["datasources"] = sources

        return SiloSettings(**data)


__all__ = ["OnboardingWizard"]
