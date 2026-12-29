"""会员卡：开通、续费、停用 / 恢复、计费用的有效权益、核销（MBR-03、MBR-04，S5b spec §4.3~§4.5）。

开通和核销由 TXN 在订单付清的同一事务里同步调用（MBR 不 import TXN）。
"""

import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr.benefits import BenefitConfig
from app.mbr.models import (
    ACTIVE,
    ON_SALE,
    REFUNDED,
    SUSPENDED,
    BenefitVersion,
    EntitlementRedemption,
    Membership,
    MembershipProduct,
)
from app.mbr.schemas import MembershipOut, PurchasePlan
from app.mbr.service import products, students
from app.plt.service import audit, events
from app.str import service as str_service


@dataclass(frozen=True)
class MemberBenefit:
    """一张在某营业日有效的会员卡（TXN 报价用）。"""

    membership_id: uuid.UUID
    user_id: uuid.UUID
    product_name: str
    benefit_version_id: uuid.UUID
    valid_to_day: date
    config: BenefitConfig


@dataclass(frozen=True)
class RedemptionIn:
    membership_id: uuid.UUID
    seat_id: uuid.UUID
    business_day: date
    amount_fen: int


async def prepare_purchase(
    session: AsyncSession, user_id: uuid.UUID, product_id: uuid.UUID
) -> PurchasePlan:
    """下会员卡订单前的校验：在售、学生资格（S5b-AC-01）。"""
    p = await products._load(session, product_id)
    if p.status != ON_SALE:
        raise Conflict("MBR_PRODUCT_OFF_SALE", "这个会员产品已停售")
    v = await products.current_version(session, p)
    config = BenefitConfig.model_validate(v.config)
    if config.requires_student and not await students.is_student(session, user_id):
        raise Conflict("MBR_STUDENT_REQUIRED", "购买学生卡需要先由店员核验学生资格")
    return PurchasePlan(
        product_id=p.id, benefit_version_id=v.id, name=p.name, price_fen=p.price_fen
    )


async def activate_from_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    benefit_version_id: uuid.UUID,
    order_id: uuid.UUID,
    actor: Principal,
) -> uuid.UUID:
    """订单付清：开通会员卡。同一订单只开通一次；同产品已有有效卡时从旧卡到期次日开始（续费）。"""
    existing = (
        await session.execute(select(Membership.id).where(Membership.source_order_id == order_id))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    await iam.hold_user(session, user_id)  # 钱已收到，只拦住同时进行的注销（S39）
    v = (
        await session.execute(select(BenefitVersion).where(BenefitVersion.id == benefit_version_id))
    ).scalar_one()
    config = BenefitConfig.model_validate(v.config)
    today = await str_service.business_day(session)
    last_end = (
        await session.execute(
            select(func.max(Membership.valid_to_day)).where(
                Membership.user_id == user_id,
                Membership.product_id == product_id,
                Membership.store_id == current_store_id(),
                Membership.status.in_((ACTIVE, SUSPENDED)),
                Membership.valid_to_day >= today,
            )
        )
    ).scalar_one_or_none()
    start = last_end + timedelta(days=1) if last_end else today
    m = Membership(
        id=new_id(),
        store_id=current_store_id(),
        user_id=user_id,
        product_id=product_id,
        benefit_version_id=benefit_version_id,
        valid_from_day=start,
        valid_to_day=start + timedelta(days=config.valid_days - 1),
        status=ACTIVE,
        source_order_id=order_id,
    )
    session.add(m)
    await session.flush()
    await events.publish(
        session,
        "MEMBERSHIP_ACTIVATED",
        {
            "membership_id": str(m.id),
            "product_id": str(product_id),
            "benefit_version_id": str(benefit_version_id),
            "valid_from_day": m.valid_from_day.isoformat(),
            "valid_to_day": m.valid_to_day.isoformat(),
            "order_id": str(order_id),
            "renewal": last_end is not None,
        },
        entity_refs={"user_id": str(user_id), "membership_id": str(m.id)},
        actor=actor,
    )
    return m.id


async def benefits_for(session: AsyncSession, user_id: uuid.UUID, day: date) -> list[MemberBenefit]:
    """用户在营业日 day 有效的会员卡（按到期日从早到晚）。"""
    rows = await session.execute(
        select(Membership, MembershipProduct.name, BenefitVersion.config)
        .join(MembershipProduct, MembershipProduct.id == Membership.product_id)
        .join(BenefitVersion, BenefitVersion.id == Membership.benefit_version_id)
        .where(
            Membership.user_id == user_id,
            Membership.store_id == current_store_id(),
            Membership.status == ACTIVE,
            Membership.valid_from_day <= day,
            Membership.valid_to_day >= day,
        )
        .order_by(Membership.valid_to_day, Membership.id)
    )
    return [
        MemberBenefit(
            membership_id=m.id,
            user_id=m.user_id,
            product_name=name,
            benefit_version_id=m.benefit_version_id,
            valid_to_day=m.valid_to_day,
            config=BenefitConfig.model_validate(cfg),
        )
        for m, name, cfg in rows.all()
    ]


async def redemption_counts(
    session: AsyncSession, membership_ids: list[uuid.UUID], day: date
) -> dict[uuid.UUID, int]:
    """每张会员卡在营业日 day 已核销的玩家数（每日次数限制用）。"""
    if not membership_ids:
        return {}
    rows = await session.execute(
        select(EntitlementRedemption.membership_id, func.count())
        .where(
            EntitlementRedemption.membership_id.in_(membership_ids),
            EntitlementRedemption.business_day == day,
        )
        .group_by(EntitlementRedemption.membership_id)
    )
    return Counter({mid: n for mid, n in rows.all()})


async def redeemed_seat_ids(session: AsyncSession, seat_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """有会员权益核销的玩家（DAT 会员占比用，S9a）。"""
    if not seat_ids:
        return set()
    rows = await session.scalars(
        select(EntitlementRedemption.seat_id)
        .where(EntitlementRedemption.seat_id.in_(seat_ids))
        .distinct()
    )
    return set(rows)


async def record_redemptions(
    session: AsyncSession, order_id: uuid.UUID, items: list[RedemptionIn], *, actor: Principal
) -> None:
    """订单付清时写核销（MBR-04）。每个（会员卡, 订单, 玩家）只记一次。"""
    for it in items:
        result = await session.execute(
            insert(EntitlementRedemption)
            .values(
                id=new_id(),
                membership_id=it.membership_id,
                order_id=order_id,
                seat_id=it.seat_id,
                business_day=it.business_day,
                amount_fen=it.amount_fen,
            )
            .on_conflict_do_nothing(constraint="uq_redemption")
        )
        if result.rowcount:  # type: ignore[attr-defined]
            await events.publish(
                session,
                "ENTITLEMENT_REDEEMED",
                {
                    "membership_id": str(it.membership_id),
                    "order_id": str(order_id),
                    "seat_id": str(it.seat_id),
                    "business_day": it.business_day.isoformat(),
                    "amount_fen": it.amount_fen,
                },
                entity_refs={"membership_id": str(it.membership_id)},
                actor=actor,
            )


def _state(m: Membership, today: date) -> str:
    if m.status != ACTIVE:
        return m.status
    if today < m.valid_from_day:
        return "NOT_STARTED"
    if today > m.valid_to_day:
        return "EXPIRED"
    return "VALID"


async def list_for_user(
    session: AsyncSession, user_id: uuid.UUID, today: date, *, include_expired: bool
) -> list[MembershipOut]:
    stmt = (
        select(Membership, MembershipProduct.name, BenefitVersion.config)
        .join(MembershipProduct, MembershipProduct.id == Membership.product_id)
        .join(BenefitVersion, BenefitVersion.id == Membership.benefit_version_id)
        .where(Membership.user_id == user_id, Membership.store_id == current_store_id())
        .order_by(Membership.valid_to_day.desc())
    )
    if not include_expired:
        stmt = stmt.where(Membership.valid_to_day >= today)
    rows = (await session.execute(stmt)).all()
    counts = await redemption_counts(session, [m.id for m, _, _ in rows], today)
    return [
        MembershipOut(
            id=m.id,
            product_id=m.product_id,
            product_name=name,
            benefit_version_id=m.benefit_version_id,
            benefit=BenefitConfig.model_validate(cfg),
            valid_from_day=m.valid_from_day,
            valid_to_day=m.valid_to_day,
            status=m.status,
            state=_state(m, today),
            used_today=counts.get(m.id, 0),
            suspended_reason=m.suspended_reason,
        )
        for m, name, cfg in rows
    ]


async def _set_status(
    session: AsyncSession,
    membership_id: uuid.UUID,
    *,
    expect: str,
    to: str,
    reason: str,
    actor: Principal,
) -> None:
    m = (
        await session.execute(
            select(Membership)
            .where(Membership.id == membership_id, Membership.store_id == current_store_id())
            .with_for_update()
        )
    ).scalar_one_or_none()
    if m is None:
        raise NotFound("MBR_MEMBERSHIP_NOT_FOUND", "会员卡不存在")
    if m.status != expect:
        raise Conflict("MBR_MEMBERSHIP_STATE", "会员卡当前状态不能执行这个操作，请刷新")
    m.status = to
    m.suspended_reason = reason if to == SUSPENDED else None
    m.version += 1
    await session.flush()
    action = "suspend" if to == SUSPENDED else "resume"
    await audit.record(
        session,
        actor=actor,
        action=f"mbr.membership.{action}",
        target_type="membership",
        target_id=m.id,
        reason=reason,
        before={"status": expect},
        after={"status": to},
    )
    await events.publish(
        session,
        "MEMBERSHIP_SUSPENDED" if to == SUSPENDED else "MEMBERSHIP_RESUMED",
        {"membership_id": str(m.id)},
        entity_refs={"user_id": str(m.user_id), "membership_id": str(m.id)},
        actor=actor,
    )


async def suspend(
    session: AsyncSession, membership_id: uuid.UUID, reason: str, *, actor: Principal
) -> None:
    await _set_status(
        session, membership_id, expect=ACTIVE, to=SUSPENDED, reason=reason, actor=actor
    )


async def resume(
    session: AsyncSession, membership_id: uuid.UUID, reason: str, *, actor: Principal
) -> None:
    await iam.require_user(session, await user_of(session, membership_id))  # S39
    await _set_status(
        session, membership_id, expect=SUSPENDED, to=ACTIVE, reason=reason, actor=actor
    )


async def user_of(session: AsyncSession, membership_id: uuid.UUID) -> uuid.UUID:
    uid = (
        await session.execute(
            select(Membership.user_id).where(
                Membership.id == membership_id, Membership.store_id == current_store_id()
            )
        )
    ).scalar_one_or_none()
    if uid is None:
        raise NotFound("MBR_MEMBERSHIP_NOT_FOUND", "会员卡不存在")
    return uid


# ---------- 退款（S5c spec §4.6） ----------


async def _by_order(
    session: AsyncSession, order_id: uuid.UUID, *, lock: bool = False
) -> Membership:
    stmt = select(Membership).where(
        Membership.source_order_id == order_id, Membership.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    m = (await session.execute(stmt)).scalar_one_or_none()
    if m is None:
        raise NotFound("MBR_MEMBERSHIP_NOT_FOUND", "这张订单没有开通会员卡")
    return m


async def membership_refund_quote(session: AsyncSession, order_id: uuid.UUID, paid_fen: int) -> int:
    """会员卡退款参考金额：已付 × 剩余天数 ÷ 总天数（向下取整）；已退款的卡为 0。"""
    m = await _by_order(session, order_id)
    if m.status == REFUNDED:
        return 0
    today = await str_service.business_day(session)
    total = (m.valid_to_day - m.valid_from_day).days + 1
    remaining = (m.valid_to_day - max(today, m.valid_from_day)).days + 1
    remaining = max(0, min(total, remaining))
    return paid_fen * remaining // total


async def refund_membership(
    session: AsyncSession, order_id: uuid.UUID, *, reason: str, actor: Principal
) -> None:
    """会员卡订单退款成功：会员卡变为 REFUNDED（不再用于计费，历史核销不变）。重复调用安全。"""
    m = await _by_order(session, order_id, lock=True)
    if m.status == REFUNDED:
        return
    before = m.status
    m.status = REFUNDED
    m.suspended_reason = reason
    m.version += 1
    await session.flush()
    await events.publish(
        session,
        "MEMBERSHIP_REFUNDED",
        {"membership_id": str(m.id), "order_id": str(order_id), "from_status": before},
        entity_refs={"user_id": str(m.user_id), "membership_id": str(m.id)},
        actor=actor,
    )


async def has_unexpired(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """有没到期的会员卡，包括还没开始的续费卡；停用、已退的不算（S39 spec §2）。"""
    last = await session.scalar(
        select(func.max(Membership.valid_to_day)).where(
            Membership.user_id == user_id,
            Membership.store_id == current_store_id(),
            Membership.status == ACTIVE,
        )
    )
    return last is not None and last >= await str_service.business_day(session)
