"""TXN 计费与交易模块的表（schema: txn）。字段说明见 docs/architecture/erd.md §5。

金额一律整数分（硬性规则 3）；订单行、支付只追加，金额不改（硬性规则 4）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    Date,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    and_,
    case,
    func,
    or_,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "txn"

# 价格版本
DRAFT = "DRAFT"
PUBLISHED = "PUBLISHED"
RETIRED = "RETIRED"

# 日类型
WORKDAY = "WORKDAY"
HOLIDAY = "HOLIDAY"

# 订单（state-machines §6）
QUOTED = "QUOTED"  # 待支付的报价，带 quote_expires_at
OUTSTANDING = "OUTSTANDING"  # 欠款（代结账转欠款）
PAID = "PAID"
VOIDED = "VOIDED"  # 取消结账或过期重报
WRITTEN_OFF = "WRITTEN_OFF"  # 坏账，终态，不计入收入
ORDER_STATUSES = (QUOTED, OUTSTANDING, PAID, VOIDED, WRITTEN_OFF)
PAYABLE = (QUOTED, OUTSTANDING)

# 订单来源
SRC_CHECKOUT = "CHECKOUT"
SRC_SEAT_DEBT = "SEAT_DEBT"
SRC_WRITE_OFF = "WRITE_OFF"
SRC_MEMBERSHIP = "MEMBERSHIP"  # 购买会员卡（S5b）
SRC_TOPUP = "TOPUP"  # 储值充值（S5b）
SRC_PRODUCT = "PRODUCT"  # 下单即付的商品（S5c）
SRC_DEPOSIT = "RSV_DEPOSIT"  # 预约押金（S7a），source_id = 预约 ID
SRC_RENTAL_DEPOSIT = "RENTAL_DEPOSIT"  # 租借押金（S12b），source_id = 租借 ID
SRC_RENTAL_FEE = "RENTAL_FEE"  # 租借费用：租金、逾期费、赔偿（S12b），算经营收入
DEPOSIT_SOURCES = (SRC_DEPOSIT, SRC_RENTAL_DEPOSIT)  # 押金：收款不算收入，没收后算
ORDER_SOURCES = (
    SRC_CHECKOUT,
    SRC_SEAT_DEBT,
    SRC_WRITE_OFF,
    SRC_MEMBERSHIP,
    SRC_TOPUP,
    SRC_PRODUCT,
    SRC_DEPOSIT,
    SRC_RENTAL_DEPOSIT,
    SRC_RENTAL_FEE,
)
TIME_SOURCES = (SRC_CHECKOUT, SRC_SEAT_DEBT)  # 时长费订单：享受会员权益、储值支付折扣
SERVED_SOURCES = (*TIME_SOURCES, SRC_RENTAL_FEE)  # 付款前服务已经提供（S51）

# 订单行
LINE_SEAT_TIME = "SEAT_TIME"
LINE_ADJUSTMENT = "ADJUSTMENT"
LINE_MEMBERSHIP = "MEMBERSHIP"
LINE_TOPUP = "TOPUP"
LINE_REDEMPTION = "REDEMPTION"  # 会员权益优惠（负数）
LINE_WALLET_DISCOUNT = "WALLET_DISCOUNT"  # 储值支付折扣（负数）
LINE_PRODUCT = "PRODUCT"  # 商品（S5c）
LINE_MEMBER_DISCOUNT = "MEMBER_DISCOUNT"  # 会员商品折扣（负数，S5c）
LINE_DEPOSIT = "DEPOSIT"  # 预约押金（S7a）
LINE_PROMOTION = "PROMOTION"  # 自动优惠（负数，S10a）
LINE_COUPON = "COUPON"  # 优惠券（负数；换券时追加一行正数冲回，S10a）
LINE_RENTAL = "RENTAL"  # 租借费用（S12b）
LINE_KINDS = (
    LINE_SEAT_TIME,
    LINE_ADJUSTMENT,
    LINE_MEMBERSHIP,
    LINE_TOPUP,
    LINE_REDEMPTION,
    LINE_WALLET_DISCOUNT,
    LINE_PRODUCT,
    LINE_MEMBER_DISCOUNT,
    LINE_DEPOSIT,
    LINE_PROMOTION,
    LINE_COUPON,
    LINE_RENTAL,
)
POSITIVE_LINES = (
    LINE_SEAT_TIME,
    LINE_MEMBERSHIP,
    LINE_TOPUP,
    LINE_PRODUCT,
    LINE_DEPOSIT,
    LINE_RENTAL,
)
NEGATIVE_LINES = (
    LINE_ADJUSTMENT,
    LINE_REDEMPTION,
    LINE_WALLET_DISCOUNT,
    LINE_MEMBER_DISCOUNT,
    LINE_PROMOTION,
)
SIGNED_LINES = (LINE_COUPON,)  # 券行负数，冲回行正数
SEAT_DISCOUNT_LINES = (LINE_REDEMPTION, LINE_PROMOTION, LINE_COUPON)  # 作用于玩家时长费的优惠

# 支付
WECHAT = "WECHAT"
CASH = "CASH"
OTHER_OFFLINE = "OTHER_OFFLINE"
WALLET = "WALLET"  # 储值（S5b），即时确认
VOUCHER = "VOUCHER"  # 团购券（S5c），即时确认
CHANNELS = (WECHAT, CASH, OTHER_OFFLINE, WALLET, VOUCHER)
OFFLINE_CHANNELS = (CASH, OTHER_OFFLINE)

INITIATED = "INITIATED"
CONFIRMED = "CONFIRMED"
FAILED = "FAILED"
CLOSED = "CLOSED"
PAYMENT_STATUSES = (INITIATED, CONFIRMED, FAILED, CLOSED)

# 商品（S5c）
AT_CHECKOUT = "AT_CHECKOUT"
IMMEDIATE = "IMMEDIATE"
ON_SALE = "ON_SALE"
OFF_SALE = "OFF_SALE"
CHARGE_PENDING = "PENDING"
CHARGE_BILLED = "BILLED"
CHARGE_CANCELLED = "CANCELLED"

# 团购券
FIXED_AMOUNT = "FIXED_AMOUNT"
HOURS = "HOURS"
REDEEMED = "REDEEMED"
REVERSED = "REVERSED"

# 优惠券（S10a）
COUPON_AVAILABLE = "AVAILABLE"
COUPON_LOCKED = "LOCKED"
COUPON_USED = "USED"
COUPON_REVOKED = "REVOKED"
COUPON_STATUSES = (COUPON_AVAILABLE, COUPON_LOCKED, COUPON_USED, COUPON_REVOKED)

# 退款
REFUND_PENDING = "PENDING"
REFUND_SUCCEEDED = "SUCCEEDED"
REFUND_FAILED = "FAILED"


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class PricingVersion(Base):
    """价格版本（billing-rules §2.1）。config 的结构见 app/txn/pricing.py PricingConfig。"""

    __tablename__ = "pricing_version"
    __table_args__ = (
        CheckConstraint(_in("status", (DRAFT, PUBLISHED, RETIRED)), name="status"),
        CheckConstraint(
            f"status = '{DRAFT}' OR effective_from IS NOT NULL", name="published_has_from"
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="effective_range"
        ),
        UniqueConstraint("store_id", "version_no", name="uq_pricing_version_no"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    version_no: Mapped[int]
    name: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), server_default=DRAFT)
    effective_from: Mapped[datetime | None]
    effective_to: Mapped[datetime | None]
    published_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    version: Mapped[int] = mapped_column(server_default="1")


class Holiday(Base):
    """节假日日历：覆盖"周六周日为周末节假日"的默认规则（调休上班日设为 WORKDAY）。"""

    __tablename__ = "holiday"
    __table_args__ = (
        CheckConstraint(_in("day_type", (WORKDAY, HOLIDAY)), name="day_type"),
        UniqueConstraint("store_id", "day", name="uq_holiday_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    day: Mapped[date] = mapped_column(Date)
    day_type: Mapped[str] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(String(32))


class SalesOrder(Base):
    """订单。结账：一张结账单一张订单，每个玩家一行（R33）。欠款 = OUTSTANDING 订单。"""

    __tablename__ = "sales_order"
    __table_args__ = (
        CheckConstraint(_in("status", ORDER_STATUSES), name="status"),
        CheckConstraint(_in("source_type", ORDER_SOURCES), name="source_type"),
        CheckConstraint("adjust_fen <= 0", name="adjust_non_positive"),
        CheckConstraint("total_fen = subtotal_fen + adjust_fen AND total_fen >= 0", name="total"),
        CheckConstraint("paid_fen >= 0", name="paid_non_negative"),
        CheckConstraint("refunded_fen >= 0 AND refunded_fen <= paid_fen", name="refunded_range"),
        CheckConstraint(
            "overpaid_refunded_fen >= 0 AND overpaid_refunded_fen <= refunded_fen",
            name="overpaid_refunded_range",
        ),
        UniqueConstraint("store_id", "code", name="uq_sales_order_code"),
        UniqueConstraint("pay_code", name="uq_sales_order_pay_code"),
        Index("ix_sales_order_user_status", "bill_to_user_id", "status"),
        Index("ix_sales_order_source", "source_type", "source_id"),
        Index("ix_sales_order_business_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(24))  # 对人展示：O20261206-0001
    pay_code: Mapped[str] = mapped_column(String(32))  # 订单码链接 /p/<pay_code>
    business_day: Mapped[date] = mapped_column(Date)
    bill_to_user_id: Mapped[uuid.UUID | None]  # 欠款人；结账订单为空（店员结账）
    source_type: Mapped[str] = mapped_column(String(16))
    source_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16))
    subtotal_fen: Mapped[int]
    adjust_fen: Mapped[int] = mapped_column(server_default="0")
    total_fen: Mapped[int]
    paid_fen: Mapped[int] = mapped_column(server_default="0")
    refunded_fen: Mapped[int] = mapped_column(server_default="0")  # 成功退款合计（S5c）
    overpaid_refunded_fen: Mapped[int] = mapped_column(server_default="0")  # 其中退多收的（S51）
    pricing_version_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    quote_expires_at: Mapped[datetime | None]
    overpaid: Mapped[bool] = mapped_column(server_default=text("false"))  # 作废后又收到支付
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]
    voided_at: Mapped[datetime | None]
    paid_at: Mapped[datetime | None]
    forfeited_at: Mapped[datetime | None]  # 押金没收（S7a）：之后"已付 − 已退"计入收入
    version: Mapped[int] = mapped_column(server_default="1")

    @property
    def awaiting_excess_refund(self) -> bool:
        """服务已经提供、因多收停在待付款的订单：退掉多收的部分就按付清关单（S51）。"""
        return self.overpaid and self.source_type in SERVED_SOURCES and self.status in PAYABLE

    @property
    def overcollected_fen(self) -> int:
        """一共多收了多少（含已退的）。唯一口径：待退、退款上限、注销检查都用它（S51）。

        已付清的，和服务已经提供、还没付清的，应收部分要留下；
        没付清的充值、会员卡、商品和押金没有生效，全部算多收；作废的订单应收为 0。
        """
        if not self.overpaid:
            return 0
        keep = self.total_fen if self.status == PAID or self.awaiting_excess_refund else 0
        return max(self.paid_fen - keep, 0)

    @hybrid_property
    def kept_fen(self) -> int:
        """已付清订单的实收：不含多收的部分，减去正常退款（S51）。"""
        return min(self.paid_fen, self.total_fen) - (self.refunded_fen - self.overpaid_refunded_fen)

    @kept_fen.inplace.expression
    @classmethod
    def _kept_fen_sql(cls) -> ColumnElement[int]:
        return func.least(cls.paid_fen, cls.total_fen) - (
            cls.refunded_fen - cls.overpaid_refunded_fen
        )

    @hybrid_property
    def overpayment_pending_fen(self) -> int:
        """多收后还要退的钱；处理中的退款不算已退。"""
        return max(self.overcollected_fen - self.overpaid_refunded_fen, 0)

    @overpayment_pending_fen.inplace.expression
    @classmethod
    def _overpayment_pending_fen_sql(cls) -> ColumnElement[int]:
        """和 overcollected_fen 同一口径（S52）：查询多收待退的订单时用。"""
        served = and_(cls.source_type.in_(SERVED_SOURCES), cls.status.in_(PAYABLE))
        keep = case((or_(cls.status == PAID, served), cls.total_fen), else_=0)
        return case(
            (cls.overpaid, func.greatest(cls.paid_fen - keep - cls.overpaid_refunded_fen, 0)),
            else_=0,
        )

    @property
    def overpay_state(self) -> str | None:
        """没有付清却多收的订单，代替订单状态展示：PENDING 多收待退，REFUNDED 已全部退回。"""
        if not self.overpaid or self.status == PAID:
            return None
        if self.overpayment_pending_fen > 0:
            return "PENDING"
        return "REFUNDED" if self.refunded_fen == self.paid_fen else None


class OrderLine(Base):
    """订单行，只追加。正数行：时长费、会员卡、充值；负数行：改价、会员优惠、储值折扣。"""

    __tablename__ = "order_line"
    __table_args__ = (
        CheckConstraint(_in("kind", LINE_KINDS), name="kind"),
        CheckConstraint(
            f"({_in('kind', POSITIVE_LINES)} AND amount_fen >= 0)"
            f" OR ({_in('kind', NEGATIVE_LINES)} AND amount_fen <= 0)"
            f" OR {_in('kind', SIGNED_LINES)}",
            name="amount_sign",
        ),
        Index("ix_order_line_order", "order_id"),
        Index("ix_order_line_ref", "ref_type", "ref_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_order.id"))
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16))
    ref_type: Mapped[str | None] = mapped_column(String(16))  # SEAT
    ref_id: Mapped[uuid.UUID | None]
    description: Mapped[str] = mapped_column(String(128))
    # 说明的模板码 + 参数（前端按码翻译；旧行为空，回退显示 description 中文原文）
    desc_code: Mapped[str | None] = mapped_column(String(32))
    desc_params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    minutes: Mapped[int | None]
    amount_fen: Mapped[int]
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]


class Payment(Base):
    """一笔支付。金额不可改；线上支付以服务端验签回调为准（AC-07）。"""

    __tablename__ = "payment"
    __table_args__ = (
        CheckConstraint(_in("channel", CHANNELS), name="channel"),
        CheckConstraint(_in("status", PAYMENT_STATUSES), name="status"),
        CheckConstraint("amount_fen > 0", name="amount_positive"),
        Index(
            "uq_payment_provider_txn",
            "channel",
            "provider_txn_id",
            unique=True,
            postgresql_where=text("provider_txn_id IS NOT NULL"),
        ),
        # 同一订单同一时间只有一笔进行中的线上支付
        Index(
            "uq_payment_order_initiated",
            "order_id",
            unique=True,
            postgresql_where=text(f"status = '{INITIATED}'"),
        ),
        Index("ix_payment_order", "order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_order.id"))
    channel: Mapped[str] = mapped_column(String(16))
    amount_fen: Mapped[int]
    status: Mapped[str] = mapped_column(String(16))
    provider_txn_id: Mapped[str | None] = mapped_column(String(64))
    prepay: Mapped[dict[str, Any] | None] = mapped_column(JSONB)  # 给客户端的支付参数，不含密钥
    payer_user_id: Mapped[uuid.UUID | None]
    recorded_by: Mapped[uuid.UUID | None]  # 线下收款登记的店员
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime | None]
    confirmed_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(server_default="1")


class PaymentAllocation(Base):
    """一笔支付分摊到订单（S5a 每笔支付只对应一张订单，结构支持多张）。"""

    __tablename__ = "payment_allocation"
    __table_args__ = (
        CheckConstraint("amount_fen > 0", name="amount_positive"),
        UniqueConstraint("payment_id", "order_id", name="uq_payment_allocation"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.payment.id"))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_order.id"))
    amount_fen: Mapped[int]
    created_at: Mapped[datetime]


# ---------- 商品与点单（S5c） ----------


class ProductCategory(Base):
    """商品分类：支付时机与储值、折扣规则按分类配置（billing-rules §5）。"""

    __tablename__ = "product_category"
    __table_args__ = (
        CheckConstraint(_in("pay_timing", (AT_CHECKOUT, IMMEDIATE)), name="pay_timing"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(32))
    sort: Mapped[int] = mapped_column(server_default="0")
    pay_timing: Mapped[str] = mapped_column(String(16))
    wallet_allowed: Mapped[bool]
    member_discount_allowed: Mapped[bool]
    wallet_discount_allowed: Mapped[bool]
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default="1")


class Product(Base):
    __tablename__ = "product"
    __table_args__ = (
        CheckConstraint(_in("status", (ON_SALE, OFF_SALE)), name="status"),
        CheckConstraint("price_fen > 0", name="price_positive"),
        UniqueConstraint("store_id", "code", name="uq_product_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.product_category.id"))
    code: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    price_fen: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), server_default=ON_SALE)
    sort: Mapped[int] = mapped_column(server_default="0")
    description: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(server_default="1")


class PendingCharge(Base):
    """挂到结账的点单：记在玩家上，结账时并入订单（billing-rules §5）。"""

    __tablename__ = "pending_charge"
    __table_args__ = (
        CheckConstraint(
            _in("status", (CHARGE_PENDING, CHARGE_BILLED, CHARGE_CANCELLED)), name="status"
        ),
        CheckConstraint("qty BETWEEN 1 AND 999", name="qty_range"),
        CheckConstraint("unit_price_fen > 0", name="price_positive"),
        CheckConstraint(
            f"(status = '{CHARGE_BILLED}') = (order_id IS NOT NULL)", name="billed_has_order"
        ),
        Index("ix_pending_charge_seat", "seat_id", "status"),
        Index("ix_pending_charge_order", "order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    seat_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID | None]  # 点单的顾客；店员代点为空
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.product.id"))
    name: Mapped[str] = mapped_column(String(32))
    unit_price_fen: Mapped[int]
    qty: Mapped[int]
    rules: Mapped[dict[str, Any]] = mapped_column(JSONB)  # 点单时的分类规则快照
    status: Mapped[str] = mapped_column(String(16), server_default=CHARGE_PENDING)
    order_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]  # 代点的店员
    cancelled_at: Mapped[datetime | None]
    cancelled_by: Mapped[uuid.UUID | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(server_default="1")


# ---------- 团购券（S5c） ----------


class VoucherType(Base):
    __tablename__ = "voucher_type"
    __table_args__ = (
        CheckConstraint(_in("kind", (FIXED_AMOUNT, HOURS)), name="kind"),
        CheckConstraint(
            f"(kind = '{FIXED_AMOUNT}' AND face_fen > 0 AND hours IS NULL)"
            f" OR (kind = '{HOURS}' AND hours > 0 AND face_fen IS NULL)",
            name="kind_fields",
        ),
        CheckConstraint("settle_price_fen >= 0", name="settle_non_negative"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    platform: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(16))
    face_fen: Mapped[int | None]
    hours: Mapped[int | None]
    settle_price_fen: Mapped[int]
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default="1")


class VoucherRedemption(Base):
    """团购券核销：一笔 VOUCHER 支付对应一条。同一平台同一券码只能有一条有效核销。"""

    __tablename__ = "voucher_redemption"
    __table_args__ = (
        CheckConstraint(_in("status", (REDEEMED, REVERSED)), name="status"),
        CheckConstraint("amount_fen > 0", name="amount_positive"),
        UniqueConstraint("payment_id", name="uq_voucher_redemption_payment"),
        Index(
            "uq_voucher_redemption_code",
            "store_id",
            "platform",
            "code",
            unique=True,
            postgresql_where=text(f"status = '{REDEEMED}'"),
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    voucher_type_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.voucher_type.id"))
    platform: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(40))
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_order.id"))
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.payment.id"))
    seat_id: Mapped[uuid.UUID | None]
    amount_fen: Mapped[int]
    settle_price_fen: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), server_default=REDEEMED)
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]
    reversed_at: Mapped[datetime | None]


# ---------- 退款（S5c） ----------


class Refund(Base):
    """退款：只追加；退回原支付渠道（billing-rules §7）。"""

    __tablename__ = "refund"
    __table_args__ = (
        CheckConstraint(
            _in("status", (REFUND_PENDING, REFUND_SUCCEEDED, REFUND_FAILED)), name="status"
        ),
        CheckConstraint(_in("channel", CHANNELS), name="channel"),
        CheckConstraint("amount_fen > 0", name="amount_positive"),
        CheckConstraint("overpaid_fen >= 0 AND overpaid_fen <= amount_fen", name="overpaid_range"),
        Index("ix_refund_order", "order_id"),
        Index("ix_refund_payment", "payment_id"),
        Index("ix_refund_pending", "checked_at", postgresql_where=text("status = 'PENDING'")),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.sales_order.id"))
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.payment.id"))
    channel: Mapped[str] = mapped_column(String(16))
    amount_fen: Mapped[int]
    overpaid_fen: Mapped[int] = mapped_column(server_default="0")  # 其中退多收的部分（S51）
    status: Mapped[str] = mapped_column(String(16))
    line_ids: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    reason: Mapped[str] = mapped_column(String(200))
    provider_refund_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]
    completed_at: Mapped[datetime | None]
    checked_at: Mapped[datetime | None]  # 处理中：上次向平台查询的时间（S28e）


# 对账（S5d，spec §4.1）
RECON_CHANNELS = (WECHAT, VOUCHER, CASH, OTHER_OFFLINE)
RECON_IMPORT = "IMPORT"  # 导入对方账单
RECON_COUNT = "COUNT"  # 录入清点金额
RECON_BALANCED = "BALANCED"
RECON_HAS_DIFF = "HAS_DIFF"
RECON_RESOLVED = "RESOLVED"
ITEM_PAY = "PAY"
ITEM_REFUND = "REFUND"
ITEM_VOUCHER = "VOUCHER"
ITEM_TOTAL = "TOTAL"
MATCHED = "MATCHED"
AMOUNT_MISMATCH = "AMOUNT_MISMATCH"
ONLY_EXTERNAL = "ONLY_EXTERNAL"
ONLY_INTERNAL = "ONLY_INTERNAL"


class ReconciliationBatch(Base):
    """一次对账：某渠道某营业日。同渠道同日可多次，以最新为准。"""

    __tablename__ = "reconciliation_batch"
    __table_args__ = (
        CheckConstraint(_in("channel", RECON_CHANNELS), name="channel"),
        CheckConstraint(_in("source", (RECON_IMPORT, RECON_COUNT)), name="source"),
        CheckConstraint(
            _in("status", (RECON_BALANCED, RECON_HAS_DIFF, RECON_RESOLVED)), name="status"
        ),
        CheckConstraint(
            "(channel = 'VOUCHER') = (platform IS NOT NULL)", name="platform_for_voucher"
        ),
        Index("ix_reconciliation_batch_day", "store_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    channel: Mapped[str] = mapped_column(String(16))
    platform: Mapped[str | None] = mapped_column(String(16))
    business_day: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16))
    internal_fen: Mapped[int]
    external_fen: Mapped[int]
    matched_count: Mapped[int]
    diff_count: Mapped[int]
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]


class ReconciliationItem(Base):
    """一条比对结果。处理差异只填说明，不改任何订单或资金。"""

    __tablename__ = "reconciliation_item"
    __table_args__ = (
        CheckConstraint(
            _in("kind", (ITEM_PAY, ITEM_REFUND, ITEM_VOUCHER, ITEM_TOTAL)), name="kind"
        ),
        CheckConstraint(
            _in("result", (MATCHED, AMOUNT_MISMATCH, ONLY_EXTERNAL, ONLY_INTERNAL)),
            name="result",
        ),
        Index("ix_reconciliation_item_batch", "batch_id", "seq"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    batch_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.reconciliation_batch.id"))
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(8))
    result: Mapped[str] = mapped_column(String(16))
    ref_id: Mapped[uuid.UUID | None]
    order_id: Mapped[uuid.UUID | None]
    external_ref: Mapped[str | None] = mapped_column(String(64))
    internal_fen: Mapped[int | None]
    external_fen: Mapped[int | None]
    resolved_at: Mapped[datetime | None]
    resolved_by: Mapped[uuid.UUID | None]
    resolution_note: Mapped[str | None] = mapped_column(String(200))


class Promotion(Base):
    """自动优惠（S10a spec §3）：限时折扣、时长套餐、新客首单。只能停用不能删；修改时版本 +1。"""

    __tablename__ = "promotion"
    __table_args__ = (
        CheckConstraint(_in("kind", ("TIME_DISCOUNT", "PACKAGE", "NEW_CUSTOMER")), name="kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    stackable: Mapped[bool] = mapped_column(server_default=text("false"))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    valid_from: Mapped[date | None] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime]
    created_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None]


class CouponTemplate(Base):
    """优惠券模板（S10a spec §4.1）。发出的券存模板快照，修改模板不影响已发的券。"""

    __tablename__ = "coupon_template"
    __table_args__ = (
        CheckConstraint(_in("kind", ("AMOUNT_OFF", "PERCENT_OFF", "HOURS")), name="kind"),
        CheckConstraint("valid_days BETWEEN 1 AND 365", name="valid_days"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    valid_days: Mapped[int]
    stackable: Mapped[bool] = mapped_column(server_default=text("false"))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class Coupon(Base):
    """发给用户的优惠券（S10a spec §4）。AVAILABLE → LOCKED（被报价占用）→ USED；可作废。"""

    __tablename__ = "coupon"
    __table_args__ = (
        CheckConstraint(_in("status", COUPON_STATUSES), name="status"),
        CheckConstraint(
            f"(status = '{COUPON_LOCKED}') = (order_id IS NOT NULL AND used_at IS NULL)"
            f" OR status = '{COUPON_USED}'",
            name="locked_order",
        ),
        Index("ix_coupon_user", "user_id", "status"),
        Index("ix_coupon_order", "order_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    template_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.coupon_template.id"))
    template_version: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    stackable: Mapped[bool]
    user_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16))
    issued_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    order_id: Mapped[uuid.UUID | None]
    used_at: Mapped[datetime | None]
    issued_by: Mapped[uuid.UUID | None]
    reason: Mapped[str | None] = mapped_column(String(200))
    # 系统发券的来源说明码 + 参数（积分兑换、自动化），前端按码翻译；手工发券和旧券没有码（S22）
    source_code: Mapped[str | None] = mapped_column(String(32))
    source_params: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    version: Mapped[int] = mapped_column(server_default="1")


class FirstTimeOrder(Base):
    """用户第一张付清的时长费订单（新客首单判断，S10a spec §3.1）。"""

    __tablename__ = "first_time_order"
    __table_args__ = (
        UniqueConstraint("store_id", "user_id", name="uq_first_time_order_user"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    order_id: Mapped[uuid.UUID]
    paid_at: Mapped[datetime]
