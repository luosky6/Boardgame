"""指标字典常量（DAT-04）。口径以 docs/data/metrics.md 为准。

改口径的步骤：先改 metrics.md → 把这里对应指标的 version + 1、改说明
→ 种子（python -m seeds）时新增一行，旧版本保留。
不要在不升版本的情况下改已有说明（数据库里的旧行不会跟着变）。
"""

from dataclasses import dataclass
from datetime import date

SYS = "SYSTEM_FACT"
STAFF = "STAFF_REPORTED"
FRONT = "FRONTEND"  # 前端埋点（tracking.md），不用于业务指标

V1 = date(2026, 12, 6)
V_S13A = date(2026, 12, 7)


@dataclass(frozen=True)
class Metric:
    code: str
    name: str
    category: str  # REVENUE / TRAFFIC / GAMES / LIVE / QUALITY / OPS / MARKETING
    unit: str  # FEN / COUNT / RATIO / MINUTES / HOURS
    definition: str
    sources: tuple[str, ...] = (SYS,)
    version: int = 1
    effective_from: date = V1


METRICS: tuple[Metric, ...] = (
    # ---------- 营收与收款（metrics §3；数字取自 TXN 收入日报） ----------
    Metric(
        "revenue",
        "经营收入",
        "REVENUE",
        "FEN",
        "时长费 + 商品 + 会员卡摊销 + 团购券结算价 + 没收押金 − 优惠 − 退款；"
        "不含储值充值和售卡收款",
    ),
    Metric(
        "revenue_hourly",
        "经营收入（按小时）",
        "REVENUE",
        "FEN",
        "单个营业日内每小时的经营收入，口径同经营收入，按付清 / 收款 / 退款时刻落到小时；"
        "会员卡摊销按天计、不分到小时",
    ),
    Metric("collected", "收款", "REVENUE", "FEN", "按支付渠道统计当日确认的支付金额 − 当日退款"),
    Metric("topup", "储值充值", "REVENUE", "FEN", "当日充值本金（赠送金额单列）；不算经营收入"),
    Metric(
        "membership_sales",
        "售卡收款",
        "REVENUE",
        "FEN",
        "当日售出会员卡的收款；不算经营收入，按有效天数摊销进收入",
    ),
    Metric(
        "discounts",
        "优惠",
        "REVENUE",
        "FEN",
        "会员权益、储值折扣、赠送抵扣、团购券差价、手工改价之和（负数）",
    ),
    Metric("refunds", "退款", "REVENUE", "FEN", "经营订单退款（负数）"),
    Metric("debt_new", "新增欠款", "REVENUE", "FEN", "区间内代结账转欠款的金额"),
    Metric("debt_outstanding", "欠款余额", "REVENUE", "FEN", "全店当前未补缴的欠款"),
    Metric("wallet_balance", "储值余额", "REVENUE", "FEN", "全店当前储值本金余额"),
    # ---------- 客流与桌位（metrics §2、§4） ----------
    Metric("visits", "人次", "TRAFFIC", "COUNT", "营业日在区间内、未被移除的玩家数（含访客）"),
    Metric(
        "customers",
        "顾客数",
        "TRAFFIC",
        "COUNT",
        "这些玩家绑定过的不同用户数（解绑后仍算，不含访客）",
    ),
    Metric(
        "bind_rate", "绑定率", "TRAFFIC", "RATIO", "绑定过用户的玩家 ÷ 人次；同时是顾客数的覆盖率"
    ),
    Metric(
        "new_customers", "新客", "TRAFFIC", "COUNT", "顾客中第一次绑定玩家的营业日落在区间内的人数"
    ),
    Metric(
        "member_share",
        "会员占比",
        "TRAFFIC",
        "RATIO",
        "结账时有会员权益核销的玩家 ÷ 绑定过用户的玩家",
    ),
    Metric(
        "stay_avg_minutes",
        "平均停留",
        "TRAFFIC",
        "MINUTES",
        "玩家时长（开始 → 计费截止；还在计时的算到现在）的平均值",
    ),
    Metric("stay_median_minutes", "停留中位数", "TRAFFIC", "MINUTES", "玩家时长的中位数"),
    Metric(
        "open_hours", "可营业时长", "TRAFFIC", "HOURS", "每个营业日的营业时段 × 当前启用的桌位数"
    ),
    Metric(
        "table_util",
        "桌位利用率",
        "TRAFFIC",
        "RATIO",
        "桌位会话锁定时段与营业时段的交集之和 ÷ 可营业时长",
    ),
    Metric(
        "seat_util",
        "座位利用率",
        "TRAFFIC",
        "RATIO",
        "玩家时段与营业时段的交集之和 ÷ Σ(桌位容量 × 营业时长)；入桌不受容量限制，可能超过 100%",
    ),
    Metric("avg_concurrent", "平均同时人数", "TRAFFIC", "COUNT", "玩家时长之和 ÷ 桌位会话时长之和"),
    Metric(
        "curve",
        "在店人数曲线",
        "TRAFFIC",
        "COUNT",
        "单个营业日内每 15 分钟一个点，取该时刻计费中的玩家数",
    ),
    # ---------- 桌游（metrics §5） ----------
    Metric("placements", "在桌次数", "GAMES", "COUNT", "开始时间落在区间内的在桌记录数"),
    Metric(
        "top_titles", "热门桌游", "GAMES", "COUNT", "按作品汇总在桌次数（附在桌时长）的前 10 名"
    ),
    Metric(
        "idle_copies",
        "未上桌桌游",
        "GAMES",
        "COUNT",
        "当前可用库存中，截至区间结束最近 N 天没有在桌记录的",
    ),
    Metric("turnover", "桌游周转率", "GAMES", "RATIO", "在桌次数 ÷ 当前可用库存数"),
    Metric(
        "reshelve_avg_minutes",
        "平均归位时长",
        "GAMES",
        "MINUTES",
        "区间内完成的归位工单：完成 − 创建（变为待归位）",
    ),
    # ---------- 实时 ----------
    Metric("live_billing", "计费中玩家", "LIVE", "COUNT", "此刻计时中或已报价待支付的玩家数"),
    Metric("live_tickets", "待处理工单", "LIVE", "COUNT", "待领取和处理中的工单数", (SYS, STAFF)),
    Metric("live_exceptions", "打开的异常", "LIVE", "COUNT", "未关闭的异常数"),
    Metric("live_reshelve", "待归位", "LIVE", "COUNT", "等待放回货架的盒数"),
    # ---------- 质量（metrics §6 统计约束） ----------
    Metric(
        "correction_rate",
        "修正率",
        "QUALITY",
        "RATIO",
        "有修正开始时间记录的玩家 ÷ 人次",
        (SYS, STAFF),
    ),
    Metric(
        "provisional_seats",
        "计时未结束",
        "QUALITY",
        "COUNT",
        "区间内仍在计时的玩家数，时长按现在计，数字会变",
    ),
    Metric(
        "placement_coverage",
        "在桌记录覆盖率",
        "QUALITY",
        "RATIO",
        "有至少一条在桌记录的桌位会话 ÷ 桌位会话数",
    ),
    # ---------- 埋点（tracking.md；只反映前端行为） ----------
    Metric(
        "analytics_events",
        "埋点次数",
        "QUALITY",
        "COUNT",
        "前端上报的行为事件数；不用于统计营收、人次",
        (FRONT,),
    ),
    Metric(
        "analytics_clients",
        "埋点设备数",
        "QUALITY",
        "COUNT",
        "上报过事件的不同 client_id 数（设备随机标识）",
        (FRONT,),
    ),
    # ---------- 运营（metrics §6，S13a） ----------
    Metric(
        "ticket_wait",
        "工单平均等待",
        "OPS",
        "MINUTES",
        "领取时间 − 创建时间的平均值；只算区间内创建、已领取的工单，同时给出样本数",
        (SYS, STAFF),
        effective_from=V_S13A,
    ),
    Metric(
        "ticket_handle",
        "工单平均处理",
        "OPS",
        "MINUTES",
        "完成时间 − 领取时间的平均值；只算区间内创建、已完成的工单，同时给出样本数",
        (SYS, STAFF),
        effective_from=V_S13A,
    ),
    Metric(
        "exceptions_opened",
        "新开异常",
        "OPS",
        "COUNT",
        "区间内打开的异常，按类型；另列其中自动关闭、手工关闭、仍未处理的数",
        effective_from=V_S13A,
    ),
    Metric(
        "reservation_arrival_rate",
        "预约到店率",
        "OPS",
        "RATIO",
        "到店的预约 ÷ 有效预约（开始时刻在区间内，不含已取消）",
        effective_from=V_S13A,
    ),
    Metric(
        "party_form_rate",
        "拼团成团率",
        "OPS",
        "RATIO",
        "成团（现为已成团或已结束）÷ 发起（开始时刻在区间内）",
        effective_from=V_S13A,
    ),
    Metric(
        "party_arrival_rate",
        "拼团到店率",
        "OPS",
        "RATIO",
        "关联过入桌的拼团 ÷ 成团数",
        effective_from=V_S13A,
    ),
    Metric(
        "unmet_rate",
        "未满足需求率",
        "OPS",
        "RATIO",
        "已登记的未满足需求 ÷（登记数 + 人次）；只反映登记了的，不等于真实漏客率",
        (SYS, STAFF),
        effective_from=V_S13A,
    ),
    # ---------- 获客渠道（DAT-03，S13a） ----------
    Metric(
        "channel_opens",
        "渠道打开次数",
        "MARKETING",
        "COUNT",
        "通过渠道链接打开小程序的次数（埋点 channel_open，按设备不去重）",
        (FRONT,),
        effective_from=V_S13A,
    ),
    Metric(
        "channel_new_users",
        "渠道新用户",
        "MARKETING",
        "COUNT",
        "通过渠道链接首次登录新建账户的用户数（只记第一次来源）",
        effective_from=V_S13A,
    ),
    Metric(
        "channel_arrival_rate",
        "渠道新用户到店率",
        "MARKETING",
        "RATIO",
        "渠道新用户中绑定过玩家的人数 ÷ 渠道新用户",
        effective_from=V_S13A,
    ),
)

CODES = frozenset(m.code for m in METRICS)
