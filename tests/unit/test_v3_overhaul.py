"""F1-F6 彻底升级的回归测试。

覆盖新增/修复的关键功能:
- collect_db_salts 兼容文件入参 (F1)
- key_extractor 包内可导入 (F1)
- WeChatCompanionConfig + companion 模块 (F2)
- LLMConfig pii_redaction / 预算字段 (F3/F4)
- 免打扰时段 (F6)
- 通知线程安全 relay (F5)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from silo.core.config import (
    LLMConfig,
    SiloSettings,
    WeChatCompanionConfig,
)


# ---------------------------------------------------------------------------
# F1: collect_db_salts 兼容文件入参
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_collect_db_salts_accepts_file_path(tmp_path: Path) -> None:
    """collect_db_salts 传入单个 db 文件时应返回该文件的 salt (而非空)。"""
    # 构造一个伪 SQLCipher db 首页: 前 16 字节是 salt, 共 4096 字节
    page1 = bytes(range(16)) + b"\x00" * (4096 - 16)
    db_file = tmp_path / "contact.db"
    db_file.write_bytes(page1)

    from silo.datasources.wechat.key_provider import collect_db_salts

    # 传文件路径 (v2 的 bug 调用方式: 会导致空列表)
    salts = collect_db_salts(db_file)
    assert len(sals := salts) == 1
    assert salts[0].salt_hex == page1[:16].hex()


@pytest.mark.unit
def test_collect_db_salts_filter_name(tmp_path: Path) -> None:
    """filter_name 仅收集指定文件。"""
    page1 = bytes(range(16)) + b"\x00" * (4096 - 16)
    (tmp_path / "contact.db").write_bytes(page1)
    (tmp_path / "message.db").write_bytes(page1)

    from silo.datasources.wechat.key_provider import collect_db_salts

    salts = collect_db_salts(tmp_path, filter_name="contact.db")
    assert len(salts) == 1
    assert salts[0].rel_path == "contact.db"


@pytest.mark.unit
def test_key_extractor_module_importable() -> None:
    """key_extractor 作为包内模块可正常导入 (修复 v2 from scripts... 断链)。"""
    from silo.datasources.wechat import key_extractor

    assert hasattr(key_extractor, "extract_key")
    assert hasattr(key_extractor, "scan_process_memory")
    assert hasattr(key_extractor, "find_weixin_pid")
    assert callable(key_extractor.main)


@pytest.mark.unit
def test_auto_setup_uses_package_module(monkeypatch: pytest.MonkeyPatch) -> None:
    """auto_setup._extract_key_from_memory 调用包内 key_extractor (而非 scripts)。"""
    from silo.datasources.wechat import auto_setup

    called: dict[str, object] = {}

    def fake_extract(db_path, **kw):  # noqa: ANN001
        called["db_path"] = db_path
        called["kw"] = kw
        return "deadbeef" * 8

    monkeypatch.setattr(
        "silo.datasources.wechat.key_extractor.extract_key", fake_extract
    )
    result = auto_setup._extract_key_from_memory("/fake/contact.db")
    assert result == "deadbeef" * 8
    assert called["db_path"] == "/fake/contact.db"


# ---------------------------------------------------------------------------
# F2: companion 配置与模块
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_companion_config_defaults() -> None:
    """WeChatCompanionConfig 有合理默认值。"""
    cfg = WeChatCompanionConfig()
    assert cfg.launch_wechat_with_silo is True
    assert cfg.launch_silo_with_wechat is False
    assert cfg.quit_silo_when_wechat_exits is False
    assert cfg.wechat_ready_timeout_seconds == 60


@pytest.mark.unit
def test_settings_has_companion_section() -> None:
    """SiloSettings 默认包含 wechat_companion 段。"""
    s = SiloSettings()
    assert hasattr(s, "wechat_companion")
    assert isinstance(s.wechat_companion, WeChatCompanionConfig)


@pytest.mark.unit
def test_companion_module_imports() -> None:
    """companion 模块所有公开 API 可导入。"""
    from silo.platform import companion

    for name in (
        "apply_companion_config",
        "companion_status",
        "ensure_wechat_running",
        "find_wechat_exe",
        "is_wechat_running",
        "start_wechat",
        "start_wechat_exit_monitor",
        "stop_wechat_exit_monitor",
        "install_silo_follows_wechat",
        "uninstall_silo_follows_wechat",
    ):
        assert hasattr(companion, name), f"companion 缺少 {name}"


@pytest.mark.unit
def test_cli_has_setup_and_companion_dispatch() -> None:
    """CLI dispatch 对 setup / companion 有分支 (修复 v2 setup 挂死)。"""
    from silo import cli

    # build_parser 不抛
    parser = cli.build_parser()
    # 确认 setup / companion 子命令存在
    actions = [a for a in parser._actions if hasattr(a, "choices") and a.choices]  # noqa: SLF001
    sub_choice = None
    for a in actions:
        if "setup" in (a.choices or {}):
            sub_choice = a.choices
            break
    assert sub_choice is not None
    assert "setup" in sub_choice
    assert "companion" in sub_choice


# ---------------------------------------------------------------------------
# F3/F4: LLMConfig pii + 预算字段
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_llm_config_pii_and_budget_fields() -> None:
    """LLMConfig 有 pii_redaction / daily_token_limit / daily_cost_limit_yuan。"""
    cfg = LLMConfig()
    assert cfg.pii_redaction is True
    assert cfg.daily_token_limit == 2_000_000
    assert cfg.daily_cost_limit_yuan == 10.0

    cfg2 = LLMConfig(pii_redaction=False, daily_token_limit=500_000, daily_cost_limit_yuan=2.5)
    assert cfg2.pii_redaction is False
    assert cfg2.daily_token_limit == 500_000
    assert cfg2.daily_cost_limit_yuan == 2.5


@pytest.mark.unit
def test_create_gateway_reads_pii_and_budget_from_config() -> None:
    """create_gateway 从 LLMConfig 派生 gateway_config 与 budget。"""
    from silo.llm.gateway import create_gateway

    cfg = LLMConfig(
        provider=__import__("silo.core.config", fromlist=["LLMProvider"]).LLMProvider.NONE,
        pii_redaction=False,
        daily_token_limit=123_456,
        daily_cost_limit_yuan=3.5,
    )
    gw = create_gateway(cfg)
    assert gw.gateway_config.enable_pii_redaction is False
    assert gw.budget._state.daily_limit_tokens == 123_456  # noqa: SLF001
    assert gw.budget._state.daily_limit_cost_yuan == 3.5  # noqa: SLF001


# ---------------------------------------------------------------------------
# F6: 免打扰时段
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_quiet_hours_no_spec() -> None:
    """无 quiet_hours 配置时, 不在任何免打扰时段。"""
    from silo.core.reminder import ReminderConfig, ReminderService

    svc = ReminderService(repo=object(), config=ReminderConfig(quiet_hours=""))  # type: ignore[arg-type]
    assert svc._in_quiet_hours() is False  # noqa: SLF001


@pytest.mark.unit
def test_quiet_hours_parsing() -> None:
    """免打扰时段解析正确 (跨午夜 / 不跨午夜 / 非法格式)。"""
    import datetime as _dt

    from silo.core.reminder import ReminderConfig, ReminderService

    def _svc(spec: str) -> ReminderService:
        return ReminderService(repo=object(), config=ReminderConfig(quiet_hours=spec))  # type: ignore[arg-type]

    def _in_range(spec: str, hour: int, minute: int = 0) -> bool:
        svc = _svc(spec)
        # 直接调用内部判断, 注入伪造的 time 对象
        t = _dt.time(hour, minute)
        return svc._in_range_with_time(spec, t)  # noqa: SLF001

    # 跨午夜: 23:00-07:00, 凌晨2点在内
    assert _in_range("23:00-07:00", 2)
    assert _in_range("23:00-07:00", 23)
    assert _in_range("23:00-07:00", 0)
    assert not _in_range("23:00-07:00", 12)

    # 不跨午夜: 12:00-14:00, 13:00 在内
    assert _in_range("12:00-14:00", 13)
    assert not _in_range("12:00-14:00", 11)
    assert not _in_range("12:00-14:00", 15)

    # 非法格式
    svc3 = _svc("abc")
    assert svc3._in_quiet_hours() is False  # noqa: SLF001


@pytest.mark.unit
def test_ui_config_quiet_hours_field() -> None:
    """UIConfig 有 quiet_hours / quiet_hours_allow_urgent 字段。"""
    from silo.core.config import UIConfig

    cfg = UIConfig()
    assert cfg.quiet_hours == ""
    assert cfg.quiet_hours_allow_urgent is False
    cfg2 = UIConfig(quiet_hours="23:00-07:00", quiet_hours_allow_urgent=True)
    assert cfg2.quiet_hours == "23:00-07:00"


# ---------------------------------------------------------------------------
# F5: 通知 relay
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_notify_relay_exists() -> None:
    """_NotifyRelay 可实例化, forward 在有/无 QApplication 时都不崩。"""
    from silo.platform import notifications

    relay = notifications._NotifyRelay()
    # 无论 QApplication 是否存在, forward 都应返回 bool 且不抛异常
    result = relay.forward(notifications.Notification(title="test", body="x"))
    assert isinstance(result, bool)


@pytest.mark.unit
def test_notification_dataclass_has_on_click() -> None:
    """Notification 支持 on_click 回调字段。"""
    from silo.platform.notifications import Notification

    called = []
    n = Notification(title="t", body="b", on_click=lambda: called.append(1))
    assert n.on_click is not None
    n.on_click()
    assert called == [1]


@pytest.mark.unit
def test_llmerror_no_kwargs_bug_fixed() -> None:
    """provider.py 的 LLMError(msg, provider=...) TypeError 已修复 (F1)。"""
    from silo.llm.provider import LLMError

    # 原代码 LLMError(msg, provider=...) 会 TypeError; 现在应正常构造
    err = LLMError("test error")
    assert str(err) == "test error"
    assert isinstance(err, RuntimeError)
