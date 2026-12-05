"""TXN 的请求 / 响应模型。金额一律整数分（Fen，严格整数）。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.auth import Reason
from app.core.money import Fen
from app.txn.pricing import PricingConfig

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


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
    minutes: int | None
    amount_fen: int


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


class PayInitOut(BaseModel):
    payment_id: uuid.UUID
    amount_fen: int
    payload: dict[str, str]


class PaymentStatusOut(BaseModel):
    payment_id: uuid.UUID
    status: str
    order_status: str
    amount_fen: int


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


class CartItem(BaseModel):
    product_id: uuid.UUID
    qty: Annotated[int, Field(strict=True, ge=1, le=99)]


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


class ProductOrderOut(BaseModel):
    charges: list[ChargeOut]  # 挂到结账的
    order: OrderOut | None  # 下单即付的商品订单


# ---------- 团购券（S5c） ----------


class VoucherTypeIn(BaseModel):
    platform: Annotated[
        str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Z0-9_]{1,16}$")
    ]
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
    note: str  # 参考金额的算法说明


class RefundOptionsOut(BaseModel):
    order_id: uuid.UUID
    source_type: str
    options: list[RefundOption]


OrderOut.model_rebuild()
