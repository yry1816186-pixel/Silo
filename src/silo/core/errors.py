"""领域层异常体系 (v4.0.0)。

v3 全项目 ~140 处 ``except Exception:`` 多数吞掉真 bug 到 ``log.debug``,
且没有结构化异常类型区分"源真不可用" / "配置错" / "解密失败" /
"DB 损坏", 导致 (a) 调试困难 (b) scheduler 静默跳过刷新用户无感。

本模块定义领域异常基类 + 细分类型, 配合 :mod:`silo.core.events` 的
``ErrorOccurred`` 事件, 让 UI 层能展示可恢复错误横幅 (替代截断 toast)。

异常层级::

    SiloError (基类, RuntimeError)
    ├── ConfigError          — 配置错 (provider 未配 / 解密密钥缺失 / 版本不兼容)
    ├── RepositoryError      — SQLite 层错误 (迁移失败 / 损坏 / 锁)
    │   └── RepositoryLocked
    ├── DatasourceError      — 数据源后端错误 (聊天客户端未运行 / 路径无效)
    │   └── SourceUnavailable  — 源"预期地"不可用 (微信未启动), 非崩溃
    ├── DecryptError         — 解密链路错误 (密钥错 / SQLCipher 页面组装失败)
    └── AgentError           — AI agent 循环错误

每个异常带 ``user_message`` (面向用户的可恢复提示) 与 ``retryable`` 属性。
trust boundary (ctypes / sqlite / 子进程 / IPC) 仍允许 broad except, 但必须
归类为上述类型之一, 不再裸 ``pass``。
"""

from __future__ import annotations

__all__ = [
    "AgentError",
    "ConfigError",
    "DatasourceError",
    "DecryptError",
    "RepositoryError",
    "RepositoryLocked",
    "SiloError",
    "SourceUnavailable",
]


class SiloError(RuntimeError):
    """思路 Silo 领域异常基类。

    Attributes:
        user_message: 面向用户的简短提示 (无技术细节, 可直接显示)。
            空则 UI 层 fallback 到一个通用 "出错了" 文案。
        retryable: 用户重试是否有意义 (如刷新数据源)。
        cause: 原始异常 (链式), 供日志。
    """

    #: 默认是否可重试 (子类覆盖)
    retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        user_message: str = "",
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.user_message = user_message
        self.cause = cause


# ---------------------------------------------------------------------------
# 配置层
# ---------------------------------------------------------------------------


class ConfigError(SiloError):
    """配置错误 (provider 未配 / 密钥缺失 / 版本不兼容)。

    通常不可重试 (需用户改设置)。UI 应引导打开设置对话框。
    """

    retryable = False


# ---------------------------------------------------------------------------
# 仓储层 (SQLite)
# ---------------------------------------------------------------------------


class RepositoryError(SiloError):
    """SQLite 层错误 (迁移失败 / 损坏 / IO)。"""

    retryable = True


class RepositoryLocked(RepositoryError):  # noqa: N818 - 刻意省略 Error 后缀, 读作"已锁定"
    """数据库被锁 (另一进程持有写锁)。

    通常 transient, 值得短暂退避重试。
    """

    retryable = True


# ---------------------------------------------------------------------------
# 数据源层
# ---------------------------------------------------------------------------


class DatasourceError(SiloError):
    """数据源后端错误 (路径无效 / 解析失败)。"""


class SourceUnavailable(DatasourceError):  # noqa: N818 - 刻意省略 Error 后缀
    """数据源"预期地"不可用 (微信未启动 / 数据库被占用)。

    关键: 这**不是 bug**。scheduler 应跳过本轮刷新但不报错给用户
    (区别于 :class:`DatasourceError` 的"真坏了")。

    修复 scheduler/engine.py:389 静默返回 False 的问题:
    检测代码崩溃 (真异常) 应抛 DatasourceError, 检测源不在应抛本类型。
    """

    retryable = True


# ---------------------------------------------------------------------------
# 解密层
# ---------------------------------------------------------------------------


class DecryptError(SiloError):
    """解密链路错误 (密钥错 / SQLCipher 页面组装失败 / zstd 损坏)。

    不可重试 (同样的密钥再试也没用); 应提示用户重新提取密钥。
    """

    retryable = False


# ---------------------------------------------------------------------------
# Agent 层
# ---------------------------------------------------------------------------


class AgentError(SiloError):
    """AI agent 多轮循环错误 (工具执行失败 / 配置缺失 / 上下文超限)。"""

    retryable = False
