"""MBR 的请求 / 响应模型。金额一律整数分（Fen，严格整数）。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from app.core.auth import Reason
from app.core.money import Fen
from app.mbr.benefits import BenefitConfig, WalletSettings

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_-]{1,32}$")]
Desc = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 产品与权益版本 ----------


class ProductIn(BaseModel):
    code: Code
    name: Name
    price_fen: Fen
    sort: int = 0
    description: Desc | None = None
    benefit: BenefitConfig


class ProductUpdate(BaseModel):
    name: Name
    price_fen: Fen
    status: Literal["ON_SALE", "OFF_SALE"]
    sort: int = 0
    description: Desc | None = None
    version: int


class BenefitVersionOut(_Out):
    id: uuid.UUID
    version_no: int
    config: BenefitConfig
    created_at: datetime


class ProductOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    price_fen: int
    status: str
    sort: int
    description: str | None
    current_version_no: int
    benefit: BenefitConfig  # 当前（最新）权益版本
    benefit_version_id: uuid.UUID
    version: int


# ---------- 会员卡、学生资格、储值 ----------


class MembershipOut(BaseModel):
    id: uuid.UUID
    product_id: uuid.UUID
    product_name: str
    benefit_version_id: uuid.UUID
    benefit: BenefitConfig
    valid_from_day: date
    valid_to_day: date
    status: str  # ACTIVE / SUSPENDED / REFUNDED
    state: str  # 推导：VALID 有效 / NOT_STARTED 未开始 / EXPIRED 已到期 / SUSPENDED / REFUNDED
    used_today: int
    suspended_reason: str | None


class StudentStatus(BaseModel):
    id: uuid.UUID | None
    valid: bool
    valid_to: date | None
    verified_at: datetime | None


class WalletOut(BaseModel):
    principal_fen: int
    bonus_fen: int
    total_fen: int


class LedgerOut(_Out):
    id: uuid.UUID
    type: str
    bucket: str
    amount_fen: int
    balance_after_fen: int
    ref_type: str | None
    ref_id: uuid.UUID | None
    reason: str | None
    created_at: datetime


class MemberPanel(BaseModel):
    """顾客自己（C-11）或店员扫码看到的会员面板。"""

    user_id: uuid.UUID
    user_code: str
    nickname: str | None
    business_day: date
    memberships: list[MembershipOut]
    wallet: WalletOut
    student: StudentStatus


class LookupIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class StudentVerifyIn(BaseModel):
    user_id: uuid.UUID
    valid_to: date


class ReasonIn(BaseModel):
    reason: Reason


class WalletAdjustIn(BaseModel):
    bucket: Literal["PRINCIPAL", "BONUS"]
    amount_fen: Fen
    reason: Reason


class WalletSettingsOut(WalletSettings):
    pass


# ---------- 给 TXN 的下单计划 ----------


class PurchasePlan(BaseModel):
    product_id: uuid.UUID
    benefit_version_id: uuid.UUID
    name: str
    price_fen: int


class TopupPlan(BaseModel):
    principal_fen: int
    bonus_fen: int
