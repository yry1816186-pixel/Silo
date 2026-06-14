"""``silo.llm.pii`` 单元测试 (R2 新增)。"""

from __future__ import annotations

import pytest

from silo.llm.pii import PIIPolicy, redact, restore


@pytest.mark.unit
def test_redact_phone() -> None:
    """手机号脱敏。"""
    r = redact("明天打给我 13812345678 谢谢")
    assert "13812345678" not in r.redacted_text
    assert "[REDACTED:PHONE:1]" in r.redacted_text
    assert r.redaction_map["[REDACTED:PHONE:1]"] == "13812345678"
    assert r.redaction_count == 1


@pytest.mark.unit
def test_redact_phone_with_country_code() -> None:
    """带 +86 的手机号。"""
    r = redact("联系: +86 13912345678")
    assert "13912345678" not in r.redacted_text
    assert r.redaction_count == 1


@pytest.mark.unit
def test_redact_email() -> None:
    """邮箱脱敏。"""
    r = redact("发到 zhang.san+test@example.com 吧")
    assert "zhang.san+test@example.com" not in r.redacted_text
    assert "[REDACTED:EMAIL:1]" in r.redacted_text


@pytest.mark.unit
def test_redact_id_card() -> None:
    """身份证号脱敏 (18 位)。"""
    r = redact("身份证 110101199001011234")
    assert "110101199001011234" not in r.redacted_text
    assert r.redaction_count == 1


@pytest.mark.unit
def test_redact_id_card_with_x() -> None:
    """身份证号末位 X。"""
    r = redact("身份证 11010119900101123X")
    assert "11010119900101123X" not in r.redacted_text


@pytest.mark.unit
def test_redact_bank_card() -> None:
    """银行卡号 (16-19 位)。"""
    r = redact("卡号 6222021234567890123")
    assert "6222021234567890123" not in r.redacted_text


@pytest.mark.unit
def test_redact_ip() -> None:
    """IPv4 地址。"""
    r = redact("服务器 192.168.1.100 出问题了")
    assert "192.168.1.100" not in r.redacted_text


@pytest.mark.unit
def test_redact_wxid() -> None:
    """微信号 wxid_xxx。"""
    r = redact("加我 wxid_abc123def456ghi")
    assert "wxid_abc123def456ghi" not in r.redacted_text


@pytest.mark.unit
def test_restore_roundtrip() -> None:
    """还原: 占位符能被还原回原文。"""
    original = "联系 13812345678 或 test@example.com"
    r = redact(original)
    # 脱敏后原文不可见
    assert "13812345678" not in r.redacted_text
    assert "test@example.com" not in r.redacted_text
    # 还原后等于原文
    restored = restore(r.redacted_text, r.redaction_map)
    assert restored == original


@pytest.mark.unit
def test_empty_text() -> None:
    """空文本不崩。"""
    r = redact("")
    assert r.redacted_text == ""
    assert r.redaction_count == 0


@pytest.mark.unit
def test_no_pii_unchanged() -> None:
    """无敏感信息的文本不变。"""
    text = "明天10点开会,记得带报告"
    r = redact(text)
    assert r.redacted_text == text
    assert r.redaction_count == 0


@pytest.mark.unit
def test_policy_disable_categories() -> None:
    """策略: 关闭某类脱敏。"""
    policy = PIIPolicy(redact_phone=False, redact_email=True)
    r = redact("13812345678 test@example.com", policy=policy)
    # 手机号保留
    assert "13812345678" in r.redacted_text
    # 邮箱脱敏
    assert "test@example.com" not in r.redacted_text


@pytest.mark.unit
def test_multiple_pii_counted_separately() -> None:
    """多条同类型 PII 各自占位。"""
    r = redact("联系 13812345678 或 13912345678")
    assert r.redaction_count == 2
    assert "[REDACTED:PHONE:1]" in r.redacted_text
    assert "[REDACTED:PHONE:2]" in r.redacted_text


@pytest.mark.unit
def test_url_query_redaction() -> None:
    """URL query 参数值脱敏 (key 保留)。"""
    r = redact("打开 https://example.com/path?token=secret123&user=u1")
    assert "secret123" not in r.redacted_text
    # key 应保留 (LLM 需要知道是什么参数)
    assert "token" in r.redacted_text
