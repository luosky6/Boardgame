"""数据字典的内置默认值（S28c，PLT-12，ADR 0016）：状态、类型的名称和颜色。

- 只有这一份来源：用于"恢复默认"、测试，以及生成 packages/labels/src/defaults.gen.ts
  （make api）。
- 表里的初始数据由迁移写入（迁移不引用本文件）；测试核对"执行完全部迁移的表 = 本文件"。
- 新增或修改内置值：改本文件，同时写一条迁移。键值要和各模块的枚举常量一致。
"""

from dataclasses import dataclass

EDITABLE = "EDITABLE"  # 颜色可改
LOCKED = "LOCKED"  # 有颜色，但不能改（S25：桌位状态色不变）
NONE = "NONE"  # 没有颜色

COLORS = ("gray", "brand", "green", "orange", "red", "violet")


@dataclass(frozen=True)
class Item:
    value: str
    label: str
    label_en: str
    label_ja: str
    color: str | None = None
    required: bool = False  # 必须保留：可扩展类型里也不能停用


@dataclass(frozen=True)
class DictType:
    code: str
    name: str
    color_mode: str
    items: tuple[Item, ...]
    extendable: bool = False

    @property
    def module(self) -> str:
        return self.code.split(".")[0]


_T, _I = DictType, Item

TYPES: tuple[DictType, ...] = (
    _T(
        "str.floor_status",
        "桌位状态",
        LOCKED,
        (
            _I("FREE", "空闲", "Available", "空き", "green"),
            _I("BUSY", "使用中", "In use", "使用中", "brand"),
            _I("HELD", "已预留", "Reserved", "予約済み", "orange"),
            _I("OFF", "停用", "Disabled", "停止中", "gray"),
        ),
    ),
    _T(
        "str.layout_kind",
        "地图元素",
        NONE,
        (
            _I("TABLE", "桌位", "Table", "テーブル"),
            _I("SHELF", "货架", "Shelf", "棚"),
            _I("WALL", "墙", "Wall", "壁"),
            _I("DOOR", "门", "Door", "ドア"),
            _I("LABEL", "文字", "Text", "テキスト"),
            _I("ROOM", "区域", "Area", "エリア"),
            _I("STAIRS", "楼梯", "Stairs", "階段"),
            _I("PLANT", "绿植", "Plant", "観葉植物"),
            _I("DESK", "前台", "Counter", "カウンター"),
            _I("WINDOW", "窗", "Window", "窓"),
        ),
    ),
    _T(
        "txn.order_status",
        "订单状态",
        EDITABLE,
        (
            _I("QUOTED", "待支付", "Awaiting payment", "支払い待ち", "orange"),
            _I("OUTSTANDING", "欠款", "Outstanding", "未払い", "red"),
            _I("PAID", "已付清", "Paid", "支払い済み", "green"),
            _I("VOIDED", "已作废", "Voided", "無効", "gray"),
            _I("WRITTEN_OFF", "坏账", "Written off", "貸倒れ", "gray"),
        ),
    ),
    _T(
        "txn.coupon_status",
        "优惠券状态",
        EDITABLE,
        (
            _I("AVAILABLE", "可用", "Available", "利用可", "green"),
            _I("LOCKED", "结账中", "In checkout", "会計中", "orange"),
            _I("USED", "已使用", "Used", "使用済み", "gray"),
            _I("REVOKED", "已作废", "Voided", "無効", "red"),
        ),
    ),
    _T(
        "txn.refund_status",
        "退款状态",
        EDITABLE,
        (
            _I("PENDING", "处理中", "Processing", "処理中", "orange"),
            _I("SUCCEEDED", "成功", "Succeeded", "成功", "green"),
            _I("FAILED", "失败", "Failed", "失敗", "red"),
        ),
    ),
    _T(
        "txn.pricing_status",
        "价格版本状态",
        EDITABLE,
        (
            _I("DRAFT", "草稿", "Draft", "下書き", "orange"),
            _I("PUBLISHED", "已发布", "Published", "公開済み", "green"),
            _I("RETIRED", "已停用", "Disabled", "無効", "gray"),
        ),
    ),
    _T(
        "txn.recon_status",
        "对账状态",
        EDITABLE,
        (
            _I("BALANCED", "已平", "Balanced", "一致", "green"),
            _I("HAS_DIFF", "有差异", "Has diff", "差異あり", "orange"),
            _I("RESOLVED", "已处理", "Resolved", "対応済み", "gray"),
        ),
    ),
    _T(
        "txn.order_source",
        "订单来源",
        NONE,
        (
            _I("CHECKOUT", "结账", "Checkout", "会計"),
            _I("SEAT_DEBT", "代结账欠款", "Unpaid on-behalf checkout", "代理会計の未払い"),
            _I("WRITE_OFF", "登记坏账", "Write-off", "貸倒れ登録"),
            _I("MEMBERSHIP", "会员卡", "Membership card", "会員カード"),
            _I("TOPUP", "储值充值", "Stored-value top-up", "チャージ"),
            _I("PRODUCT", "点单", "Order", "注文"),
            _I("RSV_DEPOSIT", "预约押金", "Reservation deposit", "予約デポジット"),
            _I("RENTAL_DEPOSIT", "租借押金", "Rental deposit", "レンタルデポジット"),
            _I("RENTAL_FEE", "租借费用", "Rental fee", "レンタル料金"),
        ),
    ),
    _T(
        "txn.pay_channel",
        "支付渠道",
        NONE,
        (
            _I("WECHAT", "微信支付", "WeChat Pay", "WeChat Pay"),
            _I("CASH", "现金", "Cash", "現金"),
            _I("OTHER_OFFLINE", "店内收款码 / 其他", "In-store QR / other", "店内QR決済 / その他"),
            _I("WALLET", "储值", "Stored value", "チャージ残高"),
            _I("VOUCHER", "团购券", "Group-buy voucher", "共同購入券"),
        ),
    ),
    _T(
        "txn.coupon_kind",
        "优惠券种类",
        NONE,
        (
            _I("AMOUNT_OFF", "满减", "Spend & save", "割引"),
            _I("PERCENT_OFF", "折扣", "Discount", "割合割引"),
            _I("HOURS", "抵扣时长", "Time credit", "時間割引"),
        ),
    ),
    _T(
        "txn.promotion_kind",
        "促销种类",
        NONE,
        (
            _I("TIME_DISCOUNT", "限时折扣", "Timed discount", "期間限定割引"),
            _I("PACKAGE", "时长套餐", "Time package", "時間パック"),
            _I("NEW_CUSTOMER", "新客首单", "New-customer first order", "新規顧客の初回"),
        ),
    ),
    _T(
        "txn.voucher_kind",
        "团购券种类",
        NONE,
        (
            _I("FIXED_AMOUNT", "抵扣金额", "Fixed amount", "金額で割引"),
            _I("HOURS", "抵扣时长", "Time credit", "時間割引"),
        ),
    ),
    _T(
        "txn.pay_timing",
        "付款时机",
        NONE,
        (
            _I("AT_CHECKOUT", "挂到结账", "Add to checkout", "会計にまとめる"),
            _I("IMMEDIATE", "下单即付", "Pay on order", "注文時に支払い"),
        ),
    ),
    _T(
        "txn.day_type",
        "计费日类型",
        NONE,
        (
            _I("WORKDAY", "工作日", "Weekday", "平日"),
            _I("HOLIDAY", "周末节假日", "Weekend/holiday", "週末・祝日"),
        ),
    ),
    _T(
        "txn.recon_result",
        "对账结果",
        NONE,
        (
            _I("MATCHED", "一致", "Matched", "一致"),
            _I("AMOUNT_MISMATCH", "金额不一致", "Amount mismatch", "金額不一致"),
            _I("ONLY_EXTERNAL", "只在对方", "Only on their side", "相手側のみ"),
            _I("ONLY_INTERNAL", "只在系统", "Only in system", "システムのみ"),
        ),
    ),
    _T(
        "txn.recon_item_kind",
        "对账明细类型",
        NONE,
        (
            _I("PAY", "支付", "Payment", "支払い"),
            _I("REFUND", "退款", "Refund", "返金"),
            _I("VOUCHER", "券", "Voucher", "クーポン"),
            _I("TOTAL", "合计", "Total", "合計"),
        ),
    ),
    _T(
        "txn.voucher_platform",
        "团购平台",
        NONE,
        (
            _I("MEITUAN", "美团", "Meituan", "美団"),
            _I("DOUYIN", "抖音", "Douyin", "Douyin"),
            _I("DIANPING", "大众点评", "Dianping", "大衆点評"),
        ),
        extendable=True,
    ),
    _T(
        "mbr.membership_state",
        "会员卡状态",
        EDITABLE,
        (
            _I("VALID", "有效", "Valid", "有効", "green"),
            _I("NOT_STARTED", "未开始", "Not started", "開始前", "orange"),
            _I("EXPIRED", "已到期", "Expired", "期限切れ", "gray"),
            _I("SUSPENDED", "已停用", "Disabled", "無効", "red"),
            _I("REFUNDED", "已退款", "Refunded", "返金済み", "gray"),
        ),
    ),
    _T(
        "mbr.redemption_status",
        "积分兑换状态",
        EDITABLE,
        (
            _I("PENDING", "待领取", "Unclaimed", "未受付", "brand"),
            _I("USED", "已领取", "Collected", "受け取り済み", "green"),
            _I("ISSUED", "已发券", "Coupon sent", "クーポン送付済み", "green"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
            _I("EXPIRED", "已过期", "Expired", "期限切れ", "gray"),
        ),
    ),
    _T(
        "mbr.wallet_type",
        "储值流水类型",
        NONE,
        (
            _I("TOPUP", "充值", "Top-up", "チャージ"),
            _I("BONUS", "充值赠送", "Top-up bonus", "チャージ特典"),
            _I("SPEND", "消费", "Spend", "利用"),
            _I("REFUND", "退款", "Refund", "返金"),
            _I("REVERSAL", "调整", "Adjustment", "調整"),
        ),
    ),
    _T(
        "mbr.points_kind",
        "积分来源",
        NONE,
        (
            _I("EARN_SPEND", "消费", "Spend", "利用"),
            _I("EARN_VISIT", "到店", "Visit", "来店"),
            _I("EARN_RATING", "评分", "Rating", "評価"),
            _I("EARN_REFERRAL", "邀请好友", "Invite friends", "友達紹介"),
            _I("REDEEM", "兑换", "Redeem", "交換"),
            _I("REDEEM_RETURN", "兑换退回", "Redeem returned", "交換取消"),
            _I("REVERSE", "退款扣回", "Refund clawback", "返金による減算"),
            _I("EXPIRE", "过期", "Expired", "期限切れ"),
            _I("ADJUST", "门店调整", "Store adjustment", "店舗による調整"),
        ),
    ),
    _T(
        "mbr.stage",
        "会员生命周期阶段",
        NONE,
        (
            _I("NEVER", "未到店", "Never visited", "未来店"),
            _I("NEW", "新客", "New", "新規"),
            _I("ACTIVE", "活跃", "Active", "アクティブ"),
            _I("DORMANT", "沉睡", "Dormant", "休眠"),
            _I("LOST", "流失", "Lost", "離脱"),
        ),
    ),
    _T(
        "mbr.segment",
        "会员价值分组",
        NONE,
        (
            _I("VALUE", "重要价值", "High value", "重要顧客"),
            _I("RETAIN", "重要挽留", "Retain", "重要・要引き留め"),
            _I("POTENTIAL", "潜力", "Potential", "見込み"),
            _I("GENERAL", "一般", "General", "一般"),
            _I("NONE", "未到店", "Never visited", "未来店"),
        ),
    ),
    _T(
        "mbr.member_filter",
        "自动化的会员范围",
        NONE,
        (
            _I("ALL", "全部", "All", "すべて"),
            _I("MEMBER", "只会员", "Members only", "会員のみ"),
            _I("NON_MEMBER", "只非会员", "Non-members only", "非会員のみ"),
        ),
    ),
    _T(
        "mbr.badge_kind",
        "徽章条件",
        NONE,
        (
            _I("TITLES_PLAYED", "玩过的作品数", "Titles played", "プレイしたタイトル数"),
            _I("VISITS", "到店天数", "Visit days", "来店日数"),
            _I(
                "MECHANIC",
                "玩过某机制的作品数",
                "Titles played with a mechanic",
                "特定メカニクスのタイトル数",
            ),
            _I("RATINGS", "评分次数", "Ratings given", "評価回数"),
        ),
    ),
    _T(
        "rsv.reservation_status",
        "预约状态",
        EDITABLE,
        (
            _I("PENDING", "待付押金", "Awaiting deposit", "デポジット待ち", "orange"),
            _I("CONFIRMED", "已确认", "Confirmed", "確定", "green"),
            _I("ARRIVED", "已到店", "Arrived", "来店済み", "green"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
            _I("NO_SHOW", "爽约", "No-show", "無断キャンセル", "red"),
        ),
    ),
    _T(
        "rsv.party_status",
        "拼团状态",
        EDITABLE,
        (
            _I("OPEN", "招募中", "Recruiting", "募集中", "brand"),
            _I("CONFIRMED", "已成团", "Group formed", "成立", "green"),
            _I("COMPLETED", "已结束", "Ended", "終了", "gray"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ),
    ),
    _T(
        "rsv.experience",
        "拼团经验要求",
        NONE,
        (
            _I("ANY", "经验不限", "Any experience", "経験不問"),
            _I("PLAYED", "需玩过", "Must have played", "プレイ経験者"),
            _I("EXPERT", "需熟练", "Experienced only", "熟練者のみ"),
        ),
    ),
    _T(
        "ops.ticket_status",
        "工单状态",
        EDITABLE,
        (
            _I("OPEN", "待处理", "Pending", "未対応", "brand"),
            _I("IN_PROGRESS", "处理中", "Processing", "処理中", "orange"),
            _I("DONE", "已完成", "Done", "完了", "green"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ),
    ),
    _T(
        "ops.ticket_type",
        "工单类型",
        NONE,
        (
            _I("CALL", "呼叫店员", "Call staff", "スタッフ呼び出し"),
            _I("CHECKOUT_HELP", "结账协助", "Checkout help", "会計サポート"),
            _I("ORDER", "点单", "Order", "注文"),
            _I("TEACH", "教学", "Teaching", "インスト"),
            _I("RULES", "规则讲解", "Rules explanation", "ルール解説"),
            _I("CLEAN", "清理", "Cleanup", "片付け"),
            _I("RESHELVE", "归位", "Reshelve", "棚戻し"),
            _I("REPAIR", "维修", "Repair", "修理"),
            _I("OTHER", "其他", "Other", "その他"),
        ),
    ),
    _T(
        "ops.exception_type",
        "异常类型",
        NONE,
        (
            _I("DEBT", "欠款", "Outstanding", "未払い"),
            _I("BAD_DEBT", "坏账", "Written off", "貸倒れ"),
            _I("OVERTIME_SEAT", "超时未结账", "Overtime, not checked out", "時間超過・未会計"),
            _I("PAYMENT_MISMATCH", "支付金额不符", "Payment amount mismatch", "支払金額の不一致"),
            _I("PAID_ON_VOID", "作废后到账", "Paid after void", "無効後の入金"),
            _I("RENTAL_OVERDUE", "租借逾期", "Rental overdue", "レンタル延滞"),
            _I("DEVICE_OFFLINE", "设备离线", "Device offline", "デバイスオフライン"),
            _I("REFUND_FAILED", "退款失败", "Refund failed", "返金失敗"),
        ),
    ),
    _T(
        "ops.checklist_kind",
        "检查清单类型",
        NONE,
        (
            _I("OPEN", "开店", "Opening", "開店"),
            _I("DAILY", "日常", "Daily", "日常"),
            _I("CLOSE", "闭店", "Closing", "閉店"),
        ),
    ),
    _T(
        "ops.unmet_kind",
        "未满足需求类型",
        NONE,
        (
            _I("TABLE_FULL", "满桌被拒", "Turned away (full)", "満席でお断り"),
            _I(
                "GAME_UNAVAILABLE",
                "想玩的桌游没有",
                "Wanted game unavailable",
                "遊びたいゲームがない",
            ),
            _I("OTHER", "其他", "Other", "その他"),
        ),
    ),
    _T(
        "gam.copy_status",
        "库存状态",
        EDITABLE,
        (
            _I("ON_SHELF", "在架", "On shelf", "棚にあり", "green"),
            _I("ON_TABLE", "在桌", "On table", "卓上", "brand"),
            _I("TO_RESHELVE", "待归位", "To reshelve", "返却待ち", "orange"),
            _I("INSPECTION", "检查中", "Under inspection", "点検中", "orange"),
            _I("MAINTENANCE", "维修中", "In repair", "修理中", "red"),
            _I("RENTED", "已租出", "Rented out", "レンタル中", "violet"),
            _I("RETIRED", "已退役", "Retired", "退役済み", "gray"),
        ),
    ),
    _T(
        "gam.rental_status",
        "租借状态",
        EDITABLE,
        (
            _I("PENDING", "待付押金", "Awaiting deposit", "デポジット待ち", "orange"),
            _I("ACTIVE", "租借中", "Rented out", "レンタル中", "brand"),
            _I("OVERDUE", "已逾期", "Overdue", "延滞中", "red"),
            _I("RETURNED", "已归还", "Returned", "返却済み", "green"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
            _I("LOST", "已丢失", "Lost", "紛失", "red"),
        ),
    ),
    _T(
        "gam.arrival_status",
        "到店状态",
        NONE,
        (
            _I("ARRIVED", "已到店", "Arrived", "入荷済み"),
            _I("CROWDFUNDING", "众筹中", "Crowdfunding", "クラファン中"),
            _I("IN_TRANSIT", "在路上", "In transit", "輸送中"),
        ),
    ),
    _T(
        "gam.condition",
        "配件状况",
        NONE,
        (
            _I("OK", "完好", "Intact", "良好"),
            _I("MISSING", "缺件", "Missing parts", "欠品"),
            _I("DAMAGED", "损坏", "Damaged", "破損"),
        ),
    ),
    _T(
        "gam.inspect_reason",
        "配件检查原因",
        NONE,
        (
            _I("USAGE", "使用次数到了", "Usage count reached", "使用回数に到達"),
            _I("AGE", "间隔天数到了", "Interval reached", "間隔日数に到達"),
            _I("MANUAL", "手动发起", "Manual", "手動"),
        ),
    ),
    _T(
        "gam.relation_kind",
        "桌游关系",
        NONE,
        (
            _I("REQUIRES", "需要", "Requires", "必要"),
            _I("COMPATIBLE_WITH", "兼容", "Compatible with", "互換"),
            _I("LANGUAGE_VARIANT_OF", "另一语言版本", "Language variant of", "別言語版"),
        ),
    ),
    _T(
        "gam.placement_end_reason",
        "离桌原因",
        NONE,
        (
            _I("MOVED", "改桌", "Table change", "テーブル変更"),
            _I("CORRECTED", "修正桌号", "Table no. correction", "テーブル番号の訂正"),
            _I("RESHELVED", "归位", "Reshelve", "棚戻し"),
            _I("TABLE_RELEASED", "桌位释放", "Table released", "テーブル解放"),
            _I("MAINTENANCE", "送修", "Sent for repair", "修理に出す"),
        ),
    ),
    _T(
        "gam.match_result",
        "对局结果",
        NONE,
        (
            _I("WIN", "胜", "Win", "勝ち"),
            _I("LOSE", "负", "Loss", "負け"),
            _I("DRAW", "平", "Draw", "引き分け"),
            _I("NONE", "不记", "Not recorded", "記録しない"),
        ),
    ),
    _T(
        "gam.tag_kind",
        "标签类型",
        NONE,
        (
            _I("QR", "二维码", "QR code", "QRコード"),
            _I("NFC", "NFC", "NFC", "NFC"),
            _I("UHF", "UHF", "UHF", "UHF"),
        ),
    ),
    _T(
        "gam.purchase_channel",
        "采购渠道",
        NONE,
        (
            _I("ONLINE", "网店", "Online shop", "オンラインショップ"),
            _I("STORE", "实体店", "Physical store", "実店舗"),
            _I("CROWDFUND", "众筹", "Crowdfunding", "クラウドファンディング"),
            _I("SECONDHAND", "二手", "Second-hand", "中古"),
            _I("GIFT", "赠送", "Gift", "贈答"),
            _I("OTHER", "其他", "Other", "その他"),
        ),
        extendable=True,
    ),
    _T(
        "gam.maintenance_kind",
        "维护类型",
        NONE,
        (
            _I("REPAIR", "修补", "Repair", "補修", required=True),
            _I("PARTS", "补配件", "Replace parts", "部品補充"),
            _I("CLEAN", "清洁", "Cleaning", "清掃"),
            _I("OTHER", "其他", "Other", "その他", required=True),
        ),
        extendable=True,
    ),
    _T(
        "dat.quality_status",
        "数据质量问题状态",
        EDITABLE,
        (
            _I("OPEN", "未处理", "Open", "未対応", "orange"),
            _I("RESOLVED", "已恢复", "Recovered", "復旧済み", "green"),
            _I("IGNORED", "已忽略", "Dismissed", "無視済み", "gray"),
        ),
    ),
    _T(
        "dat.quality_kind",
        "数据质量问题种类",
        NONE,
        (
            _I("LONG_SEAT", "计时超长", "Timer too long", "計時が長すぎる"),
            _I(
                "OPEN_PAST_DAY",
                "前一营业日未结束",
                "Previous business day not closed",
                "前営業日が未終了",
            ),
            _I("EVENT_FAILED", "事件投递失败", "Event delivery failed", "イベント配信失敗"),
            _I("JOB_FAILING", "定时任务报错", "Scheduled job error", "定期ジョブのエラー"),
            _I("TRACK_SKEW", "埋点时钟偏差", "Tracking clock skew", "トラッキング時刻のずれ"),
            _I("BACKUP_STALE", "备份过期", "Backup outdated", "バックアップが古い"),
        ),
    ),
    _T(
        "dat.weather",
        "天气",
        NONE,
        (
            _I("SUNNY", "晴", "Sunny", "晴れ"),
            _I("CLOUDY", "多云 / 阴", "Cloudy", "曇り"),
            _I("RAIN", "雨", "Rain", "雨"),
            _I("SNOW", "雪", "Snow", "雪"),
            _I("OTHER", "其他", "Other", "その他"),
        ),
    ),
    _T(
        "dat.school_kind",
        "校历类型",
        NONE,
        (
            _I("TERM", "上课", "In term", "授業期間"),
            _I("EXAM", "考试周", "Exam week", "試験週間"),
            _I("VACATION", "假期", "Vacation", "休暇"),
        ),
    ),
    _T(
        "dat.calendar_day_type",
        "报表的日子类型",
        NONE,
        (
            _I("WORKDAY", "工作日", "Weekday", "平日"),
            _I("WEEKEND", "周末", "Weekend", "週末"),
            _I("HOLIDAY", "节假日", "Holiday", "祝日"),
        ),
    ),
    _T(
        "dat.weather_source",
        "天气来源",
        NONE,
        (
            _I("MANUAL", "手工", "Manual", "手入力"),
            _I("IMPORT", "导入", "Import", "インポート"),
            _I("ADAPTER", "自动", "Auto", "自動"),
        ),
    ),
    _T(
        "dat.forecast_basis",
        "预测依据",
        NONE,
        (
            _I("SAME_WEEKDAY", "同类型同星期", "Same day type & weekday", "同じ日種別・曜日"),
            _I("SAME_TYPE", "同类型", "Same day type", "同じ日種別"),
            _I(
                "TYPE_ONLY",
                "同类型（不分校历）",
                "Same day type (ignoring term calendar)",
                "同じ日種別（学年暦を問わない）",
            ),
            _I("INSUFFICIENT", "数据不足", "Not enough data", "データ不足"),
        ),
    ),
    _T(
        "dat.metric_category",
        "指标分类",
        NONE,
        (
            _I("REVENUE", "营收", "Revenue", "売上"),
            _I("TRAFFIC", "客流与桌位", "Traffic & tables", "客数とテーブル"),
            _I("GAMES", "桌游", "Games", "ボードゲーム"),
            _I("LIVE", "实时", "Live", "リアルタイム"),
            _I("QUALITY", "质量", "Quality", "品質"),
            _I("OPS", "运营", "Operations", "運営"),
            _I("MARKETING", "获客", "Acquisition", "集客"),
        ),
    ),
    _T(
        "dat.play_slot",
        "到店时段",
        NONE,
        (
            _I("AFTERNOON", "下午", "Afternoon", "午後"),
            _I("EVENING", "晚上", "Evening", "夜"),
            _I("NIGHT", "深夜", "Late night", "深夜"),
        ),
    ),
    _T(
        "iot.tag_state",
        "标签推断状态",
        EDITABLE,
        (
            _I("UNKNOWN", "未知", "Unknown", "不明", "gray"),
            _I("CANDIDATE", "候选", "Candidate", "候補", "brand"),
            _I("CONFIRMED", "已确认", "Confirmed", "確定", "green"),
            _I("UNCERTAIN", "不确定", "Uncertain", "不確実", "orange"),
            _I("MISSING", "没读到", "Not read", "未検出", "red"),
        ),
    ),
    _T(
        "iot.suggestion_status",
        "登记建议状态",
        EDITABLE,
        (
            _I("OPEN", "待处理", "Pending", "未対応", "orange"),
            _I("ACCEPTED", "已登记", "Checked in", "登録済み", "green"),
            _I("DISMISSED", "已忽略", "Dismissed", "無視済み", "gray"),
            _I("EXPIRED", "已过期", "Expired", "期限切れ", "gray"),
        ),
    ),
    _T(
        "iot.zone_kind",
        "识别区域类型",
        NONE,
        (
            _I("TABLE", "桌位", "Table", "テーブル"),
            _I("SHELF", "货架", "Shelf", "棚"),
            _I("OTHER", "其他", "Other", "その他"),
        ),
    ),
    _T(
        "agt.card_status",
        "助手卡片状态",
        EDITABLE,
        (
            _I("PROPOSED", "待确认", "Unconfirmed", "未確認", "orange"),
            _I("CONFIRMED", "已完成", "Done", "完了", "green"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ),
    ),
    _T(
        "agt.job_status",
        "助手任务状态",
        EDITABLE,
        (
            _I("QUEUED", "排队中", "Queued", "待機中", "gray"),
            _I("RUNNING", "进行中", "In progress", "進行中", "brand"),
            _I("DONE", "已完成", "Done", "完了", "green"),
            _I("FAILED", "失败", "Failed", "失敗", "red"),
            _I("CANCELLED", "已取消", "Cancelled", "キャンセル済み", "gray"),
        ),
    ),
    _T(
        "agt.subject_kind",
        "提问的人",
        NONE,
        (
            _I("VISITOR", "未入桌顾客", "Customer not seated", "未着席の顧客"),
            _I("SEATED", "在桌顾客", "Seated customer", "着席中の顧客"),
            _I("STAFF", "店员", "Staff", "スタッフ"),
            _I("MANAGER", "店长", "Manager", "店長"),
        ),
    ),
    _T(
        "agt.report_kind",
        "助手引用的报表",
        NONE,
        (
            _I("OVERVIEW", "店铺状况", "Store overview", "店舗状況"),
            _I("OPS", "运营报表", "Operations report", "運営レポート"),
            _I("CHANNELS", "渠道报表", "Channel report", "チャネルレポート"),
            _I("FORECAST", "经营预测", "Forecast", "経営予測"),
            _I("PAYBACK", "桌游回本", "Game payback", "ゲーム回収"),
            _I("PURCHASE", "采购建议", "Purchase suggestions", "購入提案"),
        ),
    ),
    _T(
        "rul.level",
        "桌游难度",
        NONE,
        (
            _I("BEGINNER", "适合新手", "Beginner-friendly", "初心者向け"),
            _I("MEDIUM", "中等", "Medium", "ふつう"),
            _I("HARD", "较难", "Challenging", "難しめ"),
        ),
    ),
    _T(
        "rul.source_kind",
        "规则资料种类",
        NONE,
        (
            _I("RULEBOOK", "规则书", "Rulebook", "ルールブック"),
            _I("GLOSSARY", "术语表", "Glossary", "用語集"),
            _I("ERRATA", "勘误", "Errata", "正誤表"),
            _I("FAQ", "官方 FAQ", "Official FAQ", "公式 FAQ"),
            _I("REPLY", "官方回复", "Official reply", "公式回答"),
        ),
    ),
    _T(
        "rul.kb_status",
        "规则库状态",
        EDITABLE,
        (
            _I("DRAFT", "草稿", "Draft", "下書き", "orange"),
            _I("PUBLISHED", "已发布", "Published", "公開中", "green"),
            _I("RETIRED", "已退役", "Retired", "旧版", "gray"),
        ),
    ),
    _T(
        "rul.sheet_status",
        "计分表状态",
        EDITABLE,
        (
            _I("DRAFT", "草稿", "Draft", "下書き", "orange"),
            _I("PUBLISHED", "已发布", "Published", "公開中", "green"),
            _I("REVIEW", "等待复核", "Needs review", "要確認", "red"),
            _I("DISABLED", "已停用", "Disabled", "停止中", "gray"),
            _I("RETIRED", "已被新版取代", "Replaced", "旧版", "gray"),
        ),
    ),
    _T(
        "rul.patch_kind",
        "补丁卡种类",
        NONE,
        (
            _I("ERRATA", "勘误", "Errata", "正誤表"),
            _I("FAQ", "官方问答", "Official Q&A", "公式 Q&A"),
            _I("PITFALL", "易错点", "Common mistake", "間違えやすい点"),
            _I("UNCLEAR", "规则没写清楚", "Unclear rule", "ルールが不明確"),
            _I("HOUSE", "本店的约定", "House rule", "当店の取り決め"),
        ),
    ),
    _T(
        "rul.patch_status",
        "补丁卡状态",
        EDITABLE,
        (
            _I("AUTO", "自动核对通过", "Auto-checked", "自動確認済み", "brand"),
            _I("STAFF", "店员已确认", "Confirmed by staff", "スタッフ確認済み", "green"),
            _I("UNCLEAR", "规则没写清楚", "Unclear rule", "ルールが不明確", "gray"),
            _I("PENDING", "待确认", "Unconfirmed", "未確認", "orange"),
        ),
    ),
    _T(
        "rul.test_kind",
        "规则测试题种类",
        NONE,
        (
            _I("PITFALL", "易错点题", "Common mistake", "間違えやすい問題"),
            _I("NORMAL", "普通题", "Regular", "通常の問題"),
            _I("NONE", "规则没写到的题", "Not in the rules", "ルールにない問題"),
        ),
    ),
    _T(
        "rul.test_grade",
        "规则测试判定",
        EDITABLE,
        (
            _I("RIGHT", "答对", "Right", "正解", "green"),
            _I("WRONG", "答错或编造", "Wrong or made up", "誤答・捏造", "red"),
            _I("MISS", "没答对", "Not answered", "未回答", "orange"),
            _I("BROKEN", "测试出错", "Test failed", "テスト失敗", "red"),
        ),
    ),
    _T(
        "rul.lesson_part",
        "讲解单元种类",
        NONE,
        (
            _I("GOAL", "目标", "Goal", "目的"),
            _I("SETUP", "准备", "Setup", "準備"),
            _I("TURN", "回合流程", "Turn", "手番の流れ"),
            _I("ACTION", "关键行动", "Key actions", "主なアクション"),
            _I("END", "结束和算分", "End and scoring", "終了と得点計算"),
            _I("PITFALL", "容易玩错", "Common mistakes", "間違えやすい点"),
            _I("ROLE", "角色", "Role", "役割"),
            _I("DEMO", "第一回合", "First turn", "最初の手番"),
        ),
    ),
    _T(
        "rul.lesson_stage",
        "讲解单元时机",
        NONE,
        (
            _I("OPENING", "开局前", "Before you start", "開始前"),
            _I("LATER", "用到再看", "When it comes up", "必要になったら"),
            _I("ROLE", "角色", "Role", "役割"),
        ),
    ),
    _T(
        "rul.section_origin",
        "规则段落来历",
        NONE,
        (
            _I("ORIGINAL", "原文", "Original text", "原文"),
            _I("TRANSCRIBED", "照图转写", "Transcribed from images", "図から書き起こし"),
            _I("EDITED", "整理过", "Edited", "編集済み"),
        ),
    ),
    _T(
        "plt.audit_module",
        "审计模块",
        NONE,
        (
            _I("iam.", "身份与员工", "Identity & staff", "IDとスタッフ"),
            _I("str.", "门店", "Store", "店舗"),
            _I("ses.", "桌位会话", "Table session", "テーブルセッション"),
            _I("gam.", "桌游", "Games", "ボードゲーム"),
            _I("txn.", "交易", "Transactions", "取引"),
            _I("mbr.", "会员", "Member", "会員"),
            _I("rsv.", "预约拼团", "Reservations & group play", "予約と募集卓"),
            _I("ops.", "运营", "Operations", "運営"),
            _I("dat.", "数据", "Data", "データ"),
            _I("iot.", "设备", "Devices", "デバイス"),
            _I("rul.", "规则助手", "Rules assistant", "ルールアシスタント"),
            _I("agt.", "门店助手", "Store assistant", "店舗アシスタント"),
            _I("plt.", "平台", "Platform", "プラットフォーム"),
        ),
    ),
)

BY_CODE: dict[str, DictType] = {t.code: t for t in TYPES}
