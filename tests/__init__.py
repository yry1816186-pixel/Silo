"""思路 Silo 测试包。

测试分层:
- :mod:`tests.unit` — 纯逻辑单元测试
- :mod:`tests.integration` — 多模块集成测试
- :mod:`tests.fixtures` — 共享测试夹具 (如 mock 数据源 DB)
- :mod:`tests.llm` — LLM 评测 (默认 skip)
- :mod:`tests.ui` — Qt UI 测试

约定: 所有测试模块必须标记 ``@pytest.mark.<category>``。
"""
