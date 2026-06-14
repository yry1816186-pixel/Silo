"""Token / 成本预算管理 (R2 新增)。

v1 每个会话独立发一次 LLM 调用, 200 个会话 = 200 次计费调用, 没有任何全局
预算限制, 用户可能在不知情的情况下刷爆云端账单。

v2 引入 :class:`TokenBudget`, 提供:
    1. 日 token 上限 (prompt + completion)
    2. 滑动窗口超限检测
    3. 持久化 (跨重启)
    4. 简单成本估算 (按 provider 单价)

超限时 Gateway 自动降级到规则模式, 不发新调用。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """单次调用用量。"""

    prompt_tokens: int
    completion_tokens: int
    model: str
    provider: str
    timestamp: float = field(default_factory=time.time)

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


@dataclass(frozen=True, slots=True)
class ModelPricing:
    """模型单价 (每 1M tokens, 单位: 元)。"""

    input_per_million: float = 0.0
    output_per_million: float = 0.0


# 内置常见 provider 单价 (元 / 1M tokens; 仅供估算, 以 provider 官网为准)
DEFAULT_PRICING: dict[str, ModelPricing] = {
    # 本地: 免费
    "ollama": ModelPricing(0.0, 0.0),
    "lmstudio": ModelPricing(0.0, 0.0),
    # 云端 (DeepSeek 2025 价目, 估算)
    "deepseek-chat": ModelPricing(1.0, 2.0),
    "deepseek-reasoner": ModelPricing(4.0, 16.0),
    # 通义千问
    "qwen-plus": ModelPricing(0.8, 2.0),
    "qwen-turbo": ModelPricing(0.3, 0.6),
    "qwen-max": ModelPricing(20.0, 60.0),
    # 智谱 GLM
    "glm-4": ModelPricing(10.0, 10.0),
    "glm-4-flash": ModelPricing(0.1, 0.1),
    # Moonshot Kimi
    "moonshot-v1-8k": ModelPricing(12.0, 12.0),
    "moonshot-v1-32k": ModelPricing(24.0, 24.0),
    # OpenAI (估算)
    "gpt-4o-mini": ModelPricing(1.0, 4.0),
    "gpt-4o": ModelPricing(18.0, 70.0),
}


class BudgetExceededError(RuntimeError):
    """预算超限 (Gateway 应降级到规则模式)。"""


@dataclass(slots=True)
class BudgetState:
    """预算状态 (可序列化到磁盘)。"""

    daily_limit_tokens: int = 500_000  # 默认 50 万 token / 天
    daily_limit_cost_yuan: float = 5.0  # 默认 5 元 / 天
    #: ISO 日期 → 当日累计用量
    daily_usage: dict[str, dict[str, float]] = field(default_factory=dict)

    def today_key(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime())

    def today_usage(self) -> dict[str, float]:
        """返回今日累计 (tokens_in / tokens_out / cost)。"""
        return self.daily_usage.get(
            self.today_key(),
            {
                "tokens_in": 0.0,
                "tokens_out": 0.0,
                "calls": 0.0,
                "cost_yuan": 0.0,
            },
        )


class TokenBudget:
    """token / 成本预算管理器 (线程安全)。

    用法::

        budget = TokenBudget(state_file=Path("budget.json"))
        budget.record(usage)
        if budget.is_exceeded():
            # 降级到规则模式
    """

    def __init__(
        self,
        *,
        state_file: Path | None = None,
        state: BudgetState | None = None,
        pricing: dict[str, ModelPricing] | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._state_file = state_file
        self._state = state or self._load_state()
        self._pricing = pricing or dict(DEFAULT_PRICING)

    # ---- 状态持久化 ----

    def _load_state(self) -> BudgetState:
        if not self._state_file or not self._state_file.exists():
            return BudgetState()
        try:
            data = json.loads(self._state_file.read_text(encoding="utf-8"))
            return BudgetState(
                daily_limit_tokens=data.get("daily_limit_tokens", 500_000),
                daily_limit_cost_yuan=data.get("daily_limit_cost_yuan", 5.0),
                daily_usage=data.get("daily_usage", {}),
            )
        except (json.JSONDecodeError, OSError, TypeError):
            log.warning("预算状态文件损坏, 使用默认值")
            return BudgetState()

    def _save_state(self) -> None:
        if not self._state_file:
            return
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            data = {
                "daily_limit_tokens": self._state.daily_limit_tokens,
                "daily_limit_cost_yuan": self._state.daily_limit_cost_yuan,
                "daily_usage": self._state.daily_usage,
            }
            self._state_file.write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            log.warning("预算状态保存失败 (非致命)")

    # ---- 查询 ----

    def is_exceeded(self) -> bool:
        """当前是否已超预算。"""
        with self._lock:
            today = self._state.today_usage()
            total_tokens = today.get("tokens_in", 0) + today.get("tokens_out", 0)
            if total_tokens >= self._state.daily_limit_tokens:
                return True
            return today.get("cost_yuan", 0) >= self._state.daily_limit_cost_yuan

    def remaining_tokens(self) -> int:
        with self._lock:
            today = self._state.today_usage()
            used = int(today.get("tokens_in", 0) + today.get("tokens_out", 0))
            return max(0, self._state.daily_limit_tokens - used)

    def remaining_cost_yuan(self) -> float:
        with self._lock:
            today = self._state.today_usage()
            return max(0.0, self._state.daily_limit_cost_yuan - today.get("cost_yuan", 0))

    def daily_limits(self) -> tuple[int, float]:
        """返回 (token 上限, 成本上限元) (R2 新增, 供 Gateway 报错用)。"""
        with self._lock:
            return self._state.daily_limit_tokens, self._state.daily_limit_cost_yuan

    def today_summary(self) -> dict[str, float]:
        """今日用量汇总 (供 UI/CLI 展示)。"""
        with self._lock:
            today = dict(self._state.today_usage())
            today["limit_tokens"] = self._state.daily_limit_tokens
            today["limit_cost_yuan"] = self._state.daily_limit_cost_yuan
            today["remaining_tokens"] = self.remaining_tokens()
            today["remaining_cost_yuan"] = self.remaining_cost_yuan()
            today["exceeded"] = self.is_exceeded()
            return today

    # ---- 设置 ----

    def set_daily_limits(
        self, *, tokens: int | None = None, cost_yuan: float | None = None
    ) -> None:
        with self._lock:
            if tokens is not None:
                self._state.daily_limit_tokens = max(0, tokens)
            if cost_yuan is not None:
                self._state.daily_limit_cost_yuan = max(0.0, cost_yuan)
            self._save_state()

    # ---- 记录 ----

    def record(self, usage: TokenUsage) -> None:
        """记录一次调用的用量 (线程安全)。"""
        with self._lock:
            key = self._state.today_key()
            today = self._state.daily_usage.setdefault(
                key,
                {"tokens_in": 0.0, "tokens_out": 0.0, "calls": 0.0, "cost_yuan": 0.0},
            )
            today["tokens_in"] += usage.prompt_tokens
            today["tokens_out"] += usage.completion_tokens
            today["calls"] += 1
            today["cost_yuan"] += self._estimate_cost(usage)
            self._save_state()

    def _estimate_cost(self, usage: TokenUsage) -> float:
        """估算单次调用成本 (元)。"""
        pricing = self._pricing.get(usage.model)
        if pricing is None:
            # 模糊匹配 (deepseek-chat-001 → deepseek-chat)
            for k, v in self._pricing.items():
                if k in usage.model:
                    pricing = v
                    break
        if pricing is None:
            return 0.0
        cost = (
            usage.prompt_tokens * pricing.input_per_million / 1_000_000
            + usage.completion_tokens * pricing.output_per_million / 1_000_000
        )
        return round(cost, 4)

    def reset_today(self) -> None:
        """重置今日用量 (调试用)。"""
        with self._lock:
            self._state.daily_usage.pop(self._state.today_key(), None)
            self._save_state()


__all__ = [
    "DEFAULT_PRICING",
    "BudgetExceededError",
    "BudgetState",
    "ModelPricing",
    "TokenBudget",
    "TokenUsage",
]
