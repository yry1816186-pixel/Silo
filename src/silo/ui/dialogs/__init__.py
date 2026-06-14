"""UI 对话框: 设置、初始化向导 (R4 实现)。

提供:
- :class:`SettingsDialog` — 分页设置 (通用/LLM/数据源/隐私)
- :class:`OnboardingWizard` — 首次运行向导 (3 步: 欢迎/数据源/LLM)
"""

from __future__ import annotations

__all__: list[str] = ["OnboardingWizard", "SettingsDialog"]
