"""生成 eval golden set (200+ 样本, 4 类分桶)。

4 类:
- 误报 (fp_*): expected_todos=[] (闲聊/广告/新闻/反问/别人对话)
- 漏报 (fn_*): expected_todos 有 1+ (短消息/无截止/紧急催促)
- 标题 (title_*): expected 带 core_action (长句/客套/主语)
- 截止 (due_*): expected 带 due_hint_contains (相对/绝对/时段)
"""
import json
import random
from pathlib import Path

random.seed(42)  # 可重现

OUT = Path(__file__).resolve().parent.parent / "tests" / "eval" / "golden" / "messages.jsonl"
OUT.parent.mkdir(parents=True, exist_ok=True)

BASE_TS = 1700000000


def case(id_, chat_display, is_group, messages, expected_todos):
    return {
        "id": id_,
        "language": "zh-CN",
        "chat_display": chat_display,
        "is_group": is_group,
        "messages": [
            {"sender": m[0], "text": m[1], "ts": BASE_TS + i * 60}
            for i, m in enumerate(messages)
        ],
        "expected_todos": expected_todos,
    }


cases = []

# ============================================================================
# 类别 1: 误报场景 (expected_todos=[]) — 50 条
# ============================================================================

FALSE_POSITIVES = [
    # 闲聊/碎片
    ("闲聊群", True, [("张三", "今天天气真好")]),
    ("闲聊群", True, [("李四", "哈哈哈")]),
    ("闲聊群", True, [("王五", "666")]),
    ("闲聊群", True, [("赵六", "牛啊")]),
    ("闲聊群", True, [("张三", "好厉害")]),
    ("闲聊群", True, [("李四", "确实")]),
    ("闲聊群", True, [("王五", "嗯嗯")]),
    ("闲聊群", True, [("赵六", "好的好的")]),
    ("闲聊群", True, [("张三", "周末愉快")]),
    ("闲聊群", True, [("李四", "大家周末愉快")]),
    # 广告/营销
    ("群聊", True, [("机器人", "9.9元喝双杯")]),
    ("群聊", True, [("机器人", "狂欢来啦")]),
    ("群聊", True, [("机器人", "点击链接领取福利")]),
    ("群聊", True, [("机器人", "扫码关注公众号")]),
    ("群聊", True, [("机器人", "限时秒杀 抢购")]),
    ("群聊", True, [("机器人", "免费领取红包")]),
    ("群聊", True, [("机器人", "双11优惠打折")]),
    ("群聊", True, [("机器人", "转发抽奖")]),
    # 别人之间的对话 (@别人)
    ("工作群", True, [("张三", "@李四 你看了吗")]),
    ("工作群", True, [("张三", "@李四 觉得怎么样")]),
    ("工作群", True, [("王五", "@李四 帮我看下这个")]),
    ("工作群", True, [("赵六", "@李四 你那边进度如何")]),
    # 反问/商量 (通常不是待办)
    ("私聊", False, [("张三", "你能帮我问一下吗")]),
    ("私聊", False, [("张三", "可以帮我个忙吗")]),
    ("私聊", False, [("张三", "能不能帮我看看")]),
    ("私聊", False, [("张三", "你有空吗")]),
    ("私聊", False, [("张三", "在吗")]),
    # 自述 (别人的安排, 不是我的待办)
    ("群聊", True, [("张三", "下周考抽代")]),
    ("群聊", True, [("李四", "我想借500块")]),
    ("群聊", True, [("王五", "我今天要去医院")]),
    ("群聊", True, [("赵六", "我明天回老家")]),
    # 新闻/信息同步
    ("群聊", True, [("张三", "分享一篇文章给你看")]),
    ("群聊", True, [("张三", "这个视频不错")]),
    ("群聊", True, [("张三", "xx公司上市了")]),
    ("群聊", True, [("张三", "朋友圈点赞")]),
    # 已完成/已读
    ("群聊", True, [("张三", "已完成")]),
    ("群聊", True, [("张三", "收到")]),
    ("群聊", True, [("张三", "已读")]),
    ("群聊", True, [("张三", "好的收到")]),
    # 撤回/系统
    ("群聊", True, [("系统", "撤回了一条消息")]),
    ("群聊", True, [("系统", "以上是打招呼的问候")]),
    # 纯表情
    ("群聊", True, [("张三", "[图片]")]),
    ("群聊", True, [("张三", "[表情]")]),
    # 转发文章
    ("群聊", True, [("张三", "转发: 10个提升效率的方法")]),
    # 投票/红包
    ("群聊", True, [("张三", "发红包啦")]),
    ("群聊", True, [("张三", "投票开始")]),
    # 闲聊长句
    ("群聊", True, [("张三", "昨天看了个电影挺好看的, 讲的是一个人去旅行的故事")]),
    ("群聊", True, [("张三", "今天的午饭真难吃, 下次不点这家了")]),
]

for i, (chat, is_group, msgs) in enumerate(FALSE_POSITIVES, 1):
    cases.append(case(f"fp_{i:03d}", chat, is_group, msgs, []))

# ============================================================================
# 类别 2: 漏报场景 (expected_todos 有 1+) — 50 条
# ============================================================================

FALSE_NEGATIVES = [
    # 短消息 (动作词, 私聊)
    ("私聊", False, [("张三", "记得打卡")], [{"title_contains": "打卡", "priority_le": 2}]),
    ("私聊", False, [("张三", "别忘了带钥匙")], [{"title_contains": "钥匙", "priority_le": 2}]),
    ("私聊", False, [("张三", "帮忙转发一下")], [{"title_contains": "转发", "priority_le": 2}]),
    ("私聊", False, [("张三", "把文件整理一下")], [{"title_contains": "整理", "priority_le": 2}]),
    ("私聊", False, [("张三", "请确认一下")], [{"title_contains": "确认", "priority_le": 2}]),
    ("私聊", False, [("张三", "你帮我看下这个文档")], [{"title_contains": "看", "priority_le": 2}]),
    ("私聊", False, [("张三", "签到")], [{"title_contains": "签到", "priority_le": 2}]),
    ("私聊", False, [("张三", "缴费")], [{"title_contains": "缴费", "priority_le": 2}]),
    ("私聊", False, [("张三", "报名")], [{"title_contains": "报名", "priority_le": 2}]),
    ("私聊", False, [("张三", "提交报告")], [{"title_contains": "提交", "priority_le": 2}]),
    # 动作词 + 截止
    ("私聊", False, [("张三", "明天上午把报告发我")], [{"title_contains": "发", "priority_le": 2, "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "周五前提交报名表")], [{"title_contains": "提交", "priority_le": 2, "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "请今晚8点开会")], [{"title_contains": "开会", "priority_le": 2, "due_hint_contains": "今晚"}]),
    ("私聊", False, [("张三", "周五前交作业")], [{"title_contains": "交", "priority_le": 2, "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "下周一前完成复盘")], [{"title_contains": "完成", "priority_le": 2, "due_hint_contains": "下周一"}]),
    # 紧急催促
    ("私聊", False, [("张三", "能不能快点交")], [{"title_contains": "交", "priority_le": 1}]),
    ("私聊", False, [("张三", "赶紧回复")], [{"title_contains": "回复", "priority_le": 1}]),
    ("私聊", False, [("张三", "尽快发我")], [{"title_contains": "发", "priority_le": 1}]),
    ("私聊", False, [("张三", "领导催你赶紧回复")], [{"title_contains": "回复", "priority_le": 1}]),
    ("私聊", False, [("张三", "马上提交")], [{"title_contains": "提交", "priority_le": 1}]),
    # @所有人 = @我
    ("工作群", True, [("@所有人", "明天9点开会")], [{"title_contains": "开会", "priority_le": 2}]),
    ("工作群", True, [("@全体成员", "周五前提交报名表")], [{"title_contains": "提交", "priority_le": 2}]),
    ("工作群", True, [("@所有人", "请回复是否参加")], [{"title_contains": "回复", "priority_le": 2}]),
    # @我 + 强定向
    ("工作群", True, [("@我", "看一下这个")], [{"title_contains": "看", "priority_le": 2}]),
    ("工作群", True, [("@我", "把合同发给我")], [{"title_contains": "发", "priority_le": 2}]),
    ("工作群", True, [("@我", "确认一下数据")], [{"title_contains": "确认", "priority_le": 2}]),
    # 私聊强定向
    ("私聊", False, [("张三", "把文件发我")], [{"title_contains": "发", "priority_le": 2}]),
    ("私聊", False, [("张三", "贴给我看看")], [{"title_contains": "贴", "priority_le": 2}]),
    ("私聊", False, [("张三", "整理一下材料")], [{"title_contains": "整理", "priority_le": 2}]),
    # 祈使句开头
    ("私聊", False, [("张三", "请明天前交房租")], [{"title_contains": "交", "priority_le": 2}]),
    ("私聊", False, [("张三", "记得明天回来吃饭")], [{"title_contains": "吃饭", "priority_le": 3}]),
    ("私聊", False, [("张三", "别忘了带伞")], [{"title_contains": "伞", "priority_le": 2}]),
    # 否定词的例外 (别忘了 → 仍是)
    ("私聊", False, [("张三", "别忘了明天交房租")], [{"title_contains": "交", "priority_le": 2}]),
    # @我 + 截止
    ("工作群", True, [("@我", "周五前完成代码review")], [{"title_contains": "完成", "priority_le": 2}]),
    ("工作群", True, [("@我", "明天提交PR")], [{"title_contains": "提交", "priority_le": 2}]),
    # 开会系列
    ("工作群", True, [("@所有人", "今天下午3点开个会")], [{"title_contains": "开会", "priority_le": 2}]),
    ("私聊", False, [("张三", "开个会讨论一下")], [{"title_contains": "开会", "priority_le": 2}]),
    # 答复/确认类
    ("私聊", False, [("张三", "回复一下客户邮件")], [{"title_contains": "回复", "priority_le": 2}]),
    ("私聊", False, [("张三", "确认出席名单")], [{"title_contains": "确认", "priority_le": 2}]),
    # 上传/下载
    ("私聊", False, [("张三", "把文档上传到群里")], [{"title_contains": "上传", "priority_le": 2}]),
    # 签到/打卡
    ("工作群", True, [("@所有人", "记得打卡")], [{"title_contains": "打卡", "priority_le": 2}]),
    # 缴费/报名
    ("私聊", False, [("张三", "明天前缴费")], [{"title_contains": "缴费", "priority_le": 2}]),
    ("私聊", False, [("张三", "报名截止前提交")], [{"title_contains": "报名", "priority_le": 2}]),
    # 修改/更新
    ("私聊", False, [("张三", "更新一下文档")], [{"title_contains": "更新", "priority_le": 2}]),
    ("私聊", False, [("张三", "修改报告里的数据")], [{"title_contains": "修改", "priority_le": 2}]),
    # 转发/合并
    ("私聊", False, [("张三", "把PR合并到主分支")], [{"title_contains": "合并", "priority_le": 2}]),
    # 检查/审核
    ("私聊", False, [("张三", "审核一下报销单")], [{"title_contains": "审核", "priority_le": 2}]),
    # 归还/领取
    ("私聊", False, [("张三", "归还借的书")], [{"title_contains": "归还", "priority_le": 2}]),
    ("私聊", False, [("张三", "领取快递")], [{"title_contains": "领取", "priority_le": 2}]),
]

for i, (chat, is_group, msgs, expected) in enumerate(FALSE_NEGATIVES, 1):
    cases.append(case(f"fn_{i:03d}", chat, is_group, msgs, expected))

# ============================================================================
# 类别 3: 标题场景 (core_action) — 50 条
# ============================================================================

TITLE_CASES = [
    # 长句 → 应抽核心动作
    ("私聊", False, [("张三", "明天上午10点前把月报发给领导")], [{"title_contains": "月报", "core_action": "提交|发|报"}]),
    ("私聊", False, [("张三", "请麻烦提交季度报告")], [{"title_contains": "报告", "core_action": "提交"}]),
    ("私聊", False, [("张三", "你帮我看下文档")], [{"title_contains": "看", "core_action": "看|查"}]),
    ("私聊", False, [("张三", "记得回复客户邮件")], [{"title_contains": "回复", "core_action": "回复"}]),
    ("私聊", False, [("张三", "麻烦确认一下会议时间")], [{"title_contains": "确认", "core_action": "确认"}]),
    ("私聊", False, [("张三", "请把报销单整理好")], [{"title_contains": "整理", "core_action": "整理"}]),
    ("私聊", False, [("张三", "别忘了带上身份证")], [{"title_contains": "带", "core_action": "带"}]),
    ("私聊", False, [("张三", "周五前完成设计稿")], [{"title_contains": "完成", "core_action": "完成"}]),
    ("私聊", False, [("张三", "记得签到")], [{"title_contains": "签到", "core_action": "签到"}]),
    ("私聊", False, [("张三", "记得打卡")], [{"title_contains": "打卡", "core_action": "打卡"}]),
    # 客套词
    ("私聊", False, [("张三", "请提交月报")], [{"title_contains": "月报", "core_action": "提交"}]),
    ("私聊", False, [("张三", "麻烦回复一下")], [{"title_contains": "回复", "core_action": "回复"}]),
    ("私聊", False, [("张三", "记得确认")], [{"title_contains": "确认", "core_action": "确认"}]),
    # 主语
    ("私聊", False, [("张三", "你帮我看看文档")], [{"title_contains": "看", "core_action": "看|查"}]),
    ("私聊", False, [("张三", "你来负责这个项目")], [{"title_contains": "负责", "core_action": "负责"}]),
    # 多动作
    ("私聊", False, [("张三", "提交报告并回复确认")], [{"title_contains": "提交", "core_action": "提交"}]),
    # 紧急 + 动作
    ("私聊", False, [("张三", "赶紧回复领导")], [{"title_contains": "回复", "core_action": "回复"}]),
    ("私聊", False, [("张三", "尽快提交申请")], [{"title_contains": "提交", "core_action": "提交"}]),
    # @我 + 动作
    ("工作群", True, [("@我", "回复一下客户")], [{"title_contains": "回复", "core_action": "回复"}]),
    ("工作群", True, [("@我", "提交季度报告")], [{"title_contains": "提交", "core_action": "提交"}]),
    # 截止 + 动作
    ("私聊", False, [("张三", "明天前交报告")], [{"title_contains": "交", "core_action": "交|提交"}]),
    ("私聊", False, [("张三", "周五前发我")], [{"title_contains": "发", "core_action": "发|发送"}]),
    # 开会
    ("工作群", True, [("@所有人", "明天开会")], [{"title_contains": "开会", "core_action": "开会"}]),
    ("私聊", False, [("张三", "下午开个会")], [{"title_contains": "开会", "core_action": "开会"}]),
    # 报名/缴费
    ("私聊", False, [("张三", "报名培训")], [{"title_contains": "报名", "core_action": "报名"}]),
    ("私聊", False, [("张三", "缴费截止前")], [{"title_contains": "缴费", "core_action": "缴费"}]),
    # 上传/下载
    ("私聊", False, [("张三", "上传文件到网盘")], [{"title_contains": "上传", "core_action": "上传"}]),
    # 打印/签字
    ("私聊", False, [("张三", "打印合同签字")], [{"title_contains": "打印", "core_action": "打印|签"}]),
    # 检查/修改
    ("私聊", False, [("张三", "检查报告错误")], [{"title_contains": "检查", "core_action": "检查"}]),
    ("私聊", False, [("张三", "修改设计方案")], [{"title_contains": "修改", "core_action": "修改"}]),
    # 更新/同步
    ("私聊", False, [("张三", "更新项目进度")], [{"title_contains": "更新", "core_action": "更新"}]),
    ("私聊", False, [("张三", "同步给团队")], [{"title_contains": "同步", "core_action": "同步"}]),
    # 转发/合并
    ("私聊", False, [("张三", "转发给客户")], [{"title_contains": "转发", "core_action": "转发"}]),
    ("私聊", False, [("张三", "合并代码到主干")], [{"title_contains": "合并", "core_action": "合并"}]),
    # 审核/审批
    ("私聊", False, [("张三", "审批请假单")], [{"title_contains": "审批", "core_action": "审批"}]),
    ("私聊", False, [("张三", "审核财务报表")], [{"title_contains": "审核", "core_action": "审核"}]),
    # 归还/领取
    ("私聊", False, [("张三", "归还图书")], [{"title_contains": "归还", "core_action": "归还"}]),
    ("私聊", False, [("张三", "领取办公用品")], [{"title_contains": "领取", "core_action": "领取"}]),
    # 短动作
    ("私聊", False, [("张三", "交一下房租")], [{"title_contains": "交", "core_action": "交"}]),
    ("私聊", False, [("张三", "发我看看")], [{"title_contains": "发", "core_action": "发"}]),
    # 复合
    ("私聊", False, [("张三", "提交月报给领导")], [{"title_contains": "月报", "core_action": "提交"}]),
    ("私聊", False, [("张三", "回复邮件确认时间")], [{"title_contains": "回复", "core_action": "回复"}]),
    # 请/记得 开头
    ("私聊", False, [("张三", "请回复客户问题")], [{"title_contains": "回复", "core_action": "回复"}]),
    ("私聊", False, [("张三", "记得提交周报")], [{"title_contains": "提交", "core_action": "提交"}]),
    # 紧急 + 长
    ("私聊", False, [("张三", "尽快把季度报告发给整个团队")], [{"title_contains": "报告", "core_action": "发|提交"}]),
    # 群聊 @所有人 + 动作
    ("工作群", True, [("@所有人", "提交月度总结")], [{"title_contains": "提交", "core_action": "提交"}]),
    ("工作群", True, [("@全体成员", "回复确认出席")], [{"title_contains": "回复", "core_action": "回复"}]),
    # 私聊 + 强定向
    ("私聊", False, [("张三", "把合同发给我")], [{"title_contains": "发", "core_action": "发|发送"}]),
    ("私聊", False, [("张三", "贴给我看看")], [{"title_contains": "贴", "core_action": "贴"}]),
    # 其他
    ("私聊", False, [("张三", "整理一下桌面文件")], [{"title_contains": "整理", "core_action": "整理"}]),
    ("私聊", False, [("张三", "确认订单信息")], [{"title_contains": "确认", "core_action": "确认"}]),
    ("私聊", False, [("张三", "带上会议资料")], [{"title_contains": "带", "core_action": "带"}]),
]

for i, (chat, is_group, msgs, expected) in enumerate(TITLE_CASES, 1):
    cases.append(case(f"title_{i:03d}", chat, is_group, msgs, expected))

# ============================================================================
# 类别 4: 截止场景 (due_hint_contains) — 50 条
# ============================================================================

DUE_CASES = [
    # 相对时间
    ("私聊", False, [("张三", "明天前交报告")], [{"title_contains": "交", "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "后天截止")], [{"title_contains": "截止", "due_hint_contains": "后天"}]),
    ("私聊", False, [("张三", "下周完成")], [{"title_contains": "完成", "due_hint_contains": "下周"}]),
    ("私聊", False, [("张三", "今晚前回复")], [{"title_contains": "回复", "due_hint_contains": "今晚"}]),
    ("私聊", False, [("张三", "今天交")], [{"title_contains": "交", "due_hint_contains": "今天"}]),
    # 星期
    ("私聊", False, [("张三", "周五前提交")], [{"title_contains": "提交", "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "下周一开会")], [{"title_contains": "开会", "due_hint_contains": "下周一"}]),
    ("私聊", False, [("张三", "周三前确认")], [{"title_contains": "确认", "due_hint_contains": "周三"}]),
    ("私聊", False, [("张三", "周五截止报名")], [{"title_contains": "报名", "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "周日前交")], [{"title_contains": "交", "due_hint_contains": "周日"}]),
    # 时段
    ("私聊", False, [("张三", "明天上午10点开会")], [{"title_contains": "开会", "due_hint_contains": "明天上午"}]),
    ("私聊", False, [("张三", "今天下午3点前提交")], [{"title_contains": "提交", "due_hint_contains": "下午"}]),
    ("私聊", False, [("张三", "今晚8点前回复")], [{"title_contains": "回复", "due_hint_contains": "今晚"}]),
    ("私聊", False, [("张三", "明天上午交")], [{"title_contains": "交", "due_hint_contains": "明天上午"}]),
    ("私聊", False, [("张三", "下午5点前完成")], [{"title_contains": "完成", "due_hint_contains": "下午"}]),
    # 具体时刻
    ("私聊", False, [("张三", "10:30前回复")], [{"title_contains": "回复", "due_hint_contains": "10"}]),
    ("私聊", False, [("张三", "15点前提交")], [{"title_contains": "提交", "due_hint_contains": "15"}]),
    ("私聊", False, [("张三", "8点半开会")], [{"title_contains": "开会", "due_hint_contains": "8"}]),
    # 绝对日期
    ("私聊", False, [("张三", "12月25日前交")], [{"title_contains": "交", "due_hint_contains": "12月25"}]),
    ("私聊", False, [("张三", "1月15日截止")], [{"title_contains": "截止", "due_hint_contains": "1月15"}]),
    ("私聊", False, [("张三", "3月1日报名")], [{"title_contains": "报名", "due_hint_contains": "3月1"}]),
    ("私聊", False, [("张三", "6月30日完成")], [{"title_contains": "完成", "due_hint_contains": "6月30"}]),
    # 月底/年底
    ("私聊", False, [("张三", "月底前提交")], [{"title_contains": "提交", "due_hint_contains": "月底"}]),
    ("私聊", False, [("张三", "年底前完成")], [{"title_contains": "完成", "due_hint_contains": "年底"}]),
    ("私聊", False, [("张三", "月底缴费")], [{"title_contains": "缴费", "due_hint_contains": "月底"}]),
    # eod
    ("私聊", False, [("张三", "eod前回复")], [{"title_contains": "回复", "due_hint_contains": "eod"}]),
    # 英文
    ("私聊", False, [("John", "submit by friday")], [{"title_contains": "submit", "due_hint_contains": "friday"}]),
    ("私聊", False, [("John", "reply by tomorrow")], [{"title_contains": "reply", "due_hint_contains": "tomorrow"}]),
    ("私聊", False, [("John", "due today")], [{"title_contains": "due", "due_hint_contains": "today"}]),
    # 多截止词
    ("私聊", False, [("张三", "本周五前提交月报")], [{"title_contains": "提交", "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "下周五开会")], [{"title_contains": "开会", "due_hint_contains": "下周五"}]),
    ("私聊", False, [("张三", "这周三确认")], [{"title_contains": "确认", "due_hint_contains": "周三"}]),
    # 群聊 + 截止
    ("工作群", True, [("@所有人", "明天9点开会")], [{"title_contains": "开会", "due_hint_contains": "明天"}]),
    ("工作群", True, [("@所有人", "周五前提交报名表")], [{"title_contains": "提交", "due_hint_contains": "周五"}]),
    ("工作群", True, [("@我", "下周前完成")], [{"title_contains": "完成", "due_hint_contains": "下周"}]),
    # 私聊 + 截止 + 强定向
    ("私聊", False, [("张三", "明天前把文件发我")], [{"title_contains": "发", "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "周五前贴给我")], [{"title_contains": "贴", "due_hint_contains": "周五"}]),
    # 紧急 + 截止
    ("私聊", False, [("张三", "今天必须交")], [{"title_contains": "交", "due_hint_contains": "今天"}]),
    ("私聊", False, [("张三", "明天前必须回复")], [{"title_contains": "回复", "due_hint_contains": "明天"}]),
    # 复合
    ("私聊", False, [("张三", "明天上午10点前提交月报")], [{"title_contains": "提交", "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "周五下午3点开会")], [{"title_contains": "开会", "due_hint_contains": "周五"}]),
    ("私聊", False, [("张三", "下周三前完成设计")], [{"title_contains": "完成", "due_hint_contains": "下周"}]),
    # 开会系列
    ("工作群", True, [("@所有人", "明天下午2点开周会")], [{"title_contains": "开会", "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "今晚8点视频会议")], [{"title_contains": "会议", "due_hint_contains": "今晚"}]),
    # 缴费/报名 + 截止
    ("私聊", False, [("张三", "月底前缴费")], [{"title_contains": "缴费", "due_hint_contains": "月底"}]),
    ("私聊", False, [("张三", "周五前报名")], [{"title_contains": "报名", "due_hint_contains": "周五"}]),
    # 审核/审批 + 截止
    ("私聊", False, [("张三", "明天前审核完")], [{"title_contains": "审核", "due_hint_contains": "明天"}]),
    ("私聊", False, [("张三", "本周前审批")], [{"title_contains": "审批", "due_hint_contains": "本周"}]),
    # 回复 + 截止
    ("私聊", False, [("张三", "今天前回复客户")], [{"title_contains": "回复", "due_hint_contains": "今天"}]),
    # 上传 + 截止
    ("私聊", False, [("张三", "明天前上传文件")], [{"title_contains": "上传", "due_hint_contains": "明天"}]),
    # 检查 + 截止
    ("私聊", False, [("张三", "周五前检查完")], [{"title_contains": "检查", "due_hint_contains": "周五"}]),
    # 修改 + 截止
    ("私聊", False, [("张三", "下周前修改好")], [{"title_contains": "修改", "due_hint_contains": "下周"}]),
]

for i, (chat, is_group, msgs, expected) in enumerate(DUE_CASES, 1):
    cases.append(case(f"due_{i:03d}", chat, is_group, msgs, expected))

# ============================================================================
# 写入文件
# ============================================================================

random.shuffle(cases)  # 打乱顺序, 避免 4 类聚集影响 LLM 注意力

with OUT.open("w", encoding="utf-8") as f:
    for c in cases:
        f.write(json.dumps(c, ensure_ascii=False) + "\n")

print(f"生成 {len(cases)} 条样本 → {OUT}")
# 统计
fp = sum(1 for c in cases if c["id"].startswith("fp_"))
fn = sum(1 for c in cases if c["id"].startswith("fn_"))
title = sum(1 for c in cases if c["id"].startswith("title_"))
due = sum(1 for c in cases if c["id"].startswith("due_"))
print(f"  误报场景: {fp}")
print(f"  漏报场景: {fn}")
print(f"  标题场景: {title}")
print(f"  截止场景: {due}")
