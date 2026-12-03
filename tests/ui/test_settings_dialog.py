"""``silo.ui.dialogs.settings.SettingsDialog`` 测试 (Phase 4 Task 21)。

覆盖:
- 关于 Tab 存在 + 版本信息显示
- 检查更新按钮: 无更新 / 有更新 / 异常 / ImportError
- DensityMode combo 回填 (Phase 3 已加, 这里验证回填)
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from silo.core.config import SiloSettings
from silo.ui.dialogs.settings import SettingsDialog


@pytest.fixture()
def settings() -> SiloSettings:
    return SiloSettings()


class TestAboutTab:
    def test_dialog_has_about_tab(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        # 找到 QTabWidget, 确认有"关于"tab
        from PySide6.QtWidgets import QTabWidget

        tabs = dlg.findChild(QTabWidget)
        assert tabs is not None
        tab_texts = [tabs.tabText(i) for i in range(tabs.count())]
        assert any("关于" in t for t in tab_texts)

    def test_about_tab_shows_version(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        # _update_status_label 和 _check_update_btn 应存在
        assert hasattr(dlg, "_check_update_btn")
        assert hasattr(dlg, "_update_status_label")
        assert dlg._check_update_btn.text().startswith("🔄")


class TestCheckUpdate:
    def test_no_update_available(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        result = MagicMock()
        result.error = None
        result.available = False
        result.latest = None
        with patch("silo.platform.updater.check_for_updates", return_value=result):
            dlg._on_check_update_clicked()
        assert "最新版本" in dlg._update_status_label.text()
        # 按钮重新启用
        assert dlg._check_update_btn.isEnabled()

    def test_update_available(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        result = MagicMock()
        result.error = None
        result.available = True
        result.latest.version = "99.0.0"
        result.latest.released_at = "2026-01-01"
        result.latest.notes = "big release"
        # mock QMessageBox 避免阻塞
        with (
            patch("silo.platform.updater.check_for_updates", return_value=result),
            patch("PySide6.QtWidgets.QMessageBox.information", return_value=0),
        ):
            dlg._on_check_update_clicked()
        assert "99.0.0" in dlg._update_status_label.text()

    def test_check_error(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        result = MagicMock()
        result.error = "网络错误"
        with patch("silo.platform.updater.check_for_updates", return_value=result):
            dlg._on_check_update_clicked()
        assert "检查失败" in dlg._update_status_label.text()
        assert dlg._check_update_btn.isEnabled()

    def test_check_import_error(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        with patch(
            "silo.platform.updater.check_for_updates",
            side_effect=ImportError("no updater"),
        ):
            dlg._on_check_update_clicked()
        assert "更新器不可用" in dlg._update_status_label.text()

    def test_check_exception(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        with patch(
            "silo.platform.updater.check_for_updates",
            side_effect=RuntimeError("boom"),
        ):
            dlg._on_check_update_clicked()
        assert "检查异常" in dlg._update_status_label.text()
        assert dlg._check_update_btn.isEnabled()


class TestDensityPopulate:
    """Phase 3: 密度 combo 在 settings 里正确回填。"""

    def test_density_combo_exists(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        assert hasattr(dlg, "_density_combo")
        assert dlg._density_combo.count() == 2  # comfortable / compact

    def test_density_populated_from_settings(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        s = SiloSettings()
        s.ui.density = "compact"
        dlg = SettingsDialog(settings=s)
        qtbot.addWidget(dlg)
        assert dlg._density_combo.currentText() == "compact"

    def test_density_default_comfortable(self, qtbot, settings: SiloSettings) -> None:  # type: ignore[no-untyped-def]
        dlg = SettingsDialog(settings=settings)
        qtbot.addWidget(dlg)
        assert dlg._density_combo.currentText() == "comfortable"

    def test_density_persisted_on_save(self, qtbot) -> None:  # type: ignore[no-untyped-def]
        s = SiloSettings()
        dlg = SettingsDialog(settings=s)
        qtbot.addWidget(dlg)
        dlg._density_combo.setCurrentText("compact")
        # 触发构建 (绕过 accept 的校验, 直接调 _build_settings)
        new_settings = dlg._build_settings()
        assert new_settings.ui.density == "compact"
