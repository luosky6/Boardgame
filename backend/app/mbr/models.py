"""MBR 会员模块的表（schema: mbr）。字段说明见 docs/architecture/erd.md §6。

金额一律整数分（硬性规则 3）；储值账本、核销、权益版本只追加（硬性规则 4）。
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "mbr"

# 会员产品
ON_SALE = "ON_SALE"
OFF_SALE = "OFF_SALE"

# 会员卡（"已到期""未开始"由日期推导，不落库）
ACTIVE = "ACTIVE"
SUSPENDED = "SUSPENDED"
REFUNDED = "REFUNDED"
MEMBERSHIP_STATUSES = (ACTIVE, SUSPENDED, REFUNDED)

# 储值账本
TOPUP = "TOPUP"
BONUS = "BONUS"
SPEND = "SPEND"
REFUND = "REFUND"
REVERSAL = "REVERSAL"
LEDGER_TYPES = (TOPUP, BONUS, SPEND, REFUND, REVERSAL)
PRINCIPAL = "PRINCIPAL"
BONUS_BUCKET = "BONUS"
BUCKETS = (PRINCIPAL, BONUS_BUCKET)


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class MembershipProduct(Base):
    """会员产品（学生卡、月卡、季卡、年卡……）。只能停售，不能删除。"""

    __tablename__ = "membership_product"
    __table_args__ = (
        CheckConstraint(_in("status", (ON_SALE, OFF_SALE)), name="status"),
        CheckConstraint("price_fen >= 0", name="price_non_negative"),
        UniqueConstraint("store_id", "code", name="uq_membership_product_code"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(64))
    price_fen: Mapped[int]
    status: Mapped[str] = mapped_column(String(16), server_default=ON_SALE)
    sort: Mapped[int] = mapped_column(server_default="0")
    description: Mapped[str | None] = mapped_column(String(500))
    current_version_no: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    version: Mapped[int] = mapped_column(server_default="1")


class BenefitVersion(Base):
    """权益版本，只追加。config 的结构见 app/mbr/benefits.py BenefitConfig。"""

    __tablename__ = "benefit_version"
    __table_args__ = (
        UniqueConstraint("product_id", "version_no", name="uq_benefit_version_no"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.membership_product.id"))
    version_no: Mapped[int]
    config: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class Membership(Base):
    """会员卡：在营业日 d 有效 ⇔ ACTIVE 且 valid_from_day ≤ d ≤ valid_to_day。"""

    __tablename__ = "membership"
    __table_args__ = (
        CheckConstraint(_in("status", MEMBERSHIP_STATUSES), name="status"),
        CheckConstraint("valid_from_day <= valid_to_day", name="valid_range"),
        UniqueConstraint("source_order_id", name="uq_membership_source_order"),
        Index("ix_membership_user", "user_id", "valid_to_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    product_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.membership_product.id"))
    benefit_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.benefit_version.id")
    )
    valid_from_day: Mapped[date] = mapped_column(Date)
    valid_to_day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), server_default=ACTIVE)
    source_order_id: Mapped[uuid.UUID | None]
    suspended_reason: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    version: Mapped[int] = mapped_column(server_default="1")


class EntitlementRedemption(Base):
    """权益核销（MBR-04），订单付清时写入，只追加。"""

    __tablename__ = "entitlement_redemption"
    __table_args__ = (
        CheckConstraint("amount_fen >= 0", name="amount_non_negative"),
        UniqueConstraint("membership_id", "order_id", "seat_id", name="uq_redemption"),
        Index("ix_redemption_day", "membership_id", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    membership_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.membership.id"))
    order_id: Mapped[uuid.UUID]
    seat_id: Mapped[uuid.UUID]
    business_day: Mapped[date] = mapped_column(Date)
    amount_fen: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class WalletAccount(Base):
    """储值账户：余额是账本的缓存，只在账户行锁内修改。"""

    __tablename__ = "wallet_account"
    __table_args__ = (
        CheckConstraint("principal_fen >= 0", name="principal_non_negative"),
        CheckConstraint("bonus_fen >= 0", name="bonus_non_negative"),
        UniqueConstraint("store_id", "user_id", name="uq_wallet_account_user"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    principal_fen: Mapped[int] = mapped_column(server_default="0")
    bonus_fen: Mapped[int] = mapped_column(server_default="0")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    version: Mapped[int] = mapped_column(server_default="1")


class WalletLedger(Base):
    """储值账本，只追加。一次操作按本金 / 赠送拆成最多两条，共用一个幂等键。"""

    __tablename__ = "wallet_ledger"
    __table_args__ = (
        CheckConstraint(_in("type", LEDGER_TYPES), name="type"),
        CheckConstraint(_in("bucket", BUCKETS), name="bucket"),
        CheckConstraint("amount_fen <> 0", name="amount_non_zero"),
        CheckConstraint("balance_after_fen >= 0", name="balance_non_negative"),
        UniqueConstraint("idempotency_key", "bucket", name="uq_wallet_ledger_key"),
        Index("ix_wallet_ledger_account", "account_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.wallet_account.id"))
    type: Mapped[str] = mapped_column(String(16))
    bucket: Mapped[str] = mapped_column(String(16))
    amount_fen: Mapped[int]
    balance_after_fen: Mapped[int]  # 该 bucket 操作后的余额
    ref_type: Mapped[str | None] = mapped_column(String(16))
    ref_id: Mapped[uuid.UUID | None]
    idempotency_key: Mapped[str] = mapped_column(String(80))
    reason: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]


class StudentVerification(Base):
    """学生资格：店员当面核验后登记（不保存学生证照片或号码）。最新一条未撤销的生效。"""

    __tablename__ = "student_verification"
    __table_args__ = (Index("ix_student_user", "user_id", "created_at"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    valid_to: Mapped[date] = mapped_column(Date)
    verified_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoked_by: Mapped[uuid.UUID | None]
    revoke_reason: Mapped[str | None] = mapped_column(String(200))


# ---------- 顾客分群与自动化运营（S13b，MBR-09/10） ----------

STAGES = ("NEVER", "NEW", "ACTIVE", "DORMANT", "LOST")
SEGMENTS = ("VALUE", "RETAIN", "POTENTIAL", "GENERAL", "NONE")
MEMBER_FILTERS = ("ALL", "MEMBER", "NON_MEMBER")
RUN_DONE = "DONE"
RUN_SKIPPED = "SKIPPED"
RUN_STATUSES = (RUN_DONE, RUN_SKIPPED)


class CustomerProfile(Base):
    """顾客画像快照：每个营业日整店刷新一次；只放统计数字，不复制个人资料。"""

    __tablename__ = "customer_profile"
    __table_args__ = (
        CheckConstraint(_in("stage", STAGES), name="stage"),
        CheckConstraint(_in("segment", SEGMENTS), name="segment"),
        Index("ix_customer_profile_stage", "store_id", "stage"),
        {"schema": SCHEMA},
    )

    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    stage: Mapped[str] = mapped_column(String(16))
    stage_since: Mapped[date] = mapped_column(Date)
    first_visit_day: Mapped[date | None] = mapped_column(Date)
    last_visit_day: Mapped[date | None] = mapped_column(Date)
    visit_days: Mapped[int]
    spend_fen: Mapped[int]
    r: Mapped[int]
    f: Mapped[int]
    m: Mapped[int]
    segment: Mapped[str] = mapped_column(String(16))
    is_member: Mapped[bool]
    refreshed_at: Mapped[datetime]


class SegmentRefresh(Base):
    """每店最近一次刷新；没有记录 = 还没建基线。"""

    __tablename__ = "segment_refresh"
    __table_args__ = ({"schema": SCHEMA},)

    store_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    business_day: Mapped[date] = mapped_column(Date)
    refreshed_at: Mapped[datetime]
    users: Mapped[int]
    triggered: Mapped[int]


class AutomationRule(Base):
    """自动化规则：顾客进入某阶段时发券、发消息。只停用不删除。"""

    __tablename__ = "automation_rule"
    __table_args__ = (
        CheckConstraint(_in("stage", STAGES), name="stage"),
        CheckConstraint(_in("member_filter", MEMBER_FILTERS), name="member_filter"),
        CheckConstraint("min_m BETWEEN 0 AND 3", name="min_m"),
        CheckConstraint("cooldown_days BETWEEN 1 AND 365", name="cooldown"),
        CheckConstraint("coupon_template_id IS NOT NULL OR message IS NOT NULL", name="has_action"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(32))
    stage: Mapped[str] = mapped_column(String(16))
    member_filter: Mapped[str] = mapped_column(String(16))
    min_m: Mapped[int]
    coupon_template_id: Mapped[uuid.UUID | None]  # TXN 券模板（跨模块，不建外键）
    message: Mapped[str | None] = mapped_column(String(60))
    cooldown_days: Mapped[int]
    active: Mapped[bool]
    created_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


class AutomationRun(Base):
    """规则执行记录；唯一 (rule_id, user_id, run_day) 保证同一天不重复执行。"""

    __tablename__ = "automation_run"
    __table_args__ = (
        CheckConstraint(_in("status", RUN_STATUSES), name="status"),
        UniqueConstraint("rule_id", "user_id", "run_day", name="uq_automation_run"),
        Index("ix_automation_run_store_at", "store_id", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    rule_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.automation_rule.id"))
    user_id: Mapped[uuid.UUID]
    stage: Mapped[str] = mapped_column(String(16))
    run_day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16))
    coupon_id: Mapped[uuid.UUID | None]
    notified: Mapped[bool]
    reason: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime]
