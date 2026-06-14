"""PII 脱敏 (R2 新增)。

启用云端 LLM 时, 消息内容会离开本机。我们承诺"隐私优先", 因此必须在发往
云端前对敏感信息做脱敏处理 (替换为占位符), 同时保留语义供 LLM 理解。

脱敏项:
    - 手机号 (中国大陆 11 位 / 带 +86)
    - 邮箱
    - 身份证号 (18 位)
    - 银行卡号 (16-19 位连续数字)
    - IP 地址
    - 微信号 wxid_xxx / wxid_xxxxxxxxxxxxx
    - URL 中的查询参数 (可能含 token/session)

设计要点:
    1. **可还原**: 维护 ``redaction_map``, 调用方可选地用 :func:`restore`
       把响应里的占位符还原 (本地保留原文)
    2. **可配置**: :class:`PIIPolicy` 允许关闭某类脱敏 (如调试时)
    3. **本地不下发**: 本地 LLM (Ollama/LM Studio) 不脱敏, 全程原样
    4. **测试覆盖**: 每个模式都有 golden 测试
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# 正则模式 (顺序敏感: 先匹配长的再匹配短的, 避免互相干扰)
_RE_PHONE = re.compile(r"(?<!\d)(?:\+?86[-\s]?)?1[3-9]\d{9}(?!\d)")
_RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,253}\.[A-Za-z]{2,24}\b")
_RE_ID_CARD = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_RE_BANK_CARD = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
_RE_IP = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_RE_WXID = re.compile(r"\bwxid_[a-zA-Z0-9_]{6,}\b")
_RE_URL_QUERY = re.compile(r"([\?&])([A-Za-z0-9_\-]+)=([^\s&]+)")


@dataclass(slots=True)
class PIIPolicy:
    """脱敏策略 (可配置)。"""

    redact_phone: bool = True
    redact_email: bool = True
    redact_id_card: bool = True
    redact_bank_card: bool = True
    redact_ip: bool = True
    redact_wxid: bool = True
    redact_url_query: bool = True


@dataclass(slots=True)
class RedactionResult:
    """单次脱敏的结果。"""

    redacted_text: str
    #: 占位符 → 原文的映射 (供 :func:`restore` 用)
    redaction_map: dict[str, str] = field(default_factory=dict)

    @property
    def redaction_count(self) -> int:
        return len(self.redaction_map)


def redact(text: str, *, policy: PIIPolicy | None = None) -> RedactionResult:
    """对文本做 PII 脱敏, 返回脱敏后文本 + 还原映射。

    Args:
        text: 原始文本
        policy: 脱敏策略 (None 用默认全开)

    Returns:
        :class:`RedactionResult`。
    """
    if not text:
        return RedactionResult(redacted_text=text)

    policy = policy or PIIPolicy()
    redaction_map: dict[str, str] = {}
    counter = [0]  # 闭包可变

    def _replace(match: re.Match[str], category: str) -> str:
        original = match.group(0)
        # 已经被前面规则替换过的不重复替换
        if original.startswith("[REDACTED"):
            return original
        counter[0] += 1
        placeholder = f"[REDACTED:{category}:{counter[0]}]"
        redaction_map[placeholder] = original
        return placeholder

    result = text
    # 顺序: 身份证 (18 位) 先于手机号 (11 位) 先于银行卡, 避免部分匹配
    if policy.redact_id_card:
        result = _RE_ID_CARD.sub(lambda m: _replace(m, "IDCARD"), result)
    if policy.redact_phone:
        result = _RE_PHONE.sub(lambda m: _replace(m, "PHONE"), result)
    if policy.redact_bank_card:
        result = _RE_BANK_CARD.sub(lambda m: _replace(m, "BANKCARD"), result)
    if policy.redact_email:
        result = _RE_EMAIL.sub(lambda m: _replace(m, "EMAIL"), result)
    if policy.redact_ip:
        result = _RE_IP.sub(lambda m: _replace(m, "IP"), result)
    if policy.redact_wxid:
        result = _RE_WXID.sub(lambda m: _replace(m, "WXID"), result)
    if policy.redact_url_query:
        # URL query 只脱敏 value, 不动 key (LLM 需要知道是什么参数)
        def _url_repl(m: re.Match[str]) -> str:
            sep = m.group(1)  # ? 或 &
            param_name = m.group(2)  # 参数名 (如 token / user)
            val = m.group(3)  # 参数值 (敏感)
            counter[0] += 1
            placeholder = f"[REDACTED:URL:{counter[0]}]"
            redaction_map[placeholder] = val
            return f"{sep}{param_name}=redacted"

        result = _RE_URL_QUERY.sub(_url_repl, result)

    return RedactionResult(redacted_text=result, redaction_map=redaction_map)


def restore(text: str, redaction_map: dict[str, str]) -> str:
    """把脱敏后的占位符还原回原文 (本地展示用)。"""
    if not text or not redaction_map:
        return text
    result = text
    for placeholder, original in redaction_map.items():
        result = result.replace(placeholder, original)
    return result


__all__ = [
    "PIIPolicy",
    "RedactionResult",
    "redact",
    "restore",
]
