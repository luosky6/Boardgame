"""plt_sys_dict：数据字典（S28c，PLT-12，ADR 0016）

初始数据直接写在这里，不引用应用代码。以后新增内置类型、内置值都写新的迁移，
同时改 app/plt/dict_defaults.py（测试核对两者一致）。

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-22 23:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# 类型：编码、名称、颜色方式、能否新增值；顺序就是排序
TYPES: list[tuple[str, str, str, bool]] = [
    ("str.floor_status", "桌位状态", "LOCKED", False),
    ("str.layout_kind", "地图元素", "NONE", False),
    ("txn.order_status", "订单状态", "EDITABLE", False),
    ("txn.coupon_status", "优惠券状态", "EDITABLE", False),
    ("txn.refund_status", "退款状态", "EDITABLE", False),
    ("txn.pricing_status", "价格版本状态", "EDITABLE", False),
    ("txn.recon_status", "对账状态", "EDITABLE", False),
    ("txn.order_source", "订单来源", "NONE", False),
    ("txn.pay_channel", "支付渠道", "NONE", False),
    ("txn.coupon_kind", "优惠券种类", "NONE", False),
    ("txn.promotion_kind", "促销种类", "NONE", False),
    ("txn.voucher_kind", "团购券种类", "NONE", False),
    ("txn.pay_timing", "付款时机", "NONE", False),
    ("txn.day_type", "计费日类型", "NONE", False),
    ("txn.recon_result", "对账结果", "NONE", False),
    ("txn.recon_item_kind", "对账明细类型", "NONE", False),
    ("txn.voucher_platform", "团购平台", "NONE", True),
    ("mbr.membership_state", "会员卡状态", "EDITABLE", False),
    ("mbr.redemption_status", "积分兑换状态", "EDITABLE", False),
    ("mbr.wallet_type", "储值流水类型", "NONE", False),
    ("mbr.points_kind", "积分来源", "NONE", False),
    ("mbr.stage", "会员生命周期阶段", "NONE", False),
    ("mbr.segment", "会员价值分组", "NONE", False),
    ("mbr.member_filter", "自动化的会员范围", "NONE", False),
    ("mbr.badge_kind", "徽章条件", "NONE", False),
    ("rsv.reservation_status", "预约状态", "EDITABLE", False),
    ("rsv.party_status", "拼团状态", "EDITABLE", False),
    ("rsv.experience", "拼团经验要求", "NONE", False),
    ("ops.ticket_status", "工单状态", "EDITABLE", False),
    ("ops.ticket_type", "工单类型", "NONE", False),
    ("ops.exception_type", "异常类型", "NONE", False),
    ("ops.checklist_kind", "检查清单类型", "NONE", False),
    ("ops.unmet_kind", "未满足需求类型", "NONE", False),
    ("gam.copy_status", "库存状态", "EDITABLE", False),
    ("gam.rental_status", "租借状态", "EDITABLE", False),
    ("gam.arrival_status", "到店状态", "NONE", False),
    ("gam.condition", "配件状况", "NONE", False),
    ("gam.inspect_reason", "配件检查原因", "NONE", False),
    ("gam.relation_kind", "桌游关系", "NONE", False),
    ("gam.placement_end_reason", "离桌原因", "NONE", False),
    ("gam.match_result", "对局结果", "NONE", False),
    ("gam.tag_kind", "标签类型", "NONE", False),
    ("gam.purchase_channel", "采购渠道", "NONE", True),
    ("gam.maintenance_kind", "维护类型", "NONE", True),
    ("dat.quality_status", "数据质量问题状态", "EDITABLE", False),
    ("dat.quality_kind", "数据质量问题种类", "NONE", False),
    ("dat.weather", "天气", "NONE", False),
    ("dat.school_kind", "校历类型", "NONE", False),
    ("dat.calendar_day_type", "报表的日子类型", "NONE", False),
    ("dat.weather_source", "天气来源", "NONE", False),
    ("dat.forecast_basis", "预测依据", "NONE", False),
    ("dat.metric_category", "指标分类", "NONE", False),
    ("dat.play_slot", "到店时段", "NONE", False),
    ("iot.tag_state", "标签推断状态", "EDITABLE", False),
    ("iot.suggestion_status", "登记建议状态", "EDITABLE", False),
    ("iot.zone_kind", "识别区域类型", "NONE", False),
    ("agt.card_status", "助手卡片状态", "EDITABLE", False),
    ("agt.job_status", "助手任务状态", "EDITABLE", False),
    ("agt.subject_kind", "提问的人", "NONE", False),
    ("agt.report_kind", "助手引用的报表", "NONE", False),
    ("rul.level", "桌游难度", "NONE", False),
    ("plt.audit_module", "审计模块", "NONE", False),
]

# 类型 → 值：键值、中文、英文、日文、颜色；顺序就是排序
ITEMS: dict[str, list[tuple[str, str, str, str, str | None]]] = {
    "str.floor_status": [
        ("FREE", "空闲", "Available", "空き", "green"),
        ("BUSY", "使用中", "In use", "使用中", "brand"),
        ("HELD", "已预留", "Reserved", "予約済み", "orange"),
        ("OFF", "停用", "Disabled", "停止中", "gray"),
    ],
    "str.layout_kind": [
        ("TABLE", "桌位", "Table", "テーブル", None),
        ("SHELF", "货架", "Shelf", "棚", None),
        ("WALL", "墙", "Wall", "壁", None),
        ("DOOR", "门", "Door", "ドア", None),
        ("LABEL", "文字", "Text", "テキスト", None),
        ("ROOM", "区域", "Area", "エリア", None),
        ("STAIRS", "楼梯", "Stairs", "階段", None),
        ("PLANT", "绿植", "Plant", "観葉植物", None),
        ("DESK", "前台", "Counter", "カウンター", None),
        ("WINDOW", "窗", "Window", "窓", None),
    ],
    "txn.order_status": [
        ("QUOTED", "待支付", "Awaiting payment", "支払い待ち", "orange"),
        ("OUTSTANDING", "欠款", "Outstanding", "未払い", "red"),
        ("PAID", "已付清", "Paid", "支払い済み", "green"),
        ("VOIDED", "已作废", "Voided", "無効", "gray"),
        ("WRITTEN_OFF", "坏账", "Written off", "貸倒れ", "gray"),
    ],
    "txn.coupon_status": [
        ("AVAILABLE", "可用", "Available", "利用可", "green"),
        ("LOCKED", "结账中", "In checkout", "会計中", "orange"),
        ("USED", "已使用", "Used", "使用済み", "gray"),
        ("REVOKED", "已作废", "Voided", "無効", "red"),
    ],
    "txn.refund_status": [
        ("PENDING", "处理中", "Processing", "処理中", "orange"),
        ("SUCCEEDED", "成功", "Succeeded", "成功", "green"),
        ("FAILED", "失败", "Failed", "失敗", "red"),
    ],
    "txn.pricing_status": [
        ("DRAFT", "草稿", "Draft", "下書き", "orange"),
        ("PUBLISHED", "已发布", "Published", "公開済み", "green"),
        ("RETIRED", "已停用", "Disabled", "無効", "gray"),
    ],
    "txn.recon_status": [
        ("BALANCED", "已平", "Balanced", "一致", "green"),
        ("HAS_DIFF", "有差异", "Has diff", "差異あり", "orange"),
        ("RESOLVED", "已处理", "Resolved", "対応済み", "gray"),
    ],
    "txn.order_source": [
        ("CHECKOUT", "结账", "Checkout", "会計", None),
        ("SEAT_DEBT", "代结账欠款", "Unpaid on-behalf checkout", "代理会計の未払い", None),
        ("WRITE_OFF", "登记坏账", "Write-off", "貸倒れ登録", None),
        ("MEMBERSHIP", "会员卡", "Membership card", "会員カード", None),
        ("TOPUP", "储值充值", "Stored-value top-up", "チャージ", None),
        ("PRODUCT", "点单", "Order", "注文", None),
        ("RSV_DEPOSIT", "预约押金", "Reservation deposit", "予約デポジット", None),
        ("RENTAL_DEPOSIT", "租借押金", "Rental deposit", "レンタルデポジット", None),
        ("RENTAL_FEE", "租借费用", "Rental fee", "レンタル料金", None),
    ],
    "txn.pay_channel": [
        ("WECHAT", "微信支付", "WeChat Pay", "WeChat Pay", None),
        ("CASH", "现金", "Cash", "現金", None),
        ("OTHER_OFFLINE", "店内收款码 / 其他", "In-store QR / other", "店内QR決済 / その他", None),
        ("WALLET", "储值", "Stored value", "チャージ残高", None),
        ("VOUCHER", "团购券", "Group-buy voucher", "共同購入券", None),
    ],
    "txn.coupon_kind": [
        ("AMOUNT_OFF", "满减", "Spend & save", "割引", None),
        ("PERCENT_OFF", "折扣", "Discount", "割合割引", None),
        ("HOURS", "抵扣时长", "Time credit", "時間割引", None),
    ],
    "txn.promotion_kind": [
        ("TIME_DISCOUNT", "限时折扣", "Timed discount", "期間限定割引", None),
        ("PACKAGE", "时长套餐", "Time package", "時間パック", None),
        ("NEW_CUSTOMER", "新客首单", "New-customer first order", "新規顧客の初回", None),
    ],
    "txn.voucher_kind": [
        ("FIXED_AMOUNT", "抵扣金额", "Fixed amount", "金額で割引", None),
        ("HOURS", "抵扣时长", "Time credit", "時間割引", None),
    ],
    "txn.pay_timing": [
        ("AT_CHECKOUT", "挂到结账", "Add to checkout", "会計にまとめる", None),
        ("IMMEDIATE", "下单即付", "Pay on order", "注文時に支払い", None),
    ],
    "txn.day_type": [
        ("WORKDAY", "工作日", "Weekday", "平日", None),
        ("HOLIDAY", "周末节假日", "Weekend/holiday", "週末・祝日", None),
    ],
    "txn.recon_result": [
        ("MATCHED", "一致", "Matched", "一致", None),
        ("AMOUNT_MISMATCH", "金额不一致", "Amount mismatch", "金額不一致", None),
        ("ONLY_EXTERNAL", "只在对方", "Only on their side", "相手側のみ", None),
        ("ONLY_INTERNAL", "只在系统", "Only in system", "システムのみ", None),
    ],
    "txn.recon_item_kind": [
        ("PAY", "支付", "Payment", "支払い", None),
        ("REFUND", "退款", "Refund", "返金", None),
        ("VOUCHER", "券", "Voucher", "クーポン", None),
        ("TOTAL", "合计", "Total", "合計", None),
    ],
    "txn.voucher_platform": [
        ("MEITUAN", "美团", "Meituan", "美団", None),
        ("DOUYIN", "抖音", "Douyin", "Douyin", None),
        ("DIANPING", "大众点评", "Dianping", "大衆点評", None),
    ],
    "mbr.membership_state": [
        ("VALID", "有效", "Valid", "有効", "green"),
        ("NOT_STARTED", "未开始", "Not started", "開始前", "orange"),
        ("EXPIRED", "已到期", "Expired", "期限切れ", "gray"),
        ("SUSPENDED", "已停用", "Disabled", "無効", "red"),
        ("REFUNDED", "已退款", "Refunded", "返金済み", "gray"),
    ],
    "mbr.redemption_status": [
        ("PENDING", "待领取", "Unclaimed", "未受付", "brand"),
        ("USED", "已领取", "Collected", "受け取り済み", "green"),
        ("ISSUED", "已发券", "Coupon sent", "クーポン送付済み", "green"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ("EXPIRED", "已过期", "Expired", "期限切れ", "gray"),
    ],
    "mbr.wallet_type": [
        ("TOPUP", "充值", "Top-up", "チャージ", None),
        ("BONUS", "充值赠送", "Top-up bonus", "チャージ特典", None),
        ("SPEND", "消费", "Spend", "利用", None),
        ("REFUND", "退款", "Refund", "返金", None),
        ("REVERSAL", "调整", "Adjustment", "調整", None),
    ],
    "mbr.points_kind": [
        ("EARN_SPEND", "消费", "Spend", "利用", None),
        ("EARN_VISIT", "到店", "Visit", "来店", None),
        ("EARN_RATING", "评分", "Rating", "評価", None),
        ("EARN_REFERRAL", "邀请好友", "Invite friends", "友達紹介", None),
        ("REDEEM", "兑换", "Redeem", "交換", None),
        ("REDEEM_RETURN", "兑换退回", "Redeem returned", "交換取消", None),
        ("REVERSE", "退款扣回", "Refund clawback", "返金による減算", None),
        ("EXPIRE", "过期", "Expired", "期限切れ", None),
        ("ADJUST", "门店调整", "Store adjustment", "店舗による調整", None),
    ],
    "mbr.stage": [
        ("NEVER", "未到店", "Never visited", "未来店", None),
        ("NEW", "新客", "New", "新規", None),
        ("ACTIVE", "活跃", "Active", "アクティブ", None),
        ("DORMANT", "沉睡", "Dormant", "休眠", None),
        ("LOST", "流失", "Lost", "離脱", None),
    ],
    "mbr.segment": [
        ("VALUE", "重要价值", "High value", "重要顧客", None),
        ("RETAIN", "重要挽留", "Retain", "重要・要引き留め", None),
        ("POTENTIAL", "潜力", "Potential", "見込み", None),
        ("GENERAL", "一般", "General", "一般", None),
        ("NONE", "未到店", "Never visited", "未来店", None),
    ],
    "mbr.member_filter": [
        ("ALL", "全部", "All", "すべて", None),
        ("MEMBER", "只会员", "Members only", "会員のみ", None),
        ("NON_MEMBER", "只非会员", "Non-members only", "非会員のみ", None),
    ],
    "mbr.badge_kind": [
        ("TITLES_PLAYED", "玩过的作品数", "Titles played", "プレイしたタイトル数", None),
        ("VISITS", "到店天数", "Visit days", "来店日数", None),
        (
            "MECHANIC",
            "玩过某机制的作品数",
            "Titles played with a mechanic",
            "特定メカニクスのタイトル数",
            None,
        ),
        ("RATINGS", "评分次数", "Ratings given", "評価回数", None),
    ],
    "rsv.reservation_status": [
        ("PENDING", "待付押金", "Awaiting deposit", "デポジット待ち", "orange"),
        ("CONFIRMED", "已确认", "Confirmed", "確定", "green"),
        ("ARRIVED", "已到店", "Arrived", "来店済み", "green"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ("NO_SHOW", "爽约", "No-show", "無断キャンセル", "red"),
    ],
    "rsv.party_status": [
        ("OPEN", "招募中", "Recruiting", "募集中", "brand"),
        ("CONFIRMED", "已成团", "Group formed", "成立", "green"),
        ("COMPLETED", "已结束", "Ended", "終了", "gray"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
    ],
    "rsv.experience": [
        ("ANY", "经验不限", "Any experience", "経験不問", None),
        ("PLAYED", "需玩过", "Must have played", "プレイ経験者", None),
        ("EXPERT", "需熟练", "Experienced only", "熟練者のみ", None),
    ],
    "ops.ticket_status": [
        ("OPEN", "待处理", "Pending", "未対応", "brand"),
        ("IN_PROGRESS", "处理中", "Processing", "処理中", "orange"),
        ("DONE", "已完成", "Done", "完了", "green"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
    ],
    "ops.ticket_type": [
        ("CALL", "呼叫店员", "Call staff", "スタッフ呼び出し", None),
        ("CHECKOUT_HELP", "结账协助", "Checkout help", "会計サポート", None),
        ("ORDER", "点单", "Order", "注文", None),
        ("TEACH", "教学", "Teaching", "インスト", None),
        ("RULES", "规则讲解", "Rules explanation", "ルール解説", None),
        ("CLEAN", "清理", "Cleanup", "片付け", None),
        ("RESHELVE", "归位", "Reshelve", "棚戻し", None),
        ("REPAIR", "维修", "Repair", "修理", None),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "ops.exception_type": [
        ("DEBT", "欠款", "Outstanding", "未払い", None),
        ("BAD_DEBT", "坏账", "Written off", "貸倒れ", None),
        ("OVERTIME_SEAT", "超时未结账", "Overtime, not checked out", "時間超過・未会計", None),
        ("PAYMENT_MISMATCH", "支付金额不符", "Payment amount mismatch", "支払金額の不一致", None),
        ("PAID_ON_VOID", "作废后到账", "Paid after void", "無効後の入金", None),
        ("RENTAL_OVERDUE", "租借逾期", "Rental overdue", "レンタル延滞", None),
        ("DEVICE_OFFLINE", "设备离线", "Device offline", "デバイスオフライン", None),
    ],
    "ops.checklist_kind": [
        ("OPEN", "开店", "Opening", "開店", None),
        ("DAILY", "日常", "Daily", "日常", None),
        ("CLOSE", "闭店", "Closing", "閉店", None),
    ],
    "ops.unmet_kind": [
        ("TABLE_FULL", "满桌被拒", "Turned away (full)", "満席でお断り", None),
        (
            "GAME_UNAVAILABLE",
            "想玩的桌游没有",
            "Wanted game unavailable",
            "遊びたいゲームがない",
            None,
        ),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "gam.copy_status": [
        ("ON_SHELF", "在架", "On shelf", "棚にあり", "green"),
        ("ON_TABLE", "在桌", "On table", "卓上", "brand"),
        ("TO_RESHELVE", "待归位", "To reshelve", "返却待ち", "orange"),
        ("INSPECTION", "检查中", "Under inspection", "点検中", "orange"),
        ("MAINTENANCE", "维修中", "In repair", "修理中", "red"),
        ("RENTED", "已租出", "Rented out", "レンタル中", "violet"),
        ("RETIRED", "已退役", "Retired", "退役済み", "gray"),
    ],
    "gam.rental_status": [
        ("PENDING", "待付押金", "Awaiting deposit", "デポジット待ち", "orange"),
        ("ACTIVE", "租借中", "Rented out", "レンタル中", "brand"),
        ("OVERDUE", "已逾期", "Overdue", "延滞中", "red"),
        ("RETURNED", "已归还", "Returned", "返却済み", "green"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ("LOST", "已丢失", "Lost", "紛失", "red"),
    ],
    "gam.arrival_status": [
        ("ARRIVED", "已到店", "Arrived", "入荷済み", None),
        ("CROWDFUNDING", "众筹中", "Crowdfunding", "クラファン中", None),
        ("IN_TRANSIT", "在路上", "In transit", "輸送中", None),
    ],
    "gam.condition": [
        ("OK", "完好", "Intact", "良好", None),
        ("MISSING", "缺件", "Missing parts", "欠品", None),
        ("DAMAGED", "损坏", "Damaged", "破損", None),
    ],
    "gam.inspect_reason": [
        ("USAGE", "使用次数到了", "Usage count reached", "使用回数に到達", None),
        ("AGE", "间隔天数到了", "Interval reached", "間隔日数に到達", None),
        ("MANUAL", "手动发起", "Manual", "手動", None),
    ],
    "gam.relation_kind": [
        ("REQUIRES", "需要", "Requires", "必要", None),
        ("COMPATIBLE_WITH", "兼容", "Compatible with", "互換", None),
        ("LANGUAGE_VARIANT_OF", "另一语言版本", "Language variant of", "別言語版", None),
    ],
    "gam.placement_end_reason": [
        ("MOVED", "改桌", "Table change", "テーブル変更", None),
        ("CORRECTED", "修正桌号", "Table no. correction", "テーブル番号の訂正", None),
        ("RESHELVED", "归位", "Reshelve", "棚戻し", None),
        ("TABLE_RELEASED", "桌位释放", "Table released", "テーブル解放", None),
        ("MAINTENANCE", "送修", "Sent for repair", "修理に出す", None),
    ],
    "gam.match_result": [
        ("WIN", "胜", "Win", "勝ち", None),
        ("LOSE", "负", "Loss", "負け", None),
        ("DRAW", "平", "Draw", "引き分け", None),
        ("NONE", "不记", "Not recorded", "記録しない", None),
    ],
    "gam.tag_kind": [
        ("QR", "二维码", "QR code", "QRコード", None),
        ("NFC", "NFC", "NFC", "NFC", None),
        ("UHF", "UHF", "UHF", "UHF", None),
    ],
    "gam.purchase_channel": [
        ("ONLINE", "网店", "Online shop", "オンラインショップ", None),
        ("STORE", "实体店", "Physical store", "実店舗", None),
        ("CROWDFUND", "众筹", "Crowdfunding", "クラウドファンディング", None),
        ("SECONDHAND", "二手", "Second-hand", "中古", None),
        ("GIFT", "赠送", "Gift", "贈答", None),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "gam.maintenance_kind": [
        ("REPAIR", "修补", "Repair", "補修", None),
        ("PARTS", "补配件", "Replace parts", "部品補充", None),
        ("CLEAN", "清洁", "Cleaning", "清掃", None),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "dat.quality_status": [
        ("OPEN", "未处理", "Open", "未対応", "orange"),
        ("RESOLVED", "已恢复", "Recovered", "復旧済み", "green"),
        ("IGNORED", "已忽略", "Dismissed", "無視済み", "gray"),
    ],
    "dat.quality_kind": [
        ("LONG_SEAT", "计时超长", "Timer too long", "計時が長すぎる", None),
        (
            "OPEN_PAST_DAY",
            "前一营业日未结束",
            "Previous business day not closed",
            "前営業日が未終了",
            None,
        ),
        ("EVENT_FAILED", "事件投递失败", "Event delivery failed", "イベント配信失敗", None),
        ("JOB_FAILING", "定时任务报错", "Scheduled job error", "定期ジョブのエラー", None),
        ("TRACK_SKEW", "埋点时钟偏差", "Tracking clock skew", "トラッキング時刻のずれ", None),
        ("BACKUP_STALE", "备份过期", "Backup outdated", "バックアップが古い", None),
    ],
    "dat.weather": [
        ("SUNNY", "晴", "Sunny", "晴れ", None),
        ("CLOUDY", "多云 / 阴", "Cloudy", "曇り", None),
        ("RAIN", "雨", "Rain", "雨", None),
        ("SNOW", "雪", "Snow", "雪", None),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "dat.school_kind": [
        ("TERM", "上课", "In term", "授業期間", None),
        ("EXAM", "考试周", "Exam week", "試験週間", None),
        ("VACATION", "假期", "Vacation", "休暇", None),
    ],
    "dat.calendar_day_type": [
        ("WORKDAY", "工作日", "Weekday", "平日", None),
        ("WEEKEND", "周末", "Weekend", "週末", None),
        ("HOLIDAY", "节假日", "Holiday", "祝日", None),
    ],
    "dat.weather_source": [
        ("MANUAL", "手工", "Manual", "手入力", None),
        ("IMPORT", "导入", "Import", "インポート", None),
        ("ADAPTER", "自动", "Auto", "自動", None),
    ],
    "dat.forecast_basis": [
        ("SAME_WEEKDAY", "同类型同星期", "Same day type & weekday", "同じ日種別・曜日", None),
        ("SAME_TYPE", "同类型", "Same day type", "同じ日種別", None),
        (
            "TYPE_ONLY",
            "同类型（不分校历）",
            "Same day type (ignoring term calendar)",
            "同じ日種別（学年暦を問わない）",
            None,
        ),
        ("INSUFFICIENT", "数据不足", "Not enough data", "データ不足", None),
    ],
    "dat.metric_category": [
        ("REVENUE", "营收", "Revenue", "売上", None),
        ("TRAFFIC", "客流与桌位", "Traffic & tables", "客数とテーブル", None),
        ("GAMES", "桌游", "Games", "ボードゲーム", None),
        ("LIVE", "实时", "Live", "リアルタイム", None),
        ("QUALITY", "质量", "Quality", "品質", None),
        ("OPS", "运营", "Operations", "運営", None),
        ("MARKETING", "获客", "Acquisition", "集客", None),
    ],
    "dat.play_slot": [
        ("AFTERNOON", "下午", "Afternoon", "午後", None),
        ("EVENING", "晚上", "Evening", "夜", None),
        ("NIGHT", "深夜", "Late night", "深夜", None),
    ],
    "iot.tag_state": [
        ("UNKNOWN", "未知", "Unknown", "不明", "gray"),
        ("CANDIDATE", "候选", "Candidate", "候補", "brand"),
        ("CONFIRMED", "已确认", "Confirmed", "確定", "green"),
        ("UNCERTAIN", "不确定", "Uncertain", "不確実", "orange"),
        ("MISSING", "没读到", "Not read", "未検出", "red"),
    ],
    "iot.suggestion_status": [
        ("OPEN", "待处理", "Pending", "未対応", "orange"),
        ("ACCEPTED", "已登记", "Checked in", "登録済み", "green"),
        ("DISMISSED", "已忽略", "Dismissed", "無視済み", "gray"),
        ("EXPIRED", "已过期", "Expired", "期限切れ", "gray"),
    ],
    "iot.zone_kind": [
        ("TABLE", "桌位", "Table", "テーブル", None),
        ("SHELF", "货架", "Shelf", "棚", None),
        ("OTHER", "其他", "Other", "その他", None),
    ],
    "agt.card_status": [
        ("PROPOSED", "待确认", "Unconfirmed", "未確認", "orange"),
        ("CONFIRMED", "已完成", "Done", "完了", "green"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
    ],
    "agt.job_status": [
        ("QUEUED", "排队中", "Queued", "待機中", "gray"),
        ("RUNNING", "进行中", "In progress", "進行中", "brand"),
        ("DONE", "已完成", "Done", "完了", "green"),
        ("FAILED", "失败", "Failed", "失敗", "red"),
        ("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
    ],
    "agt.subject_kind": [
        ("VISITOR", "未入桌顾客", "Customer not seated", "未着席の顧客", None),
        ("SEATED", "在桌顾客", "Seated customer", "着席中の顧客", None),
        ("STAFF", "店员", "Staff", "スタッフ", None),
        ("MANAGER", "店长", "Manager", "店長", None),
    ],
    "agt.report_kind": [
        ("OVERVIEW", "店铺状况", "Store overview", "店舗状況", None),
        ("OPS", "运营报表", "Operations report", "運営レポート", None),
        ("CHANNELS", "渠道报表", "Channel report", "チャネルレポート", None),
        ("FORECAST", "经营预测", "Forecast", "経営予測", None),
        ("PAYBACK", "桌游回本", "Game payback", "ゲーム回収", None),
        ("PURCHASE", "采购建议", "Purchase suggestions", "購入提案", None),
    ],
    "rul.level": [
        ("BEGINNER", "适合新手", "Beginner-friendly", "初心者向け", None),
        ("MEDIUM", "中等", "Medium", "ふつう", None),
        ("HARD", "较难", "Challenging", "難しめ", None),
    ],
    "plt.audit_module": [
        ("iam.", "身份与员工", "Identity & staff", "IDとスタッフ", None),
        ("str.", "门店", "Store", "店舗", None),
        ("ses.", "桌位会话", "Table session", "テーブルセッション", None),
        ("gam.", "桌游", "Games", "ボードゲーム", None),
        ("txn.", "交易", "Transactions", "取引", None),
        ("mbr.", "会员", "Member", "会員", None),
        ("rsv.", "预约拼团", "Reservations & group play", "予約と募集卓", None),
        ("ops.", "运营", "Operations", "運営", None),
        ("dat.", "数据", "Data", "データ", None),
        ("iot.", "设备", "Devices", "デバイス", None),
        ("rul.", "规则助手", "Rules assistant", "ルールアシスタント", None),
        ("agt.", "门店助手", "Store assistant", "店舗アシスタント", None),
        ("plt.", "平台", "Platform", "プラットフォーム", None),
    ],
}
# 必须保留的值：不能停用
REQUIRED = {("gam.maintenance_kind", "REPAIR"), ("gam.maintenance_kind", "OTHER")}

PLATFORM = "txn.voucher_platform"
PLATFORM_TABLES = ("voucher_type", "voucher_redemption", "reconciliation_batch")

# 可扩展类型对应的旧 CHECK：升级时去掉，由字典校验代替
CHANNEL_CK = "ck_game_copy_purchase_channel"
CHANNEL_SQL = (
    "purchase_channel IS NULL OR purchase_channel IN "
    "('ONLINE', 'STORE', 'CROWDFUND', 'SECONDHAND', 'GIFT', 'OTHER')"
)
KIND_CK = "ck_maintenance_record_kind"
KIND_SQL = "kind IN ('REPAIR', 'PARTS', 'CLEAN', 'OTHER')"


def _s(name: str, length: int, *, nullable: bool = False) -> sa.Column[str]:
    return sa.Column(name, sa.String(length), nullable=nullable)


def _flag(name: str, default: str) -> sa.Column[bool]:
    return sa.Column(name, sa.Boolean(), server_default=sa.text(default), nullable=False)


def _int(name: str, default: str) -> sa.Column[int]:
    return sa.Column(name, sa.Integer(), server_default=sa.text(default), nullable=False)


def upgrade() -> None:
    types = op.create_table(
        "sys_dict_type",
        _s("code", 48),
        _s("name", 32),
        _s("module", 8),
        _flag("extendable", "false"),
        _s("color_mode", 16),
        _int("sort", "0"),
        sa.CheckConstraint(
            "color_mode IN ('EDITABLE', 'LOCKED', 'NONE')",
            name=op.f("ck_sys_dict_type_color_mode"),
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_sys_dict_type")),
        schema="plt",
    )
    data = op.create_table(
        "sys_dict_data",
        _s("type_code", 48),
        _s("value", 32),
        _s("label", 20),
        _s("label_en", 40, nullable=True),
        _s("label_ja", 40, nullable=True),
        _s("color", 8, nullable=True),
        _int("sort", "0"),
        _flag("active", "true"),
        _flag("is_system", "false"),
        _flag("required", "false"),
        _int("version", "1"),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "color IS NULL OR color IN ('gray', 'brand', 'green', 'orange', 'red', 'violet')",
            name=op.f("ck_sys_dict_data_color"),
        ),
        sa.CheckConstraint("active OR NOT required", name=op.f("ck_sys_dict_data_required")),
        sa.ForeignKeyConstraint(
            ["type_code"],
            ["plt.sys_dict_type.code"],
            name=op.f("fk_sys_dict_data_type_code_sys_dict_type"),
        ),
        sa.PrimaryKeyConstraint("type_code", "value", name=op.f("pk_sys_dict_data")),
        schema="plt",
    )
    op.create_index(
        "uq_sys_dict_data_label",
        "sys_dict_data",
        ["type_code", "label"],
        unique=True,
        schema="plt",
        postgresql_where=sa.text("active"),
    )
    op.bulk_insert(
        types,
        [
            {
                "code": code,
                "name": name,
                "module": code.split(".")[0],
                "extendable": extendable,
                "color_mode": color_mode,
                "sort": i * 10,
            }
            for i, (code, name, color_mode, extendable) in enumerate(TYPES, start=1)
        ],
    )
    op.bulk_insert(
        data,
        [
            {
                "type_code": code,
                "value": value,
                "label": label,
                "label_en": label_en,
                "label_ja": label_ja,
                "color": color,
                "sort": i * 10,
                "is_system": True,
                "required": (code, value) in REQUIRED,
            }
            for code, items in ITEMS.items()
            for i, (value, label, label_en, label_ja, color) in enumerate(items, start=1)
        ],
    )
    # 平台以前没有限定取值：已有的其他代码补成字典值，名称先用代码本身
    for table in PLATFORM_TABLES:
        op.execute(
            "INSERT INTO plt.sys_dict_data (type_code, value, label, sort) "  # noqa: S608
            f"SELECT DISTINCT '{PLATFORM}', platform, platform, 900 FROM txn.{table} "
            "WHERE platform IS NOT NULL ON CONFLICT (type_code, value) DO NOTHING"
        )
    op.drop_constraint(op.f(CHANNEL_CK), "game_copy", schema="gam", type_="check")
    op.drop_constraint(op.f(KIND_CK), "maintenance_record", schema="gam", type_="check")


def downgrade() -> None:
    # 有自定义值时停止：恢复 CHECK 会让已有记录不合法，也会丢掉店长录入的名称
    custom = op.get_bind().scalar(
        sa.text(
            "SELECT string_agg(type_code || '=' || value, ', ' ORDER BY type_code, value) "
            "FROM plt.sys_dict_data WHERE NOT is_system"
        )
    )
    if custom:
        raise RuntimeError(f"数据字典里有自定义的值（{custom}），不能降级；请先处理这些值")
    op.create_check_constraint(op.f(KIND_CK), "maintenance_record", KIND_SQL, schema="gam")
    op.create_check_constraint(op.f(CHANNEL_CK), "game_copy", CHANNEL_SQL, schema="gam")
    op.drop_table("sys_dict_data", schema="plt")
    op.drop_table("sys_dict_type", schema="plt")
