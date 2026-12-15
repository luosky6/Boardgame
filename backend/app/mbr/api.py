"""MBR 的路由（/api/v1/mbr）。写接口都要幂等键（api-conventions §4）。"""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission
from app.core.auth import require_staff as staff_dep
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.iam import service as iam_service
from app.mbr.benefits import BenefitConfig, WalletSettings
from app.mbr.schemas import (
    AutomationRuleIn,
    AutomationRuleOut,
    AutomationRuleUpdate,
    AutomationRunOut,
    BadgeOut,
    BadgeSettings,
    BenefitVersionOut,
    LedgerOut,
    LookupIn,
    MemberFilter,
    MemberPanel,
    PointsAdjustIn,
    PointsLedgerOut,
    PointsSettings,
    PointsSummary,
    ProductIn,
    ProductOut,
    ProductUpdate,
    ProfileRow,
    ReasonIn,
    RedeemIn,
    RedemptionOut,
    RefreshOut,
    RewardIn,
    RewardOut,
    Segment,
    SegmentSettings,
    SegmentSummary,
    StaffRedemptionOut,
    Stage,
    StudentStatus,
    StudentVerifyIn,
    UserPointsOut,
    WalletAdjustIn,
    WalletOut,
)
from app.mbr.service import (
    automation,
    badges,
    memberships,
    panel,
    points,
    products,
    segments,
    students,
    wallet,
)
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/mbr", tags=["mbr"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Staff = Annotated[Principal, staff_dep()]
StudentVerifier = Annotated[Principal, require_permission("mbr.student.verify")]
ProductAdmin = Annotated[Principal, require_permission("mbr.product.manage")]
WalletAdmin = Annotated[Principal, require_permission("mbr.wallet.adjust")]
SegmentViewer = Annotated[Principal, require_permission("mbr.segment.view")]
SegmentAdmin = Annotated[Principal, require_permission("mbr.segment.manage")]
PointsAdmin = Annotated[Principal, require_permission("mbr.points.manage")]
PointsAdjuster = Annotated[Principal, require_permission("mbr.points.adjust")]
PointsRedeemer = Annotated[Principal, require_permission("mbr.points.redeem")]
Limit = Annotated[int, Query(ge=1, le=100)]


async def _idem(
    session: DbSession,
    name: str,
    principal: Principal,
    key: str,
    body: dict[str, Any],
    fn: Any,
    status: int = 200,
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        if isinstance(out, list):
            return status, [o.model_dump(mode="json") for o in out]
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=f"mbr.{name}:{principal.actor_id}", key=key, body=body, fn=do
    )


def _member_admin(principal: Principal) -> None:
    """M-07 只读：查看用户、会员产品管理、储值调整任一权限即可。"""
    if not any(
        principal.has(p) for p in ("iam.user.view", "mbr.product.manage", "mbr.wallet.adjust")
    ):
        raise Forbidden("CORE_PERMISSION_DENIED", "缺少权限：查看用户")


# ---------- 顾客 ----------


@router.get("/products")
async def list_products(session: DbSession, _: CurrentPrincipal) -> list[ProductOut]:
    """C-12：在售的会员产品与当前权益。"""
    return await products.list_products(session, on_sale_only=True)


@router.get("/wallet-settings")
async def wallet_settings(session: DbSession, _: CurrentPrincipal) -> WalletSettings:
    return await wallet.get_settings(session)


@router.get("/me")
async def my_panel(session: DbSession, principal: CurrentPrincipal) -> MemberPanel:
    assert principal.user_id is not None
    return await panel.member_panel(session, principal.user_id)


@router.get("/me/ledger")
async def my_ledger(
    session: DbSession,
    principal: CurrentPrincipal,
    before: datetime | None = None,
    limit: Limit = 30,
) -> list[LedgerOut]:
    assert principal.user_id is not None
    return await wallet.ledger(session, principal.user_id, before=before, limit=limit)


# ---------- 店员 ----------


@router.post("/customers/lookup")
async def lookup(body: LookupIn, session: DbSession, _: Staff) -> MemberPanel:
    """店员扫顾客会员码 → 会员面板（只识别身份，不触发任何操作，硬性规则 7）。"""
    user = await iam_service.identify_by_code(session, body.text)
    return await panel.member_panel(session, user.id)


@router.post("/students/verify", response_model=StudentStatus)
async def verify_student(
    body: StudentVerifyIn, session: DbSession, principal: StudentVerifier, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "student.verify",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: students.verify(session, body.user_id, body.valid_to, actor=principal),
    )


@router.post("/students/{verification_id}/revoke", response_model=StudentStatus)
async def revoke_student(
    verification_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    principal: StudentVerifier,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "student.revoke",
        principal,
        key,
        {"id": str(verification_id), **body.model_dump()},
        lambda: students.revoke(session, verification_id, body.reason, actor=principal),
    )


# ---------- 后台：会员产品与储值规则 ----------


@router.get("/admin/products")
async def admin_products(session: DbSession, _: ProductAdmin) -> list[ProductOut]:
    return await products.list_products(session, on_sale_only=False)


@router.post("/admin/products", status_code=201, response_model=ProductOut)
async def create_product(
    body: ProductIn, session: DbSession, principal: ProductAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "product.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: products.create_product(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/products/{product_id}", response_model=ProductOut)
async def update_product(
    product_id: uuid.UUID,
    body: ProductUpdate,
    session: DbSession,
    principal: ProductAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "product.update",
        principal,
        key,
        {"id": str(product_id), **body.model_dump(mode="json")},
        lambda: products.update_product(session, product_id, body, actor=principal),
    )


@router.get("/admin/products/{product_id}/benefits")
async def list_benefits(
    product_id: uuid.UUID, session: DbSession, _: ProductAdmin
) -> list[BenefitVersionOut]:
    return await products.list_benefit_versions(session, product_id)


@router.post("/admin/products/{product_id}/benefits", response_model=ProductOut)
async def add_benefit(
    product_id: uuid.UUID,
    body: BenefitConfig,
    session: DbSession,
    principal: ProductAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "benefit.create",
        principal,
        key,
        {"id": str(product_id), **body.model_dump(mode="json")},
        lambda: products.add_benefit_version(session, product_id, body, actor=principal),
    )


@router.get("/admin/wallet-settings")
async def admin_wallet_settings(session: DbSession, _: ProductAdmin) -> WalletSettings:
    return await wallet.get_settings(session)


@router.put("/admin/wallet-settings", response_model=WalletSettings)
async def put_wallet_settings(
    body: WalletSettings, session: DbSession, principal: ProductAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "wallet.settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: wallet.put_settings(session, body, actor=principal),
    )


# ---------- 后台：用户与会员（M-07） ----------


@router.get("/admin/users/{user_code}")
async def admin_user(user_code: str, session: DbSession, principal: Staff) -> MemberPanel:
    _member_admin(principal)
    user = await iam_service.find_user_by_code(session, user_code)
    return await panel.member_panel(session, user.id, include_expired=True)


@router.get("/admin/users/{user_id}/ledger")
async def admin_ledger(
    user_id: uuid.UUID,
    session: DbSession,
    principal: Staff,
    before: datetime | None = None,
    limit: Limit = 50,
) -> list[LedgerOut]:
    _member_admin(principal)
    return await wallet.ledger(session, user_id, before=before, limit=limit)


@router.post("/admin/memberships/{membership_id}/suspend", response_model=MemberPanel)
async def suspend_membership(
    membership_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    principal: ProductAdmin,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> MemberPanel:
        await memberships.suspend(session, membership_id, body.reason, actor=principal)
        uid = await memberships.user_of(session, membership_id)
        return await panel.member_panel(session, uid, include_expired=True)

    return await _idem(
        session, "membership.suspend", principal, key, {"id": str(membership_id)}, do
    )


@router.post("/admin/memberships/{membership_id}/resume", response_model=MemberPanel)
async def resume_membership(
    membership_id: uuid.UUID,
    body: ReasonIn,
    session: DbSession,
    principal: ProductAdmin,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> MemberPanel:
        await memberships.resume(session, membership_id, body.reason, actor=principal)
        uid = await memberships.user_of(session, membership_id)
        return await panel.member_panel(session, uid, include_expired=True)

    return await _idem(session, "membership.resume", principal, key, {"id": str(membership_id)}, do)


@router.post("/admin/users/{user_id}/wallet-adjust", response_model=WalletOut)
async def wallet_adjust(
    user_id: uuid.UUID,
    body: WalletAdjustIn,
    session: DbSession,
    principal: WalletAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "wallet.adjust",
        principal,
        key,
        {"user_id": str(user_id), **body.model_dump()},
        lambda: wallet.adjust(
            session,
            user_id,
            bucket=body.bucket,
            amount_fen=body.amount_fen,
            reason=body.reason,
            actor=principal,
        ),
    )


# ---------- 顾客分群与自动化运营（S13b，MBR-09/10） ----------


@router.get("/segments/summary")
async def segment_summary(session: DbSession, _: SegmentViewer) -> SegmentSummary:
    return await segments.summary(session)


@router.get("/segments/users")
async def segment_users(
    session: DbSession,
    _: SegmentViewer,
    stage: Stage | None = None,
    segment: Segment | None = None,
    member: MemberFilter = "ALL",
    limit: Annotated[int, Query(ge=1, le=segments.LIST_MAX)] = 200,
) -> list[ProfileRow]:
    """名单：编号、昵称（实时从 IAM 取）和统计数字；不含手机号。"""
    return await segments.list_profiles(
        session,
        stage=stage,
        segment=segment,
        member=None if member == "ALL" else member == "MEMBER",
        limit=limit,
    )


@router.post("/segments/refresh", response_model=RefreshOut)
async def segment_refresh(
    session: DbSession, principal: SegmentAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "segment.refresh",
        principal,
        key,
        {},
        lambda: segments.refresh(session, actor=principal),
    )


@router.get("/segment-settings")
async def get_segment_settings(session: DbSession, _: SegmentViewer) -> SegmentSettings:
    return await segments.get_settings(session)


@router.put("/segment-settings", response_model=SegmentSettings)
async def put_segment_settings(
    body: SegmentSettings, session: DbSession, principal: SegmentAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "segment.settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: segments.put_settings(session, body, actor=principal),
    )


@router.get("/automation-rules")
async def list_automation_rules(session: DbSession, _: SegmentViewer) -> list[AutomationRuleOut]:
    return await automation.list_rules(session)


@router.post("/automation-rules", response_model=AutomationRuleOut, status_code=201)
async def create_automation_rule(
    body: AutomationRuleIn, session: DbSession, principal: SegmentAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "automation.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: automation.create_rule(session, body, actor=principal),
        201,
    )


@router.put("/automation-rules/{rule_id}", response_model=AutomationRuleOut)
async def update_automation_rule(
    rule_id: uuid.UUID,
    body: AutomationRuleUpdate,
    session: DbSession,
    principal: SegmentAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "automation.update",
        principal,
        key,
        {"id": str(rule_id), **body.model_dump(mode="json")},
        lambda: automation.update_rule(session, rule_id, body, actor=principal),
    )


@router.get("/automation-runs")
async def list_automation_runs(
    session: DbSession,
    _: SegmentViewer,
    rule_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=automation.RUNS_MAX)] = 100,
) -> list[AutomationRunOut]:
    return await automation.list_runs(session, rule_id, limit)


# ---------- 积分与徽章（S18，MBR-11 / MBR-12） ----------


def _uid(principal: Principal) -> uuid.UUID:
    if principal.user_id is None:
        raise Forbidden("CORE_PERMISSION_DENIED", "需要顾客登录")
    return principal.user_id


@router.get("/me/points")
async def my_points(session: DbSession, principal: CurrentPrincipal) -> PointsSummary:
    """C-21：余额、30 天内将过期、规则、邀请码。"""
    return await points.summary(session, _uid(principal))


@router.get("/me/points/ledger")
async def my_points_ledger(
    session: DbSession, principal: CurrentPrincipal
) -> list[PointsLedgerOut]:
    return await points.ledger(session, _uid(principal))


@router.get("/points/rewards")
async def rewards(session: DbSession, _: CurrentPrincipal) -> list[RewardOut]:
    """上架的兑换项。"""
    return await points.list_rewards(session, active_only=True)


@router.post("/me/points/redeem", response_model=RedemptionOut)
async def redeem(
    body: RedeemIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    uid = _uid(principal)
    return await _idem(
        session,
        "points.redeem",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: points.redeem(session, uid, body.reward_id, actor=principal),
    )


@router.get("/me/points/redemptions")
async def my_redemptions(session: DbSession, principal: CurrentPrincipal) -> list[RedemptionOut]:
    return await points.my_redemptions(session, _uid(principal))


@router.post("/me/points/redemptions/{redemption_id}/cancel", response_model=RedemptionOut)
async def cancel_redemption(
    redemption_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    uid = _uid(principal)
    return await _idem(
        session,
        "points.cancel",
        principal,
        key,
        {"id": str(redemption_id)},
        lambda: points.cancel(session, uid, redemption_id, actor=principal),
    )


@router.get("/me/badges")
async def my_badges(session: DbSession, principal: CurrentPrincipal) -> list[BadgeOut]:
    """C-22：上架徽章与进度（顺带检查发放）。"""
    return await badges.check(session, _uid(principal))


@router.get("/points/settings")
async def get_points_settings(session: DbSession, _: PointsAdmin) -> PointsSettings:
    return await points.get_settings(session)


@router.put("/points/settings", response_model=PointsSettings)
async def put_points_settings(
    body: PointsSettings, session: DbSession, principal: PointsAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "points.settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: points.put_settings(session, body, actor=principal),
    )


@router.get("/badges/settings")
async def get_badge_settings(session: DbSession, _: PointsAdmin) -> BadgeSettings:
    return await badges.get_settings(session)


@router.put("/badges/settings", response_model=BadgeSettings)
async def put_badge_settings(
    body: BadgeSettings, session: DbSession, principal: PointsAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "badges.settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: badges.put_settings(session, body, actor=principal),
    )


@router.get("/points/rewards/admin")
async def rewards_admin(session: DbSession, _: PointsAdmin) -> list[RewardOut]:
    return await points.list_rewards(session, active_only=False)


@router.post("/points/rewards", response_model=RewardOut, status_code=201)
async def create_reward(
    body: RewardIn, session: DbSession, principal: PointsAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "points.reward.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: points.save_reward(session, body, actor=principal),
        201,
    )


@router.put("/points/rewards/{reward_id}", response_model=RewardOut)
async def update_reward(
    reward_id: uuid.UUID, body: RewardIn, session: DbSession, principal: PointsAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "points.reward.update",
        principal,
        key,
        {"id": str(reward_id), **body.model_dump(mode="json")},
        lambda: points.save_reward(session, body, actor=principal, reward_id=reward_id),
    )


@router.get("/points/redemptions/by-code/{code}")
async def redemption_by_code(
    code: str, session: DbSession, _: PointsRedeemer
) -> StaffRedemptionOut:
    return await points.find_by_code(session, code)


@router.post("/points/redemptions/{redemption_id}/use", response_model=StaffRedemptionOut)
async def use_redemption(
    redemption_id: uuid.UUID, session: DbSession, principal: PointsRedeemer, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "points.use",
        principal,
        key,
        {"id": str(redemption_id)},
        lambda: points.use(session, redemption_id, actor=principal),
    )


@router.get("/users/{user_id}/points")
async def user_points(user_id: uuid.UUID, session: DbSession, _: PointsAdjuster) -> UserPointsOut:
    """后台用户详情：积分余额、明细、徽章。"""
    s = await points.summary(session, user_id)
    return UserPointsOut(
        balance=s.balance,
        expiring_soon=s.expiring_soon,
        expiring_days=s.expiring_days,
        items=await points.ledger(session, user_id),
        badges=[b for b in await badges.check(session, user_id) if b.awarded_at],
    )


@router.post("/users/{user_id}/points/adjust", response_model=UserPointsOut)
async def adjust_points(
    user_id: uuid.UUID,
    body: PointsAdjustIn,
    session: DbSession,
    principal: PointsAdjuster,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> UserPointsOut:
        await points.adjust(session, user_id, body.delta, body.reason, actor=principal)
        return await user_points(user_id, session, principal)

    return await _idem(
        session,
        "points.adjust",
        principal,
        key,
        {"user_id": str(user_id), **body.model_dump(mode="json")},
        do,
    )
