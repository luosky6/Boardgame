"""自动优惠与优惠券模板的配置、发券与作废（PLT-06，S10a spec §3.1、§4.1）。"""

import uuid
from datetime import date, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.reasons import Reason
from app.core.store import current_store_id
from app.iam import service as iam_service
from app.plt.service import audit, events
from app.txn.models import COUPON_AVAILABLE, COUPON_REVOKED, Coupon, CouponTemplate, Promotion
from app.txn.promotions import (
    CouponConfig,
    Promo,
    check_coupon_config,
    parse_promotion_config,
)
from app.txn.schemas import (
    AdminCouponOut,
    CouponIssueIn,
    CouponOut,
    CouponTemplateIn,
    CouponTemplateOut,
    CouponTemplateUpdate,
    PromotionIn,
    PromotionOut,
    PromotionUpdate,
)

MAX_ADMIN_LIST = 100


def _invalid(e: ValidationError | ValueError) -> AppError:
    msg = e.errors()[0]["msg"] if isinstance(e, ValidationError) else str(e)
    return AppError("TXN_PROMOTION_INVALID", f"配置不正确：{msg}", status_code=400)


def _promotion_fields(data: PromotionIn) -> dict[str, Any]:
    try:
        cfg = parse_promotion_config(data.kind, data.config)
    except ValidationError as e:
        raise _invalid(e) from e
    if data.valid_from and data.valid_to and data.valid_from > data.valid_to:
        raise AppError("TXN_PROMOTION_INVALID", "有效期的开始不能晚于结束", status_code=400)
    return {
        "kind": data.kind,
        "name": data.name,
        "stackable": data.stackable,
        "active": data.active,
        "config": cfg.model_dump(mode="json"),
        "valid_from": data.valid_from,
        "valid_to": data.valid_to,
    }


async def _record(
    session: AsyncSession,
    actor: Principal,
    action: str,
    target_type: str,
    target_id: uuid.UUID,
    before: dict[str, Any] | None,
    after: dict[str, Any],
    reason: str | None = None,
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before=before,
        after=after,
        reason=reason,
    )


# ---------- 自动优惠 ----------


async def list_promotions(session: AsyncSession) -> list[PromotionOut]:
    rows = await session.scalars(
        select(Promotion)
        .where(Promotion.store_id == current_store_id())
        .order_by(Promotion.active.desc(), Promotion.created_at)
    )
    return [PromotionOut.model_validate(p) for p in rows]


async def create_promotion(
    session: AsyncSession, data: PromotionIn, *, actor: Principal
) -> PromotionOut:
    now = clock.now()
    p = Promotion(
        id=new_id(),
        store_id=current_store_id(),
        created_at=now,
        created_by=actor.staff_id,
        updated_at=now,
        updated_by=actor.staff_id,
        version=1,
        **_promotion_fields(data),
    )
    session.add(p)
    await session.flush()
    out = PromotionOut.model_validate(p)
    await _record(
        session, actor, "txn.promotion.create", "promotion", p.id, None, out.model_dump(mode="json")
    )
    return out


async def update_promotion(
    session: AsyncSession, promotion_id: uuid.UUID, data: PromotionUpdate, *, actor: Principal
) -> PromotionOut:
    p = await session.scalar(
        select(Promotion)
        .where(Promotion.id == promotion_id, Promotion.store_id == current_store_id())
        .with_for_update()
    )
    if p is None:
        raise NotFound("TXN_PROMOTION_NOT_FOUND", "优惠不存在")
    if p.version != data.version:
        raise Conflict("TXN_STALE", "已被别人修改，请刷新")
    if data.kind != p.kind:
        raise AppError("TXN_PROMOTION_INVALID", "不能修改优惠的种类", status_code=400)
    before = PromotionOut.model_validate(p).model_dump(mode="json")
    for k, v in _promotion_fields(data).items():
        setattr(p, k, v)
    p.version += 1
    p.updated_at, p.updated_by = clock.now(), actor.staff_id
    await session.flush()
    out = PromotionOut.model_validate(p)
    await _record(
        session,
        actor,
        "txn.promotion.update",
        "promotion",
        p.id,
        before,
        out.model_dump(mode="json"),
    )
    return out


async def active_promotions(session: AsyncSession, day_from: date, day_to: date) -> list[Promo]:
    """报价用：启用、有效期与这些营业日有交集的自动优惠。"""
    rows = await session.scalars(
        select(Promotion).where(
            Promotion.store_id == current_store_id(),
            Promotion.active.is_(True),
            (Promotion.valid_from.is_(None)) | (Promotion.valid_from <= day_to),
            (Promotion.valid_to.is_(None)) | (Promotion.valid_to >= day_from),
        )
    )
    return [
        Promo(
            id=str(p.id),
            version=p.version,
            kind=p.kind,
            name=p.name,
            stackable=p.stackable,
            config=parse_promotion_config(p.kind, p.config),
            valid_from=p.valid_from,
            valid_to=p.valid_to,
        )
        for p in rows
    ]


# ---------- 优惠券模板 ----------


def _template_fields(data: CouponTemplateIn) -> dict[str, Any]:
    try:
        cfg = CouponConfig.model_validate(data.config)
        check_coupon_config(data.kind, cfg)
    except (ValidationError, ValueError) as e:
        raise _invalid(e) from e
    return {
        "kind": data.kind,
        "name": data.name,
        "config": cfg.model_dump(mode="json", exclude_none=True),
        "valid_days": data.valid_days,
        "stackable": data.stackable,
        "active": data.active,
    }


async def list_templates(session: AsyncSession) -> list[CouponTemplateOut]:
    rows = await session.scalars(
        select(CouponTemplate)
        .where(CouponTemplate.store_id == current_store_id())
        .order_by(CouponTemplate.active.desc(), CouponTemplate.created_at)
    )
    return [CouponTemplateOut.model_validate(t) for t in rows]


async def create_template(
    session: AsyncSession, data: CouponTemplateIn, *, actor: Principal
) -> CouponTemplateOut:
    now = clock.now()
    t = CouponTemplate(
        id=new_id(),
        store_id=current_store_id(),
        created_at=now,
        updated_at=now,
        version=1,
        **_template_fields(data),
    )
    session.add(t)
    await session.flush()
    out = CouponTemplateOut.model_validate(t)
    await _record(
        session,
        actor,
        "txn.coupon_template.create",
        "coupon_template",
        t.id,
        None,
        out.model_dump(mode="json"),
    )
    return out


async def _template(
    session: AsyncSession, template_id: uuid.UUID, *, lock: bool = False
) -> CouponTemplate:
    stmt = select(CouponTemplate).where(
        CouponTemplate.id == template_id, CouponTemplate.store_id == current_store_id()
    )
    t = await session.scalar(stmt.with_for_update() if lock else stmt)
    if t is None:
        raise NotFound("TXN_COUPON_TEMPLATE_NOT_FOUND", "优惠券模板不存在")
    return t


async def update_template(
    session: AsyncSession,
    template_id: uuid.UUID,
    data: CouponTemplateUpdate,
    *,
    actor: Principal,
) -> CouponTemplateOut:
    t = await _template(session, template_id, lock=True)
    if t.version != data.version:
        raise Conflict("TXN_STALE", "已被别人修改，请刷新")
    if data.kind != t.kind:
        raise AppError("TXN_PROMOTION_INVALID", "不能修改券的种类", status_code=400)
    before = CouponTemplateOut.model_validate(t).model_dump(mode="json")
    for k, v in _template_fields(data).items():
        setattr(t, k, v)
    t.version += 1
    t.updated_at = clock.now()
    await session.flush()
    out = CouponTemplateOut.model_validate(t)
    await _record(
        session,
        actor,
        "txn.coupon_template.update",
        "coupon_template",
        t.id,
        before,
        out.model_dump(mode="json"),
    )
    return out


# ---------- 发券、作废、列表 ----------


def coupon_out[T: CouponOut](model: type[T], c: Coupon) -> T:
    out = model.model_validate(c)
    out.expired = c.status == COUPON_AVAILABLE and c.expires_at <= clock.now()
    return out


async def issue(
    session: AsyncSession, data: CouponIssueIn, *, actor: Principal
) -> list[AdminCouponOut]:
    t = await _template(session, data.template_id)
    if not t.active:
        raise Conflict("TXN_COUPON_TEMPLATE_INACTIVE", "这个券模板已停用")
    user = await iam_service.find_user_by_code(session, data.user_code.upper())
    now = clock.now()
    coupons = [
        Coupon(
            id=new_id(),
            store_id=current_store_id(),
            template_id=t.id,
            template_version=t.version,
            kind=t.kind,
            name=t.name,
            config=t.config,
            stackable=t.stackable,
            user_id=user.id,
            status=COUPON_AVAILABLE,
            issued_at=now,
            expires_at=now + timedelta(days=t.valid_days),
            issued_by=actor.staff_id,
            reason=data.reason,
            version=1,
        )
        for _ in range(data.count)
    ]
    session.add_all(coupons)
    await session.flush()
    ids = [str(c.id) for c in coupons]
    await _record(
        session,
        actor,
        "txn.coupon.issue",
        "user",
        user.id,
        None,
        {"template_id": str(t.id), "template_version": t.version, "coupon_ids": ids},
        reason=data.reason,
    )
    await events.publish(
        session,
        "COUPON_ISSUED",
        {"template_id": str(t.id), "coupon_ids": ids, "user_id": str(user.id)},
        entity_refs={"user_id": str(user.id)},
        actor=actor,
    )
    return [coupon_out(AdminCouponOut, c) for c in coupons]


async def coupon_template_exists(session: AsyncSession, template_id: uuid.UUID) -> bool:
    return (
        await session.scalar(
            select(CouponTemplate.id).where(
                CouponTemplate.id == template_id, CouponTemplate.store_id == current_store_id()
            )
        )
    ) is not None


async def coupon_template_names(
    session: AsyncSession, ids: list[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """券模板名称（S18 兑换项展示）。"""
    if not ids:
        return {}
    rows = await session.execute(
        select(CouponTemplate.id, CouponTemplate.name).where(
            CouponTemplate.store_id == current_store_id(), CouponTemplate.id.in_(ids)
        )
    )
    return {i: n for i, n in rows.all()}


async def issue_system(
    session: AsyncSession,
    template_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
    *,
    actor: Principal,
) -> uuid.UUID:
    """系统发 1 张券（S13b 自动化运营）：模板必须启用；审计与事件同手工发券。

    reason 是 `Reason` 时，来源说明码和参数一并存下（前端按码翻译，S22）。
    """
    t = await _template(session, template_id)
    if not t.active:
        raise Conflict("TXN_COUPON_TEMPLATE_INACTIVE", "这个券模板已停用")
    now = clock.now()
    c = Coupon(
        id=new_id(),
        store_id=current_store_id(),
        template_id=t.id,
        template_version=t.version,
        kind=t.kind,
        name=t.name,
        config=t.config,
        stackable=t.stackable,
        user_id=user_id,
        status=COUPON_AVAILABLE,
        issued_at=now,
        expires_at=now + timedelta(days=t.valid_days),
        issued_by=None,
        reason=str(reason),
        source_code=reason.code if isinstance(reason, Reason) else None,
        source_params=dict(reason.params) if isinstance(reason, Reason) else {},
        version=1,
    )
    session.add(c)
    await session.flush()
    after = {"template_id": str(t.id), "template_version": t.version, "coupon_ids": [str(c.id)]}
    await _record(
        session, actor, "txn.coupon.issue", "user", user_id, None, after, reason=str(reason)
    )
    await events.publish(
        session,
        "COUPON_ISSUED",
        {"template_id": str(t.id), "coupon_ids": [str(c.id)], "user_id": str(user_id)},
        entity_refs={"user_id": str(user_id)},
        actor=actor,
    )
    return c.id


async def revoke(
    session: AsyncSession, coupon_id: uuid.UUID, reason: str, *, actor: Principal
) -> AdminCouponOut:
    c = await session.scalar(
        select(Coupon)
        .where(Coupon.id == coupon_id, Coupon.store_id == current_store_id())
        .with_for_update()
    )
    if c is None:
        raise NotFound("TXN_COUPON_NOT_FOUND", "优惠券不存在")
    if c.status != COUPON_AVAILABLE:
        raise Conflict("TXN_COUPON_NOT_AVAILABLE", "只能作废还没用的券")
    c.status = COUPON_REVOKED
    c.version += 1
    await session.flush()
    await _record(
        session,
        actor,
        "txn.coupon.revoke",
        "coupon",
        c.id,
        {"status": COUPON_AVAILABLE},
        {"status": COUPON_REVOKED},
        reason=reason,
    )
    return coupon_out(AdminCouponOut, c)


async def list_admin(
    session: AsyncSession, *, user_code: str | None, status: str | None
) -> list[AdminCouponOut]:
    stmt = select(Coupon).where(Coupon.store_id == current_store_id())
    if user_code:
        user = await iam_service.find_user_by_code(session, user_code.strip().upper())
        stmt = stmt.where(Coupon.user_id == user.id)
    if status:
        stmt = stmt.where(Coupon.status == status)
    rows = await session.scalars(stmt.order_by(Coupon.issued_at.desc()).limit(MAX_ADMIN_LIST))
    return [coupon_out(AdminCouponOut, c) for c in rows]


async def my_coupons(session: AsyncSession, user_id: uuid.UUID) -> list[CouponOut]:
    rows = await session.scalars(
        select(Coupon)
        .where(
            Coupon.store_id == current_store_id(),
            Coupon.user_id == user_id,
            Coupon.status != COUPON_REVOKED,
        )
        .order_by(Coupon.expires_at)
    )
    return [coupon_out(CouponOut, c) for c in rows]
