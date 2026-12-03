"""``silo.core.config.load_settings_with_recovery`` 测试。

覆盖:
- 正常情况: 配置文件有效 → 返回文件中的配置
- 配置损坏: TOML 语法错误 / Schema 验证失败 → 备份 + 重建默认
- 不抛异常: 任何情况下都返回有效 :class:`SiloSettings`
- CONFIG_RECOVERED 事件触发
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from silo.core.config import (
    LLMConfig,
    LLMProvider,
    SiloSettings,
    ThemeName,
    UIConfig,
    load_settings,
    load_settings_with_recovery,
    save_settings,
)


@pytest.mark.unit
def test_recovery_normal_valid_config(tmp_path: Path) -> None:
    """正常情况: 配置文件有效 → 返回文件中的配置 (与 load_settings 等价)。"""
    cfg_path = tmp_path / "config.toml"
    s1 = SiloSettings(
        app_name="测试应用",
        llm=LLMConfig(provider=LLMProvider.OLLAMA, model="test-model"),
        ui=UIConfig(theme=ThemeName.LIGHT),
    )
    save_settings(s1, cfg_path)
    assert cfg_path.exists()

    s2 = load_settings_with_recovery(cfg_path)
    assert s2.app_name == "测试应用"
    assert s2.llm.provider == LLMProvider.OLLAMA
    assert s2.llm.model == "test-model"
    assert s2.ui.theme == ThemeName.LIGHT


@pytest.mark.unit
def test_recovery_nonexistent_file(tmp_path: Path) -> None:
    """配置文件不存在 → 返回默认配置 (不抛异常)。"""
    cfg_path = tmp_path / "nonexistent.toml"
    s = load_settings_with_recovery(cfg_path)
    assert isinstance(s, SiloSettings)
    assert s.app_name == "思路 Silo"
    assert s.llm.provider == LLMProvider.NONE


@pytest.mark.unit
def test_recovery_corrupt_toml_syntax(tmp_path: Path) -> None:
    """TOML 语法错误 → 备份 + 重建默认, 不抛异常。"""
    cfg_path = tmp_path / "config.toml"
    # 写入损坏的 TOML (语法错误: 不闭合的字符串)
    cfg_path.write_text('app_name = "未闭合字符串\n[llm\nprovider = "ollama"', encoding="utf-8")
    assert cfg_path.exists()

    s = load_settings_with_recovery(cfg_path)
    # 应返回默认配置
    assert isinstance(s, SiloSettings)
    assert s.app_name == "思路 Silo"
    assert s.llm.provider == LLMProvider.NONE

    # 应已备份原文件
    backups = list(tmp_path.glob("config.toml.corrupt.*.bak"))
    assert len(backups) == 1
    # 备份内容应与原损坏文件一致
    assert backups[0].read_text(encoding="utf-8") == cfg_path.read_text(encoding="utf-8")


@pytest.mark.unit
def test_recovery_schema_validation_failure(tmp_path: Path) -> None:
    """Schema 验证失败 (字段类型错误) → 备份 + 重建默认。"""
    cfg_path = tmp_path / "config.toml"
    # 写入语法合法但 schema 非法的 TOML
    # single_instance_port 超出范围 (ge=1024, le=65535)
    cfg_path.write_text(
        'app_name = "测试"\nsingle_instance_port = 80\n',
        encoding="utf-8",
    )
    assert cfg_path.exists()

    s = load_settings_with_recovery(cfg_path)
    assert isinstance(s, SiloSettings)
    # 应返回默认配置 (默认端口 53170, 不是 80)
    assert s.single_instance_port == 53170

    # 应已备份
    backups = list(tmp_path.glob("config.toml.corrupt.*.bak"))
    assert len(backups) == 1


@pytest.mark.unit
def test_recovery_returns_default_settings(tmp_path: Path) -> None:
    """损坏时返回的默认配置与 SiloSettings() 等价。"""
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("invalid toml [[[\n", encoding="utf-8")

    s = load_settings_with_recovery(cfg_path)
    default = SiloSettings()
    assert s.app_name == default.app_name
    assert s.llm.provider == default.llm.provider
    assert s.ui.theme == default.ui.theme
    assert s.scheduler.refresh_interval_minutes == default.scheduler.refresh_interval_minutes


@pytest.mark.unit
def test_recovery_does_not_raise(tmp_path: Path) -> None:
    """任何情况下都不抛异常 (即使备份失败)。"""
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("invalid toml [[[\n", encoding="utf-8")

    # 即使备份目录不可写 (mock 失败), 也不应抛异常
    with patch("pathlib.Path.write_bytes", side_effect=OSError("disk full")):
        s = load_settings_with_recovery(cfg_path)
    assert isinstance(s, SiloSettings)


@pytest.mark.unit
def test_recovery_publishes_event(tmp_path: Path) -> None:
    """损坏时应触发 CONFIG_RECOVERED 事件。"""
    from silo.core.events import EventType, reset_event_bus

    bus = reset_event_bus()
    received: list[dict[str, object]] = []

    def _handler(**payload: object) -> None:
        received.append(payload)

    bus.subscribe(EventType.CONFIG_RECOVERED, _handler)

    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("invalid toml [[[\n", encoding="utf-8")

    load_settings_with_recovery(cfg_path)

    assert len(received) == 1
    assert str(cfg_path) == str(received[0]["path"])
    assert "error" in received[0]


@pytest.mark.unit
def test_recovery_with_overrides(tmp_path: Path) -> None:
    """overrides 在正常情况下生效 (透传给 load_settings)。"""
    cfg_path = tmp_path / "config.toml"
    save_settings(SiloSettings(app_name="文件值"), cfg_path)

    s = load_settings_with_recovery(cfg_path, overrides={"app_name": "覆盖值"})
    assert s.app_name == "覆盖值"


@pytest.mark.unit
def test_recovery_with_overrides_on_corrupt(tmp_path: Path) -> None:
    """损坏时, overrides 仍应作用于重建的默认配置。"""
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("invalid toml [[[\n", encoding="utf-8")

    s = load_settings_with_recovery(cfg_path, overrides={"app_name": "自定义"})
    assert s.app_name == "自定义"
    # 其他字段保持默认
    assert s.llm.provider == LLMProvider.NONE


@pytest.mark.unit
def test_recovery_backup_filename_format(tmp_path: Path) -> None:
    """备份文件名格式: config.toml.corrupt.{timestamp}.bak。"""
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("invalid [[[\n", encoding="utf-8")

    load_settings_with_recovery(cfg_path)

    backups = list(tmp_path.glob("config.toml.corrupt.*.bak"))
    assert len(backups) == 1
    # 文件名应包含时间戳 (YYYYMMDD_HHMMSS 格式, 15 字符)
    name = backups[0].name
    # config.toml.corrupt.20260622_143015.bak
    parts = name.split(".")
    # ["config", "toml", "corrupt", "20260622_143015", "bak"]
    assert parts[0] == "config"
    assert parts[1] == "toml"
    assert parts[2] == "corrupt"
    assert parts[4] == "bak"
    # 时间戳部分应为数字+下划线
    timestamp = parts[3]
    assert "_" in timestamp
    date_part, time_part = timestamp.split("_", 1)
    assert date_part.isdigit()
    assert time_part.isdigit()


@pytest.mark.unit
def test_recovery_multiple_corrupt_no_overwrite(tmp_path: Path) -> None:
    """多次损坏不应覆盖已有备份 (加序号后缀)。"""
    cfg_path = tmp_path / "config.toml"

    # 第一次损坏
    cfg_path.write_text("invalid1 [[[\n", encoding="utf-8")
    load_settings_with_recovery(cfg_path)

    # 第二次损坏 (同秒内, 时间戳可能相同)
    cfg_path.write_text("invalid2 [[[\n", encoding="utf-8")
    load_settings_with_recovery(cfg_path)

    backups = list(tmp_path.glob("config.toml.corrupt.*.bak"))
    assert len(backups) == 2
    # 两个备份内容不同 (分别对应两次损坏)
    contents = {b.read_text(encoding="utf-8") for b in backups}
    assert "invalid1 [[[\n" in contents
    assert "invalid2 [[[\n" in contents


@pytest.mark.unit
def test_recovery_preserves_load_settings_behavior(tmp_path: Path) -> None:
    """正常配置下, load_settings_with_recovery 与 load_settings 返回等价结果。"""
    cfg_path = tmp_path / "config.toml"
    save_settings(SiloSettings(app_name="一致测试"), cfg_path)

    s_normal = load_settings(cfg_path)
    s_recovered = load_settings_with_recovery(cfg_path)
    assert s_normal.app_name == s_recovered.app_name == "一致测试"
