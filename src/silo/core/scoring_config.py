"""重要度评分的可配置参数 (R1 新增)。

v1 的 :mod:`importance.py` 把所有阈值、信号权重、正则都硬编码在函数体里,
导致:
1. 调优必须改源码
2. 不同语言 (zh/en) 不能复用同一套打分骨架
3. 测试无法注入边界值

v2 把可调项抽到 :class:`ScoringConfig`, 让 :class:`AnalysisConfig` 持有一份,
支持配置文件覆盖。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(slots=True)
class SignalPatterns:
    """匹配正则。语言无关的骨架 + 语言相关实例。

    每个字段是 :class:`re.Pattern`; 默认是中文模式, 英文模式由
    :func:`english_patterns` / :func:`chinese_patterns` 工厂构造。
    """

    # 正向信号
    at_mention: re.Pattern[str] = field(default_factory=lambda: re.compile(r"@\S+"))
    authority: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))  # 默认不匹配
    deadline: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))
    action: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))

    # 负向信号
    ad: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))
    fragment: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))
    link_only: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))
    system_msg: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))
    emoji_only: re.Pattern[str] = field(default_factory=lambda: re.compile(r"$^"))


def chinese_patterns() -> SignalPatterns:
    """中文信号模式 (与 v1 默认一致)。"""
    return SignalPatterns(
        at_mention=re.compile(r"@(?:[A-Za-z\u4e00-\u9fa5][\w\u4e00-\u9fa5]{0,20})"),
        authority=re.compile(
            r"老师|导员|辅导员|教授|主任|院长|书记|班长|组长|经理|老板|教练|师父|师傅"
        ),
        deadline=re.compile(
            r"(今天|明天|后天|本周|下周|这周|周五|周一|周二|周三|周四|周六|周日|"
            r"月底|年底|\d{1,2}月\d{1,2}日|\d{1,2}号|截止|deadline|最后期限|"
            r"上午|下午|晚上|\d{1,2}点|\d{1,2}:\d{2})"
        ),
        action=re.compile(
            r"(提交|上交|交一下|发给|发送|回复|确认|完成|做准备|准备|带上|填写|填一下|"
            r"报名|注册|上传|下载|打印|签字|签一下|检查|修改|更新|联系我|通知大家|"
            r"记得去|别忘了|赶紧去|尽快|开会|开个会|会议)"
        ),
        ad=re.compile(
            r"(狂欢|促销|优惠|折扣|秒杀|抢购|福利|红包|抽奖|免费领|点击链接|关注公众号|扫码)"
        ),
        fragment=re.compile(
            r"^(好[的啊呢]?|嗯+|行|收到|知道[了啦]?|明白|了解|ok|OK|好|是的|对|嗯嗯|哈哈|"
            r"66+|牛|厉害|👍|✅|🙏)\s*[！!。~]*$"
        ),
        link_only=re.compile(
            r"^https?://\S+$|^[\w\.\-]+\.(com|cn|org|net|io|dev|me|top|xyz|info|biz)\S*$",
            re.IGNORECASE,
        ),
        system_msg=re.compile(r"^(你已添加|以上是打招呼|撤回了一条|拍了拍|开启了朋友验证)"),
        emoji_only=re.compile(r"^(\[表情\]|\[图片\]|\[语音\]|\[视频\]|\[动画表情\])\s*$"),
    )


def english_patterns() -> SignalPatterns:
    """英文信号模式 (R1 新增, R2 完善)。"""
    return SignalPatterns(
        at_mention=re.compile(r"@(\w+)"),
        authority=re.compile(
            r"\b(teacher|professor|boss|manager|director|coach|advisor|supervisor)\b",
            re.IGNORECASE,
        ),
        deadline=re.compile(
            r"\b(today|tomorrow|tonight|this week|next week|monday|tuesday|wednesday|"
            r"thursday|friday|saturday|sunday|deadline|due by|by end of|eod|eow)\b",
            re.IGNORECASE,
        ),
        action=re.compile(
            r"\b(submit|send|reply|confirm|finish|prepare|bring|fill|sign up|register|"
            r"upload|download|print|sign|check|review|update|remind|don'?t forget)\b",
            re.IGNORECASE,
        ),
        ad=re.compile(
            r"\b(sale|discount|promo|deal|coupon|free gift|click here|follow us)\b",
            re.IGNORECASE,
        ),
        fragment=re.compile(
            r"^(ok|okay|sure|yes|yeah|no|nope|got it|thanks?|lol|haha|👍|✅|🙏)\s*[!.?]*$",
            re.IGNORECASE,
        ),
        link_only=re.compile(
            r"^https?://\S+$|^[\w\.\-]+\.(com|cn|org|net|io|dev|me|top|xyz|info|biz)\S*$",
            re.IGNORECASE,
        ),
        system_msg=re.compile(r"^(added |greeting |recalled |poked)"),
        emoji_only=re.compile(r"^(\[emoji\]|\[image\]|\[voice\]|\[video\])\s*$", re.IGNORECASE),
    )


@dataclass(slots=True)
class ScoringConfig:
    """重要度评分的所有可调参数。

    所有权重/阈值的默认值与 v1 一致, 保证不破坏现有行为;
    通过 :class:`AnalysisConfig.scoring` 字段开放给用户。
    """

    # 门槛
    chat_analyze_threshold: float = 10.0
    msg_analyze_threshold: float = 25.0

    # 基础分倍率 (chat_weight * factor)
    chat_weight_factor: float = 0.3

    # 正向信号加分
    at_mention_bonus: float = 40.0
    authority_bonus: float = 25.0
    deadline_bonus: float = 20.0
    action_bonus: float = 10.0
    question_bonus: float = 8.0

    # 负向信号扣分
    link_only_penalty: float = 40.0
    ad_penalty: float = 30.0
    dismiss_pattern_penalty: float = 35.0
    long_text_penalty: float = 15.0
    long_text_threshold: int = 400

    # 强负信号 (返回 0) 的长度阈值
    ad_short_threshold: int = 80
    min_text_length: int = 2  # 太短直接 0 分

    # 反馈学习
    dismiss_delta: float = -5.0
    done_delta: float = 3.0
    dismiss_pattern_len: int = 12  # 提取的特征串长度

    # 发送人可信度衰减 (trust_score 0.0=完全不可信, 1.0=完全可信)
    # 最终分 = 原始分 * (sender_trust_min_factor + (1-min_factor) * trust)
    # trust=0.0 → factor=0.3 (大幅衰减); trust=1.0 → factor=1.0 (不衰减);
    # trust=0.5 (默认中性) → factor=0.65
    sender_trust_min_factor: float = 0.3
    sender_trust_neutral: float = 0.5  # 默认中性 (无反馈数据)

    # 信号正则 (语言相关)
    patterns: SignalPatterns = field(default_factory=chinese_patterns)

    @classmethod
    def for_language(cls, language: str) -> ScoringConfig:
        """按语言构造默认配置。"""
        if language.startswith("en"):
            return cls(patterns=english_patterns())
        return cls()  # 中文默认


__all__ = [
    "ScoringConfig",
    "SignalPatterns",
    "chinese_patterns",
    "english_patterns",
]
