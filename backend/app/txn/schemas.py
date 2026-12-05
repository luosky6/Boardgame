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
    quote_expires_at: datetime | None
    expired: bool
    overpaid: bool
    payment_in_progress: bool
    created_at: datetime
    paid_at: datetime | None
    lines: list[OrderLineOut] = []
    payments: list[PaymentOut] = []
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
    kind: str  # CHECKOUT / SEAT_DEBT / MEMBERSHIP / TOPUP
    total_fen: int
    paid_fen: int
    due_fen: int
    wallet_allowed: bool  # 能否用储值支付（充值订单不能）
    wallet_price_fen: int  # 用储值付清时的应付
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
