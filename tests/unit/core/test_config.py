"""``silo.core.config`` 测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.core.config import (
    AnalysisConfig,
    LLMConfig,
    LLMProvider,
    SchedulerConfig,
    SiloSettings,
    ThemeName,
    UIConfig,
    iter_flat,
    load_settings,
    save_settings,
)


@pytest.mark.unit
def test_default_settings() -> None:
    """默认配置能构造, 各子配置齐全。"""
    s = SiloSettings()
    assert s.app_name == "思路 Silo"
    assert isinstance(s.llm, LLMConfig)
    assert isinstance(s.scheduler, SchedulerConfig)
    assert isinstance(s.ui, UIConfig)
    assert isinstance(s.analysis, AnalysisConfig)
    assert s.llm.provider == LLMProvider.NONE
    assert s.llm.is_local is True
    assert s.llm.is_cloud is False


@pytest.mark.unit
def test_llm_provider_local_cloud() -> None:
    """LLM provider 的 is_local/is_cloud 分类正确。"""
    assert LLMConfig(provider=LLMProvider.OLLAMA).is_local is True
    assert LLMConfig(provider=LLMProvider.LMSTUDIO).is_local is True
    assert LLMConfig(provider=LLMProvider.DEEPSEEK).is_cloud is True
    assert LLMConfig(provider=LLMProvider.QWEN).is_cloud is True
    assert LLMConfig(provider=LLMProvider.GLM).is_cloud is True
    assert LLMConfig(provider=LLMProvider.MOONSHOT).is_cloud is True


@pytest.mark.unit
def test_scheduler_lookback_validation() -> None:
    """fetch_lookback < refresh_interval 应抛错。"""
    with pytest.raises(ValueError, match="fetch_lookback_minutes"):
        SchedulerConfig(refresh_interval_minutes=60, fetch_lookback_minutes=30)


@pytest.mark.unit
def test_ui_corner_validation() -> None:
    """UI pin_to_corner 必须是有效值。"""
    UIConfig(pin_to_corner="bottom-right")  # 合法
    with pytest.raises(ValueError, match="pin_to_corner"):
        UIConfig(pin_to_corner="middle")


@pytest.mark.unit
def test_theme_enum() -> None:
    """ThemeName 枚举值齐全。"""
    assert {t.value for t in ThemeName} == {
        "dark",
        "light",
        "midnight",
        "solarized",
        "nord",
        "high_contrast",
        "system",
    }


@pytest.mark.unit
def test_load_save_roundtrip(tmp_path: Path) -> None:
    """保存再加载, 关键字段不丢。"""
    cfg_path = tmp_path / "config.toml"
    s1 = SiloSettings(
        app_name="测试",
        llm=LLMConfig(provider=LLMProvider.OLLAMA, model="test-model"),
        scheduler=SchedulerConfig(refresh_interval_minutes=30, fetch_lookback_minutes=35),
        ui=UIConfig(theme=ThemeName.LIGHT),
    )
    save_settings(s1, cfg_path)
    assert cfg_path.exists()

    s2 = load_settings(cfg_path)
    assert s2.app_name == "测试"
    assert s2.llm.provider == LLMProvider.OLLAMA
    assert s2.llm.model == "test-model"
    assert s2.scheduler.refresh_interval_minutes == 30
    assert s2.ui.theme == ThemeName.LIGHT


@pytest.mark.unit
def test_load_nonexistent_returns_defaults(tmp_path: Path) -> None:
    """加载不存在的配置文件返回默认值。"""
    s = load_settings(tmp_path / "nonexistent.toml")
    assert s.app_name == "思路 Silo"
    assert s.llm.provider == LLMProvider.NONE


@pytest.mark.unit
def test_overrides_win(tmp_path: Path) -> None:
    """overrides 覆盖文件值。"""
    cfg_path = tmp_path / "c.toml"
    save_settings(SiloSettings(app_name="文件值"), cfg_path)
    s = load_settings(cfg_path, overrides={"app_name": "覆盖值"})
    assert s.app_name == "覆盖值"


@pytest.mark.unit
def test_validate_runtime_cloud_warnings() -> None:
    """云端 provider 缺 api_key 时 validate_runtime 返回警告。"""
    s = SiloSettings(
        llm=LLMConfig(provider=LLMProvider.DEEPSEEK, api_key="", cloud_confirmed=False),
        datasources=[],
    )
    warns = s.validate_runtime()
    # 应该有 3 个警告: 缺 api_key / 未确认 / 无数据源
    assert len(warns) >= 2
    assert any("api_key" in w for w in warns)
    assert any("数据源" in w for w in warns)


@pytest.mark.unit
def test_validate_runtime_no_warnings() -> None:
    """配置完整时 validate_runtime 无警告。"""
    from silo.core.config import DataSourceEntry

    s = SiloSettings(
        llm=LLMConfig(provider=LLMProvider.OLLAMA),
        datasources=[DataSourceEntry(backend="manual", enabled=True)],
    )
    warns = s.validate_runtime()
    # 本地 provider 不警告 api_key; 有数据源不警告无数据源
    assert all("api_key" not in w for w in warns)
    assert all("数据源" not in w for w in warns)


@pytest.mark.unit
def test_iter_flat() -> None:
    """iter_flat 能扁平化配置。"""
    s = SiloSettings()
    flat = dict(iter_flat(s))
    assert "llm.provider" in flat
    assert flat["llm.provider"] == "none"
    assert "app_name" in flat


@pytest.mark.unit
def test_env_var_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """环境变量 SILO_<KEY> 能覆盖配置。"""
    monkeypatch.setenv("SILO_APP_NAME", "环境变量值")
    s = SiloSettings()
    assert s.app_name == "环境变量值"
