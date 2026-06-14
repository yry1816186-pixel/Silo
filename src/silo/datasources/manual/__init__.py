"""手动物理导入数据源。

提供"无解密风险"的备用路径: 用户可手动导出聊天记录为 JSON/CSV,
通过此后端导入。适用于:
- 不愿/不能使用自动化数据源的用户
- 测试与演示
- 数据迁移场景

Phase 2 实现。
"""

from __future__ import annotations

__all__: list[str] = []
