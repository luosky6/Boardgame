"""点单（TXN-04，S5c spec §4.2）：挂到结账的记为待结账点单，下单即付的生成商品订单。

玩家是否计费中、属于谁由 SES 校验后传进来（点单入口在 SES，TXN 不读 SES 的表）。
"""

import uuid
from collections import OrderedDict
from dataclasses import dataclass

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.plt.service import audit, events
from app.str import service as str_service
from app.txn.models import (
    AT_CHECKOUT,
    CHARGE_CANCELLED,
    CHARGE_PENDING,
    ON_SALE,
    QUOTED,
    SRC_PRODUCT,
    PendingCharge,
    Product,
    ProductCategory,
)
from app.txn.schemas import CartItem, ChargeOut, ProductOrderOut, TruncatedItem
from app.txn.service.orders import (
    ProductItem,
    _create_order,
    order_out,
    product_lines,
)
from app.txn.service.sales import _expires_at
from app.txn.service.settings import get_settings


@dataclass(frozen=True)
class SeatRef:
    """SES 校验过的玩家：ID、访客编号、绑定的用户。"""

    seat_id: uuid.UUID
    label: str
    user_id: uuid.UUID | None


def _rules(c: ProductCategory) -> dict[str, object]:
    return {
        "category_id": str(c.id),
        "pay_timing": c.pay_timing,
        "wallet_allowed": c.wallet_allowed,
        "member_discount_allowed": c.member_discount_allowed,
        "wallet_discount_allowed": c.wallet_discount_allowed and c.wallet_allowed,
    }


async def _resolve(
    session: AsyncSession, items: list[CartItem]
) -> tuple[list[tuple[Product, ProductCategory, int]], dict[uuid.UUID, int]]:
    """合并同一商品的数量（不超过 txn.settings 的单项上限），校验在售、分类在用。

    返回 (解析结果, 被截断的商品 → 合并后请求的总数)。单条超限直接报错；只有合并后超限才截断。
    """
    limit = (await get_settings(session)).cart_qty_max
    qty: OrderedDict[uuid.UUID, int] = OrderedDict()
    requested: dict[uuid.UUID, int] = {}
    for it in items:
        if it.qty > limit:
            raise AppError(
                "TXN_QTY_LIMIT",
                f"单个商品最多 {limit} 件",
                details={"limit": limit},
            )
        requested[it.product_id] = requested.get(it.product_id, 0) + it.qty
        qty[it.product_id] = min(requested[it.product_id], limit)
    rows = await session.execute(
        select(Product, ProductCategory)
        .join(ProductCategory, ProductCategory.id == Product.category_id)
        .where(Product.id.in_(list(qty)), Product.store_id == current_store_id())
    )
    found = {p.id: (p, c) for p, c in rows.all()}
    out = []
    for pid, n in qty.items():
        if pid not in found or found[pid][0].status != ON_SALE or not found[pid][1].active:
            raise Conflict("TXN_PRODUCT_UNAVAILABLE", "有商品已停售，请刷新后重新选择")
        out.append((*found[pid], n))
    cut = {pid: r for pid, r in requested.items() if r > qty[pid]}
    return out, cut


async def place_product_order(
    session: AsyncSession,
    *,
    seat: SeatRef | None,
    buyer_user_id: uuid.UUID | None,
    items: list[CartItem],
    actor: Principal,
) -> ProductOrderOut:
    """点单。seat 为空表示顾客当前不在桌：只能点下单即付的商品。

    buyer_user_id：商品订单的付款人（顾客本人；店员代点时为玩家绑定的用户，可以为空）。
    """
    if buyer_user_id is not None and seat is None:
        await iam.require_user(session, buyer_user_id)
    resolved, cut = await _resolve(session, items)
    later = [x for x in resolved if x[1].pay_timing == AT_CHECKOUT]
    now_items = [x for x in resolved if x[1].pay_timing != AT_CHECKOUT]
    if later and seat is None:
        raise Conflict("TXN_NEED_SEAT", "挂到结账的商品需要先入桌，请联系店员")
    now = clock.now()
    charges = []
    for p, c, n in later:
        assert seat is not None
        ch = PendingCharge(
            id=new_id(),
            store_id=current_store_id(),
            seat_id=seat.seat_id,
            user_id=actor.user_id if not actor.is_staff else None,
            product_id=p.id,
            name=p.name,
            unit_price_fen=p.price_fen,
            qty=n,
            rules=_rules(c),
            status=CHARGE_PENDING,
            created_at=now,
            created_by=actor.staff_id,
        )
        session.add(ch)
        charges.append(ch)
    await session.flush()
    order = None
    if now_items:
        day = await str_service.business_day(session, now)
        lines = await product_lines(
            session,
            [
                ProductItem(
                    product_id=p.id,
                    name=p.name,
                    unit_price_fen=p.price_fen,
                    qty=n,
                    rules=_rules(c),
                    seat_id=seat.seat_id if seat else None,
                )
                for p, c, n in now_items
            ],
            label="",
            owner=buyer_user_id,
            others=False,
            day=day,
            with_discount=True,
        )
        order = await _create_order(
            session,
            lines=lines,
            source_type=SRC_PRODUCT,
            source_id=new_id(),
            status=QUOTED,
            bill_to_user_id=buyer_user_id,
            actor=actor,
            expires_at=await _expires_at(session),
            seat_ids=[seat.seat_id] if seat else [],
        )
    await events.publish(
        session,
        "PRODUCT_ORDERED",
        {
            "seat_id": str(seat.seat_id) if seat else None,
            "charge_ids": [str(x.id) for x in charges],
            "order_id": str(order.id) if order else None,
            "items": [{"product_id": str(p.id), "name": p.name, "qty": n} for p, _, n in resolved],
        },
        entity_refs={"seat_id": str(seat.seat_id)} if seat else {},
        actor=actor,
    )
    return ProductOrderOut(
        charges=[ChargeOut.model_validate(x) for x in charges],
        order=await order_out(session, order) if order else None,
        truncated=[
            TruncatedItem(product_id=p.id, name=p.name, requested_qty=cut[p.id], qty=n)
            for p, _, n in resolved
            if p.id in cut
        ],
    )


async def seat_charges(
    session: AsyncSession, seat_ids: list[uuid.UUID], *, pending_only: bool = True
) -> list[ChargeOut]:
    if not seat_ids:
        return []
    stmt = select(PendingCharge).where(
        PendingCharge.seat_id.in_(seat_ids), PendingCharge.store_id == current_store_id()
    )
    if pending_only:
        stmt = stmt.where(PendingCharge.status == CHARGE_PENDING)
    rows = await session.execute(stmt.order_by(PendingCharge.created_at, PendingCharge.id))
    return [ChargeOut.model_validate(x) for x in rows.scalars()]


async def has_pending_charges(session: AsyncSession, seat_id: uuid.UUID) -> bool:
    return bool(
        await session.scalar(
            select(
                exists().where(
                    PendingCharge.seat_id == seat_id, PendingCharge.status == CHARGE_PENDING
                )
            )
        )
    )


async def cancel_charge(
    session: AsyncSession, charge_id: uuid.UUID, *, reason: str, actor: Principal
) -> ChargeOut:
    ch = (
        await session.execute(
            select(PendingCharge)
            .where(PendingCharge.id == charge_id, PendingCharge.store_id == current_store_id())
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ch is None:
        raise NotFound("TXN_CHARGE_NOT_FOUND", "点单不存在")
    if ch.status != CHARGE_PENDING:
        raise Conflict("TXN_CHARGE_STATE", "这条点单已结账或已取消，不能再取消")
    ch.status = CHARGE_CANCELLED
    ch.cancelled_at, ch.cancelled_by, ch.cancel_reason = clock.now(), actor.staff_id, reason
    ch.version += 1
    await session.flush()
    await events.publish(
        session,
        "CHARGE_CANCELLED",
        {
            "charge_id": str(ch.id),
            "seat_id": str(ch.seat_id),
            "amount_fen": ch.unit_price_fen * ch.qty,
        },
        entity_refs={"seat_id": str(ch.seat_id)},
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.charge.cancel",
        target_type="pending_charge",
        target_id=ch.id,
        before={"status": CHARGE_PENDING},
        after={"status": CHARGE_CANCELLED},
        reason=reason,
    )
    return ChargeOut.model_validate(ch)
