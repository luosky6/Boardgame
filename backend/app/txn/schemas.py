"""TXN 的请求 / 响应模型。金额一律整数分（Fen，严格整数）。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.auth import Reason
from app.core.money import Fen
from app.plt.service import dicts
from app.txn.pricing import PricingConfig

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


OverpayState = Literal["PENDING", "REFUNDED"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 价格版本与节假日 ----------


class PricingVersionIn(BaseModel):
    name: Name
    config: PricingConfig


class PricingVersionUpdate(PricingVersionIn):
    version: int


class PublishIn(BaseModel):
    effective_from: datetime
    version: int


class PricingVersionOut(_Out):
    id: uuid.UUID
    version_no: int
    name: str
    config: PricingConfig
    status: str
    effective_from: datetime | None
    effective_to: datetime | None
    created_at: datetime
    version: int


class PublicRate(BaseModel):
    """公开的单价和封顶（S26）；cap_fen 为空表示不封顶。RUL 按店长设置去掉不显示的项目。"""

    hourly_fen: int | None
    cap_fen: int | None


class PublicPriceRow(BaseModel):
    table_type: str
    workday: PublicRate | None
    holiday: PublicRate | None


class PublicOvertime(BaseModel):
    mode: Literal["HOURLY", "FIXED"]
    fen: int


class PublicPrices(BaseModel):
    """当前生效的桌费（S26，桌游助手公开显示）。只有价格，不含版本名称和编号。"""

    today: Literal["WORKDAY", "HOLIDAY"]
    rows: list[PublicPriceRow]
    start_minutes: int
    overtime: PublicOvertime | None


class HolidayItem(BaseModel):
    day: date
    day_type: Literal["WORKDAY", "HOLIDAY"]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)] | None = None


class HolidaysIn(BaseModel):
    """整年替换：只能包含该年的日期。"""

    year: Annotated[int, Field(ge=2000, le=2100)]
    items: list[HolidayItem]


# ---------- 订单与支付 ----------


class OrderLineOut(_Out):
    id: uuid.UUID
    seq: int
    kind: str
    ref_type: str | None
    ref_id: uuid.UUID | None
    description: str
    desc_code: str | None
    desc_params: dict[str, Any]
    minutes: int | None
    amount_fen: int
    snapshot: dict[str, Any]
    reason: str | None
    created_at: datetime


class PaymentOut(_Out):
    id: uuid.UUID
    channel: str
    amount_fen: int
    status: str
    created_at: datetime
    confirmed_at: datetime | None


class OrderOut(_Out):
    id: uuid.UUID
    code: str
    pay_code: str
    pay_url: str  # 订单码内容：{public_base_url}/p/<支付码>，只用来打开 C-07
    business_day: date
    bill_to_user_id: uuid.UUID | None
    source_type: str
    source_id: uuid.UUID
    status: str
    subtotal_fen: int
    adjust_fen: int
    total_fen: int
    paid_fen: int
    due_fen: int
    wallet_discountable_fen: int  # 可享受储值支付折扣的金额
    wallet_price_fen: int  # 用储值付清时的应付（无折扣时等于 due_fen）
    wallet_cap_fen: int  # 储值最多能付多少（不允许储值的商品除外）
    refunded_fen: int
    quote_expires_at: datetime | None
    expired: bool
    overpaid: bool
    overpayment_pending_fen: int = 0  # 实收中仍需退回的部分，处理中的退款不算已退
    overpay_state: OverpayState | None = None  # 有值时代替 status 展示
    payment_in_progress: bool
    created_at: datetime
    paid_at: datetime | None
    lines: list[OrderLineOut] = []
    payments: list[PaymentOut] = []
    refunds: list[RefundOut] = []
    vouchers: list[VoucherRedemptionOut] = []
    server_time: datetime


class OrderBrief(_Out):
    id: uuid.UUID
    code: str
    pay_code: str
    business_day: date
    source_type: str
    status: str
    total_fen: int
    paid_fen: int
    refunded_fen: int = 0
    overpaid: bool = False
    overpay_state: OverpayState | None = None  # 有值时代替 status 展示
    overpayment_pending_fen: int = 0  # 多收还没退的钱（S52）
    created_at: datetime


class OfflinePaymentIn(BaseModel):
    channel: Literal["CASH", "OTHER_OFFLINE"]
    amount_fen: Fen


class AdjustIn(BaseModel):
    """改价。

    DISCOUNT 按整数百分比打折（90 = 9 折）；ROUND_OFF 抹零（减去 amount_fen）；
    WAIVE 免单（减免全部未付）。
    """

    kind: Literal["DISCOUNT", "ROUND_OFF", "WAIVE"]
    rate_pct: Annotated[int, Field(ge=1, le=99)] | None = None
    amount_fen: Fen | None = None
    reason: Reason


# ---------- 顾客：订单码支付、欠款 ----------


class PayLineOut(BaseModel):
    description: str
    desc_code: str | None
    desc_params: dict[str, Any]
    minutes: int | None
    amount_fen: int


class PayCouponOption(BaseModel):
    """支付页可选的券：在这张订单上能减多少（0 = 用不了）。"""

    id: uuid.UUID
    name: str
    kind: str
    expires_at: datetime
    off_fen: int
    current: bool


class PayOrderOut(BaseModel):
    """C-07：订单公开视图。只含访客编号、分钟、金额，不含其他人的身份。"""

    code: str
    status: str
    kind: str  # CHECKOUT / SEAT_DEBT / MEMBERSHIP / TOPUP / PRODUCT
    total_fen: int
    paid_fen: int
    due_fen: int
    wallet_allowed: bool  # 能否用储值支付（充值订单、全是不允许储值的商品时不能）
    wallet_price_fen: int  # 用储值付清时的应付
    wallet_cap_fen: int  # 储值最多能付多少（不允许储值的商品要用其他方式付）
    my_wallet_fen: int  # 打开者自己的储值余额
    quote_expires_at: datetime | None
    expired: bool
    lines: list[PayLineOut]
    server_time: datetime
    coupon_changeable: bool = False  # 能否在这里换券（S10a spec §4.2）
    coupons: list[PayCouponOption] = Field(default_factory=list)


class PayInitOut(BaseModel):
    payment_id: uuid.UUID
    amount_fen: int
    payload: dict[str, str]


class PaymentStatusOut(BaseModel):
    payment_id: uuid.UUID
    order_code: str
    channel: str
    status: str
    order_status: str
    overpaid: bool = False  # 付款已确认但订单出现多收，顾客应向店员核对
    amount_fen: int
    expires_at: datetime | None  # 到时没付就关闭；结果页据此决定轮询到何时（S28d）
    server_time: datetime


class DebtLookupIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]


class UserDebtsOut(BaseModel):
    user_id: uuid.UUID
    user_code: str
    nickname: str | None
    orders: list[OrderBrief]
    total_due_fen: int


# ---------- SES 调用 TXN 的入参（service 层） ----------


@dataclass(frozen=True)
class SeatSegment:
    table_id: uuid.UUID
    start: datetime
    end: datetime


@dataclass(frozen=True)
class SeatQuoteItem:
    """一个玩家的计费输入：分段来自换桌记录（SES 提供），TXN 自己向 STR 查桌型。"""

    seat_id: uuid.UUID
    label: str
    user_id: uuid.UUID | None
    segments: tuple[SeatSegment, ...]


class WalletPayIn(BaseModel):
    """店员扫顾客动态会员码扣储值。"""

    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    # 店员确认时看到的储值价（wallet_price_fen）；和现在不同就不扣（S45）。旧页面不带
    expected_fen: int | None = Field(default=None, ge=0)


class MembershipOrderIn(BaseModel):
    product_id: uuid.UUID
    user_id: uuid.UUID | None = None  # 店员代下时填顾客（来自扫码识别）


class TopupOrderIn(BaseModel):
    amount_fen: Fen
    user_id: uuid.UUID | None = None


# ---------- 商品与点单（S5c） ----------

Code = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=16, pattern=r"^[A-Za-z0-9_-]+$"
    ),
]
ShortName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Desc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Sort = Annotated[int, Field(ge=0, le=9999)]


class CategoryIn(BaseModel):
    name: ShortName
    sort: Sort = 0
    pay_timing: Literal["AT_CHECKOUT", "IMMEDIATE"]
    wallet_allowed: bool = True
    member_discount_allowed: bool = True
    wallet_discount_allowed: bool = True
    active: bool = True


class CategoryUpdate(CategoryIn):
    version: int


class CategoryOut(_Out):
    id: uuid.UUID
    name: str
    sort: int
    pay_timing: str
    wallet_allowed: bool
    member_discount_allowed: bool
    wallet_discount_allowed: bool
    active: bool
    version: int


class CatalogProductIn(BaseModel):
    category_id: uuid.UUID
    code: Code
    name: ShortName
    price_fen: Annotated[int, Field(strict=True, gt=0, le=10_000_000)]
    status: Literal["ON_SALE", "OFF_SALE"] = "ON_SALE"
    sort: Sort = 0
    description: Desc | None = None


class CatalogProductUpdate(CatalogProductIn):
    version: int


class CatalogProductOut(_Out):
    id: uuid.UUID
    category_id: uuid.UUID
    code: str
    name: str
    price_fen: int
    status: str
    sort: int
    description: str | None
    version: int


class CatalogCategory(BaseModel):
    id: uuid.UUID
    name: str
    pay_timing: str
    products: list[CatalogProductOut]


class CatalogOut(BaseModel):
    categories: list[CatalogCategory]
    qty_max: int = 99  # 购物车单项数量上限（txn.settings.cart_qty_max，S23）


class TxnSettings(BaseModel):
    """配置 txn.settings（S23）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    cart_qty_max: Annotated[int, Field(ge=1, le=999)] = 99  # 购物车单项数量上限
    report_max_days: Annotated[int, Field(ge=1, le=366)] = 62  # 营业报表、总览的最长日期范围
    # 线上支付多少分钟没回调就关闭（S28d）；已发起的支付按发起时的值
    pay_timeout_minutes: Annotated[int, Field(ge=2, le=30)] = 5


class CartItem(BaseModel):
    product_id: uuid.UUID
    qty: Annotated[int, Field(strict=True, ge=1, le=999)]  # 实际上限读 txn.settings（S23）


class ProductOrderIn(BaseModel):
    """点单。店员代点必须带 seat_id；顾客不带（用自己计费中的玩家）。"""

    items: Annotated[list[CartItem], Field(min_length=1, max_length=20)]
    seat_id: uuid.UUID | None = None


class ChargeOut(_Out):
    id: uuid.UUID
    seat_id: uuid.UUID
    product_id: uuid.UUID
    name: str
    unit_price_fen: int
    qty: int
    status: str
    order_id: uuid.UUID | None
    created_at: datetime


class TruncatedItem(BaseModel):
    """同一商品分多条加入、合并后超过单项上限，被截到上限的条目（S23 追加）。"""

    product_id: uuid.UUID
    name: str
    requested_qty: int  # 合并后顾客请求的总数
    qty: int  # 实际下单数量（= 当时的单项上限）


class ProductOrderOut(BaseModel):
    charges: list[ChargeOut]  # 挂到结账的
    order: OrderOut | None  # 下单即付的商品订单
    truncated: list[TruncatedItem] = []  # 合并后被截到单项上限的商品；空表示没有截断


# ---------- 团购券（S5c） ----------


class VoucherTypeIn(BaseModel):
    platform: dicts.DictValue  # 字典 txn.voucher_platform
    name: ShortName
    kind: Literal["FIXED_AMOUNT", "HOURS"]
    face_fen: Annotated[int, Field(strict=True, gt=0, le=10_000_000)] | None = None
    hours: Annotated[int, Field(strict=True, ge=1, le=24)] | None = None
    settle_price_fen: Annotated[int, Field(strict=True, ge=0, le=10_000_000)]
    active: bool = True


class VoucherTypeUpdate(VoucherTypeIn):
    version: int


class VoucherTypeOut(_Out):
    id: uuid.UUID
    platform: str
    name: str
    kind: str
    face_fen: int | None
    hours: int | None
    settle_price_fen: int
    active: bool
    version: int


class VoucherRedeemIn(BaseModel):
    voucher_type_id: uuid.UUID
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=60)]
    seat_id: uuid.UUID | None = None  # HOURS 券必填


class VoucherRedemptionOut(_Out):
    id: uuid.UUID
    platform: str
    code: str
    payment_id: uuid.UUID
    seat_id: uuid.UUID | None
    amount_fen: int
    settle_price_fen: int
    status: str
    created_at: datetime


# ---------- 退款（S5c） ----------


class RefundIn(BaseModel):
    payment_id: uuid.UUID
    amount_fen: Annotated[int, Field(strict=True, gt=0)]
    reason: Reason
    line_ids: Annotated[list[uuid.UUID], Field(max_length=50)] = []
    # 储值付款人已注销时必填：钱实际从哪里退出去（S42）；其他情况不能填
    offline_channel: Literal["CASH", "OTHER_OFFLINE"] | None = None
    # 退款选项里的 excess_fen 原样带回；和现在的对不上说明别人刚退过或又到了一笔，拒绝（S51）
    expected_excess_fen: Annotated[int, Field(strict=True, ge=0)] | None = None


class RefundOut(_Out):
    id: uuid.UUID
    payment_id: uuid.UUID
    channel: str
    amount_fen: int
    status: str
    reason: str
    line_ids: list[str]
    created_at: datetime
    completed_at: datetime | None


class RefundOption(BaseModel):
    payment_id: uuid.UUID
    channel: str
    paid_fen: int
    refundable_fen: int  # 这笔支付未退的金额
    suggested_fen: int  # 参考金额
    full_only: bool  # 团购券只能全额
    offline_only: bool  # 储值付款人已注销：只能线下退本金并登记（S42）
    note: str  # 参考金额的算法说明


class RefundOptionsOut(BaseModel):
    order_id: uuid.UUID
    source_type: str
    excess_fen: int = 0  # 多收的钱里还能发起退款的部分（S51）
    options: list[RefundOption]


OrderOut.model_rebuild()


# ---------- 对账（S5d spec §4.1） ----------

ReconRef = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class ReconRowIn(BaseModel):
    """对方账单的一行。微信：PAY / REFUND + 单号；团购：VOUCHER + 券码，金额为结算价。"""

    kind: Literal["PAY", "REFUND", "VOUCHER"]
    ref: ReconRef
    amount_fen: Annotated[int, Field(strict=True, ge=0, le=100_000_000)]


class ReconIn(BaseModel):
    channel: Literal["WECHAT", "VOUCHER", "CASH", "OTHER_OFFLINE"]
    platform: dicts.DictValue | None = None  # 字典 txn.voucher_platform
    business_day: date
    rows: Annotated[list[ReconRowIn], Field(max_length=5000)] = []
    counted_fen: Annotated[int, Field(strict=True, ge=0, le=100_000_000)] | None = None


class ReconResolveIn(BaseModel):
    note: Reason


class ReconItemOut(_Out):
    id: uuid.UUID
    seq: int
    kind: str
    result: str
    ref_id: uuid.UUID | None
    order_id: uuid.UUID | None
    order_code: str | None = None
    external_ref: str | None
    internal_fen: int | None
    external_fen: int | None
    resolved_at: datetime | None
    resolution_note: str | None


class ReconBatchBrief(_Out):
    id: uuid.UUID
    channel: str
    platform: str | None
    business_day: date
    source: str
    status: str
    internal_fen: int
    external_fen: int
    matched_count: int
    diff_count: int
    created_at: datetime


class ReconBatchOut(ReconBatchBrief):
    items: list[ReconItemOut]


# ---------- 支付 / 退款列表（S5d spec §4.3） ----------


class PaymentRow(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    order_code: str
    channel: str
    amount_fen: int
    confirmed_at: datetime
    by_staff: bool  # 店员登记的（线下、团购券、扫码扣储值）


class RefundRow(BaseModel):
    id: uuid.UUID
    order_id: uuid.UUID
    order_code: str
    channel: str
    paid_channel: str  # 原支付渠道；和 channel 不同就是线下退的储值（S42）
    by_name: str | None  # 经手人
    amount_fen: int
    status: str
    reason: str
    created_at: datetime
    completed_at: datetime | None


# ---------- 收入日报（S5d spec §4.2） ----------


class DailyReport(BaseModel):
    """一天（或合计）的收入与收款。负数项（优惠、退款）按负数给出。"""

    business_day: date | None  # 合计行为空
    seat_time_fen: int = 0
    product_fen: int = 0
    member_discount_fen: int = 0  # REDEMPTION + MEMBER_DISCOUNT（≤ 0）
    promotion_discount_fen: int = 0  # PROMOTION + COUPON（≤ 0，S10a）
    wallet_discount_fen: int = 0  # ≤ 0
    adjustment_fen: int = 0  # ≤ 0
    wallet_bonus_fen: int = 0  # 储值赠送抵扣（≤ 0）
    voucher_diff_fen: int = 0  # 团购券差价：结算价 − 抵扣金额（≤ 0）
    membership_fen: int = 0  # 会员卡摊销
    refund_fen: int = 0  # 经营订单退款（≤ 0）
    deposit_forfeited_fen: int = 0  # 没收的押金（预约 S7a、租借 S12b）
    rental_fen: int = 0  # 租借费用：租金、逾期费、赔偿（S12b，付清时计入）
    revenue_fen: int = 0  # 经营收入
    collected: dict[str, int] = {}  # 收款：渠道 → 支付 − 退款
    membership_sales_fen: int = 0  # 售卡收款（不算收入）
    topup_principal_fen: int = 0
    topup_bonus_fen: int = 0
    wallet_spend_principal_fen: int = 0  # 储值消费（正数）
    wallet_spend_bonus_fen: int = 0
    wallet_refund_fen: int = 0  # 退回储值（正数）
    wallet_void_fen: int = 0  # 作废 / 扣回（正数）
    debt_new_fen: int = 0
    debt_repaid_fen: int = 0


class DailyReportOut(BaseModel):
    days: list[DailyReport]
    total: DailyReport
    wallet_principal_fen: int  # 全店当前储值余额
    wallet_bonus_fen: int
    debt_outstanding_fen: int  # 全店当前欠款余额


class HourRevenue(BaseModel):
    """营业日内一小时的经营收入（不含会员卡摊销，见 reports.hourly）"""

    hour: int  # 当地时钟的小时 0~23（跨午夜的营业日会出现 0、1…）
    start_at: datetime
    revenue_fen: int


# ---------- 自动优惠与优惠券（S10a） ----------


class PromotionIn(BaseModel):
    """config 按种类校验（txn/promotions.py 的各 Config 模型）。"""

    kind: Literal["TIME_DISCOUNT", "PACKAGE", "NEW_CUSTOMER"]
    name: ShortName
    stackable: bool = False
    active: bool = True
    config: dict[str, Any]
    valid_from: date | None = None
    valid_to: date | None = None


class PromotionUpdate(PromotionIn):
    version: int


class PromotionOut(_Out):
    id: uuid.UUID
    kind: str
    name: str
    stackable: bool
    active: bool
    config: dict[str, Any]
    valid_from: date | None
    valid_to: date | None
    version: int
    updated_at: datetime


class CouponTemplateIn(BaseModel):
    kind: Literal["AMOUNT_OFF", "PERCENT_OFF", "HOURS"]
    name: ShortName
    config: dict[str, Any]
    valid_days: Annotated[int, Field(strict=True, ge=1, le=365)]
    stackable: bool = False
    active: bool = True


class CouponTemplateUpdate(CouponTemplateIn):
    version: int


class CouponTemplateOut(_Out):
    id: uuid.UUID
    kind: str
    name: str
    config: dict[str, Any]
    valid_days: int
    stackable: bool
    active: bool
    version: int


class CouponIssueIn(BaseModel):
    template_id: uuid.UUID
    user_code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=20)]
    count: Annotated[int, Field(strict=True, ge=1, le=10)] = 1
    reason: Desc | None = None


class CouponOut(_Out):
    id: uuid.UUID
    template_id: uuid.UUID
    template_version: int
    kind: str
    name: str
    config: dict[str, Any]
    stackable: bool
    status: str
    expired: bool = False
    issued_at: datetime
    expires_at: datetime
    order_id: uuid.UUID | None
    used_at: datetime | None


class AdminCouponOut(CouponOut):
    user_id: uuid.UUID
    reason: str | None
    # 系统发券（积分兑换、自动化）的来源说明码 + 参数；手工发券和旧券为空（S22）
    source_code: str | None = None
    source_params: dict[str, Any] = Field(default_factory=dict)


class CouponApplyIn(BaseModel):
    coupon_id: uuid.UUID | None = None  # 空 = 不用券
