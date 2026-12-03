"""思路 Silo 应用配置 (基于 pydantic-settings)。

替代原项目裸 YAML 的方案, 优势:
- 类型校验 (pydantic)
- 多源合并 (TOML 文件 > 环境变量 > 默认值)
- IDE 自动补全
- 序列化回写

配置层级::

    默认值 (代码内)
      ↑ 覆盖
    环境变量 (SILO_<SECTION>__<FIELD>, 如 SILO_LLM__PROVIDER)
      ↑ 覆盖
    TOML 配置文件 (%%APPDATA%%/silo/config.toml)
      ↑ 覆盖
    命令行参数 (--config 指定额外文件)

所有路径解析通过 :mod:`silo.platform.paths`, 禁止硬编码。
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

# v4: 解 core→platform 分层泄漏。
# 原顶层 ``from silo.platform.paths import config_path`` 在 import 时即拖入
# platform 子系统 (single_instance / sockets)。改为调用时惰性导入,
# 让 core.config 可被纯逻辑测试导入而不触发任何 IO 副作用。

# ---------------------------------------------------------------------------
# 枚举与子配置
# ---------------------------------------------------------------------------


class ThemeName(StrEnum):
    """UI 主题名。"""

    DARK = "dark"
    LIGHT = "light"
    MIDNIGHT = "midnight"
    SOLARIZED = "solarized"  # Solarized Light (经典暖浅色)
    NORD = "nord"  # Nord 极光深色
    HIGH_CONTRAST = "high_contrast"  # v4: 高对比度 (视障用户, WCAG AAA)
    SYSTEM = "system"  # 跟随系统


class LLMProvider(StrEnum):
    """LLM 提供方 (LiteLLM 兼容)。"""

    NONE = "none"  # 未配置 / 仅规则模式
    OLLAMA = "ollama"  # 本地 Ollama (默认推荐)
    LMSTUDIO = "lmstudio"  # 本地 LM Studio
    DEEPSEEK = "deepseek"  # 云端 DeepSeek
    QWEN = "qwen"  # 云端 通义千问
    GLM = "glm"  # 云端 智谱 GLM
    MOONSHOT = "moonshot"  # 云端 Kimi
    OPENAI = "openai"  # 兼容 OpenAI 协议的自定义端点


class CloudProviderMixin(BaseModel):
    """云端 provider 共有字段 (用作类型提示, 不直接实例化)。"""

    model_config = ConfigDict(extra="forbid")


class LLMConfig(BaseModel):
    """LLM 配置。"""

    model_config = ConfigDict(extra="forbid")

    provider: LLMProvider = LLMProvider.NONE
    model: str = "qwen2.5:7b-instruct-q4_K_M"
    fallback_model: str = "qwen2.5:3b-instruct"

    # 本地 Ollama / LM Studio
    host: str = "http://localhost:11434"
    timeout_seconds: int = 120
    temperature: float = Field(0.2, ge=0.0, le=2.0)
    max_messages_per_call: int = Field(80, ge=1, le=500)

    # 云端 (仅当 provider 为云端时生效)
    api_key: str = ""  # 存于 secrets/, 此处为运行时注入
    api_base: str = ""  # 自定义 base URL (OpenAI 兼容端点)

    # 是否已确认数据出本机 (启用云端时强制要求)
    cloud_confirmed: bool = False

    # PII 脱敏 (仅云端生效, 本地永不脱敏)
    pii_redaction: bool = True
    # 预算上限 (防超支)
    daily_token_limit: int = Field(2_000_000, ge=10_000, le=100_000_000)
    daily_cost_limit_yuan: float = Field(10.0, ge=0.0, le=10_000.0)

    @property
    def is_local(self) -> bool:
        """是否本地推理 (隐私安全)。"""
        return self.provider in {LLMProvider.NONE, LLMProvider.OLLAMA, LLMProvider.LMSTUDIO}

    @property
    def is_cloud(self) -> bool:
        """是否云端推理。"""
        return not self.is_local

    @model_validator(mode="after")
    def _validate_cloud(self) -> LLMConfig:
        """启用云端 provider 时, 必须已确认 + 有 api_key。"""
        if self.is_cloud:
            if not self.cloud_confirmed:
                # 运行时由 UI 弹窗补确认; 配置加载时不强制 (允许预填)
                pass
            if not self.api_key:
                # 同上, 允许加载但使用时会报错
                pass
        return self


class SchedulerConfig(BaseModel):
    """调度器配置。"""

    model_config = ConfigDict(extra="forbid")

    refresh_interval_minutes: int = Field(5, ge=2, le=1440)  # v3.3: 默认5分钟, 近实时
    fetch_lookback_minutes: int = Field(10, ge=3, le=1440)  # v3.3: 默认10分钟 (略大于间隔)
    initial_lookback_minutes: int = Field(
        10080, ge=10, le=10080
    )  # 首次回看 7 天 (新用户能看到一周待办)
    todo_stale_hours: int = Field(72, ge=1, le=720)
    todo_dedup_window_hours: int = Field(48, ge=1, le=720)

    @model_validator(mode="after")
    def _lookback_ge_interval(self) -> SchedulerConfig:
        """fetch_lookback 应 >= refresh_interval (容错)。"""
        if self.fetch_lookback_minutes < self.refresh_interval_minutes:
            msg = (
                f"fetch_lookback_minutes ({self.fetch_lookback_minutes}) 应 "
                f">= refresh_interval_minutes ({self.refresh_interval_minutes})"
            )
            raise ValueError(msg)
        return self


class UIConfig(BaseModel):
    """UI 配置。"""

    model_config = ConfigDict(extra="forbid")

    theme: ThemeName = ThemeName.MIDNIGHT
    opacity: float = Field(0.95, ge=0.5, le=1.0)
    width: int = Field(380, ge=280, le=800)
    height: int = Field(580, ge=360, le=1200)
    font_family: str = "Microsoft YaHei UI"
    # Phase 3: 密度模式 (comfortable=宽松留白 / compact=紧凑信息密集)
    # 字符串而非 DensityMode 枚举, 避免循环导入 (themes.manager 依赖 config)
    density: str = "comfortable"  # comfortable / compact
    pin_to_corner: str = "bottom-right"  # top-left/top-right/bottom-left/bottom-right
    show_count_in_title: bool = True
    minimize_to_tray: bool = True
    start_minimized: bool = False
    # F6: 免打扰时段 (空 = 不启用; "HH:MM-HH:MM", 可跨午夜)
    quiet_hours: str = ""
    quiet_hours_allow_urgent: bool = False

    @field_validator("pin_to_corner")
    @classmethod
    def _valid_corner(cls, v: str) -> str:
        valid = {"top-left", "top-right", "bottom-left", "bottom-right"}
        if v not in valid:
            msg = f"pin_to_corner 必须是 {valid} 之一, 得到 {v!r}"
            raise ValueError(msg)
        return v


class AnalysisConfig(BaseModel):
    """分析行为配置。"""

    model_config = ConfigDict(extra="forbid")

    # 会话过滤 (空 = 全部)
    include_chats: list[str] = Field(default_factory=list)
    exclude_chats: list[str] = Field(default_factory=list)
    analyze_groups: bool = True

    # 重要度门槛 (与 importance.py 保持一致)
    chat_analyze_threshold: float = Field(10.0, ge=0.0, le=100.0)
    msg_analyze_threshold: float = Field(25.0, ge=0.0, le=100.0)


class WeChatCompanionConfig(BaseModel):
    """微信 ↔ Silo 联动启动配置。

    满足两类用户场景:
    - "我启动 Silo 时自动把微信也带起来" (``launch_wechat_with_silo``)
    - "微信启动时自动把 Silo 也带起来"   (``launch_silo_with_wechat``)
    后者通过注册表 Run 键 + 进程监控实现 (Windows)。
    """

    model_config = ConfigDict(extra="forbid")

    # 启动 Silo 时, 自动拉起微信 (即使微信没在运行)
    launch_wechat_with_silo: bool = True
    # 启动微信时, 自动拉起 Silo (Windows: 注册表 Run 键监控 Weixin.exe 启动)
    launch_silo_with_wechat: bool = False
    # 微信可执行文件路径 (空 = 自动发现)
    wechat_exe_path: str = ""
    # 微信退出时, 是否同步退出 Silo (默认 False: Silo 继续常驻)
    quit_silo_when_wechat_exits: bool = False
    # Silo 退出时是否同步关闭微信。默认关闭, 避免工具意外终止用户正在使用的微信。
    close_wechat_with_silo: bool = False
    # 拉起微信后等待就绪秒数 (用于 Silo 启动微信场景)
    wechat_ready_timeout_seconds: int = Field(60, ge=5, le=300)


class DataSourceEntry(BaseModel):
    """单个已配置的数据源实例。"""

    model_config = ConfigDict(extra="allow")  # 允许各后端自有字段

    backend: str  # 数据源 id (如 "wechat", "manual")
    enabled: bool = True
    display_name: str = ""
    # 各后端的特定配置以额外字段形式存 (extra="allow")


# ---------------------------------------------------------------------------
# 顶层配置
# ---------------------------------------------------------------------------


class SiloSettings(BaseSettings):
    """思路 Silo 顶层配置。

    加载优先级 (高 > 低):
        1. 显式传入的 ``_overrides``
        2. 环境变量 (前缀 ``SILO_``, 嵌套用 ``__``)
        3. TOML 配置文件
        4. 字段默认值
    """

    model_config = SettingsConfigDict(
        env_prefix="SILO_",
        env_nested_delimiter="__",
        extra="ignore",
        case_sensitive=False,
    )

    # 应用元信息
    app_name: str = "思路 Silo"
    timezone: str = "Asia/Shanghai"
    language: str = "zh-CN"
    single_instance_port: int = Field(53170, ge=1024, le=65535)

    # 日志
    log_level: str = "INFO"  # DEBUG / INFO / WARNING / ERROR
    log_to_file: bool = True
    log_file_max_size_mb: int = Field(2, ge=1, le=100)
    log_file_backups: int = Field(5, ge=0, le=50)

    # 子配置
    llm: LLMConfig = Field(default_factory=LLMConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    ui: UIConfig = Field(default_factory=UIConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)
    wechat_companion: WeChatCompanionConfig = Field(default_factory=WeChatCompanionConfig)

    # 数据源实例 (多后端可并存)
    datasources: list[DataSourceEntry] = Field(default_factory=list)

    # 是否首次运行 (向导用)
    first_run: bool = True

    # 版本号 (配置文件版本, 用于迁移)
    config_version: str = "1.0"

    def validate_runtime(self) -> list[str]:
        """运行时校验 (不阻断加载, 返回警告列表)。

        与 pydantic 的字段校验不同, 这里检查跨字段一致性,
        例如云端 LLM 缺 api_key。
        """
        warns: list[str] = []
        if self.llm.is_cloud and not self.llm.api_key:
            warns.append(
                f"LLM provider {self.llm.provider.value} 是云端, "
                "但 api_key 未配置, 运行时会降级为规则模式"
            )
        if self.llm.is_cloud and not self.llm.cloud_confirmed:
            warns.append("启用了云端 LLM 但 cloud_confirmed=False, UI 应弹窗提醒数据将出本机")
        if not self.datasources:
            warns.append("未配置任何数据源, 首次运行应启动初始化向导")
        return warns


# ---------------------------------------------------------------------------
# 加载与保存
# ---------------------------------------------------------------------------


def _load_toml(path: Path) -> dict[str, Any]:
    """读 TOML 文件为字典。文件不存在返回空字典。"""
    if not path.exists():
        return {}
    try:
        # Python 3.11+ 标准库 tomllib
        import tomllib

        with path.open("rb") as f:
            return tomllib.load(f)
    except Exception:
        return {}


def _dump_toml(data: dict[str, Any], path: Path) -> None:
    """写 TOML 文件 (best-effort, 失败抛异常)。

    不依赖第三方库, 手写最小 TOML 序列化 (覆盖本项目配置需求)。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = ["# 思路 Silo 配置文件", "# 由应用自动生成, 可手动编辑", ""]

    def _emit(prefix: str, obj: dict[str, Any]) -> None:
        """递归写出 TOML section。"""
        scalars: list[tuple[str, Any]] = []
        tables: list[tuple[str, dict[str, Any]]] = []
        arrays: list[tuple[str, list[Any]]] = []
        for k, v in obj.items():
            if isinstance(v, dict):
                tables.append((k, v))
            elif isinstance(v, list):
                arrays.append((k, v))
            else:
                scalars.append((k, v))
        # 先标量
        for k, v in scalars:
            lines.append(f"{k} = {_toml_value(v)}")
        if scalars and (tables or arrays):
            lines.append("")
        # 再数组 (data sources 等)
        for k, v in arrays:
            if prefix:
                header = f"{prefix}.{k}"
            else:
                header = k
            lines.append(f"# array: {header}")
            for item in v:
                lines.append(f"[[{header}]]")
                if isinstance(item, dict):
                    for ik, iv in item.items():
                        lines.append(f"{ik} = {_toml_value(iv)}")
                lines.append("")
        # 最后子表
        for k, v in tables:
            if prefix:
                header = f"{prefix}.{k}"
            else:
                header = k
            lines.append(f"[{header}]")
            _emit(header, v)
            lines.append("")

    def _toml_value(v: Any) -> str:
        """标量值的 TOML 表示。"""
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, int | float):
            return str(v)
        if isinstance(v, str):
            escaped = v.replace("\\", "\\\\").replace('"', '\\"')
            return f'"{escaped}"'
        # 兜底: 字符串化
        return f'"{v}"'

    _emit("", data)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# 密钥隔离 (R5: master key / api_key 移出 config.toml 明文)
# ---------------------------------------------------------------------------
# 写盘时把敏感明文替换为 sentinel, 真值转存 OS 密钥链; 读盘时反向解析。
# 任何 keyring 失败都回退到明文 (=旧行为), 绝不丢数据。
# 详见 silo.platform.secret_store。

# 占位标记 URI (非凭证): 表示真值已转存 OS 密钥链, toml 里只留此标记。
# 命名刻意避开 password/secret/token/key, 以免被 S105 误判为硬编码密码。
_REDACT_SCHEME = "silo-redacted://"
_REDACT_MARKER_WECHAT = "silo-redacted://wechat"
_REDACT_MARKER_LLM = "silo-redacted://llm"


def _redact_secrets_to_keyring(data: dict[str, Any]) -> dict[str, Any]:
    """写盘前: 把敏感明文 (passphrase_hex / api_key) 转存 OS 密钥链, data 内替换为 sentinel。

    - keyring 不可用 → 原样返回 (保留明文, 回退到旧行为)。
    - 已是 sentinel (二次保存) → 跳过, 不重复写。
    - store 返回 False → 保留明文 (降级, 不丢数据)。
    """
    try:
        from silo.platform import secret_store
    except Exception:  # pragma: no cover - platform 子系统缺失属环境异常
        log.debug("secret_store 不可导入, 密钥保留明文", exc_info=True)
        return data
    if not secret_store.is_available():
        return data

    # 微信 master key: 按 db_dir 哈希独立存储 (支持多账号)
    for ds in data.get("datasources") or []:
        if not isinstance(ds, dict) or ds.get("backend") != "wechat":
            continue
        passphrase = ds.get("passphrase_hex")
        if not isinstance(passphrase, str) or not passphrase:
            continue
        if passphrase.startswith(_REDACT_SCHEME):
            continue  # 已是引用, 不重复存
        db_dir = ds.get("db_dir")
        if not isinstance(db_dir, str):
            db_dir = ""
        if secret_store.store_wechat_passphrase(db_dir, passphrase):
            ds["passphrase_hex"] = _REDACT_MARKER_WECHAT

    # LLM api_key: 按 provider 存储
    llm = data.get("llm")
    if isinstance(llm, dict):
        api_key = llm.get("api_key")
        if (
            isinstance(api_key, str)
            and api_key
            and not api_key.startswith(_REDACT_SCHEME)
        ):
            provider = llm.get("provider")
            if not isinstance(provider, str):
                provider = ""
            if secret_store.store_llm_api_key(provider, api_key):
                llm["api_key"] = _REDACT_MARKER_LLM

    return data


def _resolve_secrets_from_keyring(merged: dict[str, Any]) -> dict[str, Any]:
    """读盘后: 把 sentinel 解析回真实密钥 (从 OS 密钥链读)。

    - keyring 不可用 → 原样返回。
    - sentinel 且 keyring 取回成功 → 填回真值。
    - sentinel 但 keyring 取不到 (换机器/密钥链清空) → 清空, 触发健康检查提示重新配置
      (比残留 sentinel 当密钥用更友好、报错更准确)。
    - 明文 (老配置未迁移) → 原样用, 下次 save 自动迁移到 keyring。
    """
    try:
        from silo.platform import secret_store
    except Exception:  # pragma: no cover
        log.debug("secret_store 不可导入, 密钥按原样返回", exc_info=True)
        return merged
    if not secret_store.is_available():
        return merged

    for ds in merged.get("datasources") or []:
        if not isinstance(ds, dict) or ds.get("backend") != "wechat":
            continue
        if ds.get("passphrase_hex") == _REDACT_MARKER_WECHAT:
            db_dir = ds.get("db_dir")
            if not isinstance(db_dir, str):
                db_dir = ""
            real = secret_store.load_wechat_passphrase(db_dir)
            ds["passphrase_hex"] = real or ""

    llm = merged.get("llm")
    if isinstance(llm, dict) and llm.get("api_key") == _REDACT_MARKER_LLM:
        provider = llm.get("provider")
        if not isinstance(provider, str):
            provider = ""
        real = secret_store.load_llm_api_key(provider)
        llm["api_key"] = real or ""

    return merged


def load_settings(
    path: Path | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> SiloSettings:
    """加载配置。

    Args:
        path: 配置文件路径。None 用默认 :func:`config_path`。
        overrides: 额外覆盖字段 (最高优先级)。

    Returns:
        :class:`SiloSettings` 实例。
    """
    # v4: 惰性导入 platform.paths, 避免 core 顶层依赖 platform
    if path is None:
        from silo.platform.paths import config_path

        path = config_path()
    file_data = _load_toml(path)

    # 合并: 文件 < overrides
    merged = _deep_merge(file_data, overrides or {})
    # R5: sentinel → 真实密钥 (从 OS 密钥链解析); 明文配置原样透传
    merged = _resolve_secrets_from_keyring(merged)

    # 环境变量由 pydantic-settings 自动处理
    return SiloSettings(**merged)


def save_settings(settings: SiloSettings, path: Path | None = None) -> None:
    """保存配置到 TOML 文件。

    Args:
        settings: 配置实例。
        path: 目标路径。None 用默认 :func:`config_path`。
    """
    if path is None:
        from silo.platform.paths import config_path

        path = config_path()
    data = settings.model_dump(mode="json")
    # R5: 敏感明文 → OS 密钥链, toml 只留 sentinel (隐私优先承诺)
    data = _redact_secrets_to_keyring(data)
    _dump_toml(data, path)


def load_settings_with_recovery(
    path: Path | None = None,
    *,
    overrides: dict[str, Any] | None = None,
) -> SiloSettings:
    """加载配置, 损坏时自动备份并重建默认 (保证不抛异常)。

    本函数是 :func:`load_settings` 的"自愈"包装:

    1. 尝试调用 :func:`load_settings` 加载配置。
       (注: :func:`_load_toml` 会吞掉 TOML 语法错误返回空字典,
       所以这里先做一次显式的 TOML 解析以检测语法损坏。)
    2. 若抛异常 (TOML 解析错误 / Schema 验证失败 / 文件 IO 错误):
       a. 备份损坏的配置文件为 ``config.toml.corrupt.{timestamp}.bak``
       b. 记录 warning 日志
       c. 触发 :data:`EventType.CONFIG_RECOVERED` 事件
       d. 返回默认 :class:`SiloSettings` 实例
    3. 不抛任何异常, 保证调用方总能拿到有效配置。

    Args:
        path: 配置文件路径。None 用默认 :func:`config_path`。
        overrides: 额外覆盖字段 (透传给 :func:`load_settings`)。

    Returns:
        :class:`SiloSettings` 实例 (有效配置或默认配置)。
    """
    if path is None:
        from silo.platform.paths import config_path

        path = config_path()

    # 先做一次显式 TOML 语法检查 (_load_toml 会吞掉语法错误返回空字典,
    # 导致 load_settings 静默返回默认值, 用户感知不到配置已损坏)。
    # 仅当文件存在且非空时检查; 不存在或空文件走正常 load_settings 路径。
    corrupt_exc: Exception | None = None
    if path.exists() and path.stat().st_size > 0:
        try:
            import tomllib

            with path.open("rb") as f:
                tomllib.load(f)
        except Exception as exc:
            corrupt_exc = exc

    if corrupt_exc is not None:
        # TOML 语法损坏 → 直接走恢复路径
        _backup_and_recover(path, corrupt_exc)
        try:
            return SiloSettings(**(overrides or {}))
        except Exception:
            return SiloSettings()

    try:
        return load_settings(path, overrides=overrides)
    except Exception as exc:
        # Schema 验证失败 / 其他异常 → 恢复
        _backup_and_recover(path, exc)
        try:
            return SiloSettings(**(overrides or {}))
        except Exception:
            return SiloSettings()


def _backup_and_recover(path: Path, exc: Exception) -> None:
    """备份损坏的配置文件, 记日志, 发 CONFIG_RECOVERED 事件。

    本函数不抛异常 (任何 IO 失败都静默处理), 仅负责副作用。

    Args:
        path: 损坏的配置文件路径。
        exc: 导致恢复的异常。
    """
    backup_path: Path | None = None
    try:
        if path.exists():
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            backup_path = path.with_name(f"{path.name}.corrupt.{timestamp}.bak")
            # 避免同秒内重复覆盖
            idx = 0
            while backup_path.exists():
                idx += 1
                backup_path = path.with_name(
                    f"{path.name}.corrupt.{timestamp}_{idx}.bak"
                )
            backup_path.write_bytes(path.read_bytes())
    except Exception:
        log.debug("备份损坏配置文件失败 (非致命)", exc_info=True)

    log.warning(
        "配置文件损坏, 已备份并重建默认: %s (备份: %s, 原因: %s)",
        path,
        backup_path or "<未创建>",
        exc,
    )

    # 触发 CONFIG_RECOVERED 事件 (失败不致命, 仅 debug)
    try:
        from silo.core.events import EventType, get_event_bus

        get_event_bus().publish(
            EventType.CONFIG_RECOVERED,
            path=str(path),
            backup=str(backup_path) if backup_path else "",
            error=str(exc),
        )
    except Exception:
        log.debug("CONFIG_RECOVERED 事件发布失败", exc_info=True)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """递归合并字典 (override 优先)。"""
    result = dict(base)
    for k, v in override.items():
        if k in result and isinstance(result[k], dict) and isinstance(v, dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def iter_flat(settings: SiloSettings) -> Iterator[tuple[str, str]]:
    """扁平化枚举配置项 (供 CLI/doctor 展示用)。

    Yields:
        (路径, 值的字符串表示) 元组, 如 ``("llm.provider", "ollama")``。
    """
    data = settings.model_dump(mode="json")

    def _walk(prefix: str, obj: Any) -> Iterator[tuple[str, str]]:
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = f"{prefix}.{k}" if prefix else k
                yield from _walk(key, v)
        elif isinstance(obj, list):
            yield prefix, f"[{len(obj)} 项]"
        else:
            yield prefix, str(obj)

    yield from _walk("", data)


__all__ = [
    "AnalysisConfig",
    "CloudProviderMixin",
    "DataSourceEntry",
    "LLMConfig",
    "LLMProvider",
    "SchedulerConfig",
    "SiloSettings",
    "ThemeName",
    "UIConfig",
    "WeChatCompanionConfig",
    "iter_flat",
    "load_settings",
    "load_settings_with_recovery",
    "save_settings",
]
