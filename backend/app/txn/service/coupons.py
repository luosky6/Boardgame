"""优惠券在订单上的锁定、换券、释放与使用（S10a spec §4.2）。

券行只追加：换券时给原券行追加一行正数冲回（快照 reversal_of），再加新券行。
订单当前用的券 = 状态 LOCKED / USED 且 order_id 是这张订单的券。
"""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import events
from app.txn.models import (
    COUPON_AVAILABLE,
    COUPON_LOCKED,
    COUPON_USED,
    LINE_COUPON,
    LINE_PROMOTION,
    LINE_REDEMPTION,
    LINE_SEAT_TIME,
    SRC_CHECKOUT,
    Coupon,
    OrderLine,
    SalesOrder,
)
from app.txn.promotions import CouponConfig, CouponSeat, coupon_cuts


@dataclass
class SeatNet:
    """一个玩家的时长费净额与用过的优惠（储值折扣、团购券、券都按它算）。"""

    seat_id: uuid.UUID
    gross_fen: int
    minutes: int
    net_fen: int = 0
    discounted: bool = False  # 用过会员权益或自动优惠（不含券）
    all_stackable: bool = True  # 用过的优惠（含券）是否都可叠加


def seat_nets(lines: list[OrderLine], *, with_coupon: bool = True) -> dict[uuid.UUID, SeatNet]:
    """按订单行汇总每个玩家：时长费 − 会员权益 − 自动优惠（− 有效的券分摊）。"""
    out: dict[uuid.UUID, SeatNet] = {}
    for x in lines:
        if x.kind == LINE_SEAT_TIME and x.ref_id is not None:
            out[x.ref_id] = SeatNet(x.ref_id, x.amount_fen, x.minutes or 0, x.amount_fen)
    for x in lines:
        if x.kind not in (LINE_REDEMPTION, LINE_PROMOTION):
            continue
        s = out.get(uuid.UUID(str(x.snapshot["seat_id"])))
        if s is not None:
            s.net_fen += x.amount_fen
            s.discounted = True
            s.all_stackable &= bool(x.snapshot.get("stackable"))
    if with_coupon:
        for x in live_coupon_lines(lines):
            for sid, cut in dict(x.snapshot.get("seat_cuts", {})).items():
                s = out.get(uuid.UUID(sid))
                if s is not None:
                    s.net_fen -= int(cut)
                    s.all_stackable &= bool(x.snapshot.get("stackable"))
    return out


def live_coupon_lines(lines: list[OrderLine]) -> list[OrderLine]:
    """还有效的券行（没被冲回的）。"""
    reversed_ids = {
        str(x.snapshot["reversal_of"])
        for x in lines
        if x.kind == LINE_COUPON and "reversal_of" in x.snapshot
    }
    return [
        x
        for x in lines
        if x.kind == LINE_COUPON
        and "reversal_of" not in x.snapshot
        and str(x.id) not in reversed_ids
    ]


def coupon_seats(lines: list[OrderLine]) -> list[CouponSeat]:
    """算券时的玩家输入：不含已有的券。"""
    return [
        CouponSeat(
            seat_id=str(s.seat_id),
            net_fen=s.net_fen,
            minutes=s.minutes,
            discounted=s.discounted,
            all_stackable=s.all_stackable,
        )
        for s in seat_nets(lines, with_coupon=False).values()
    ]


def cuts_for(c: Coupon, seats: list[CouponSeat]) -> dict[str, int]:
    return coupon_cuts(c.kind, CouponConfig.model_validate(c.config), c.stackable, seats)


async def _lines(session: AsyncSession, order_id: uuid.UUID) -> list[OrderLine]:
    return list(
        await session.scalars(
            select(OrderLine).where(OrderLine.order_id == order_id).order_by(OrderLine.seq)
        )
    )


async def current_coupon(session: AsyncSession, order_id: uuid.UUID) -> Coupon | None:
    return await session.scalar(
        select(Coupon).where(
            Coupon.order_id == order_id, Coupon.status.in_((COUPON_LOCKED, COUPON_USED))
        )
    )


async def usable_coupons(
    session: AsyncSession, user_id: uuid.UUID, now: datetime, *, lock: bool = False
) -> list[Coupon]:
    stmt = (
        select(Coupon)
        .where(
            Coupon.store_id == current_store_id(),
            Coupon.user_id == user_id,
            Coupon.status == COUPON_AVAILABLE,
            Coupon.expires_at > now,
        )
        .order_by(Coupon.expires_at, Coupon.id)
    )
    if lock:
        stmt = stmt.with_for_update(skip_locked=True)
    return list(await session.scalars(stmt))


def _add_line(
    session: AsyncSession,
    order: SalesOrder,
    lines: list[OrderLine],
    amount: int,
    description: str,
    coupon_id: uuid.UUID | None,
    snapshot: dict[str, Any],
    actor: Principal,
    desc_code: str,
    desc_params: dict[str, Any],
) -> OrderLine:
    line = OrderLine(
        id=new_id(),
        order_id=order.id,
        seq=max((x.seq for x in lines), default=0) + 1,
        kind=LINE_COUPON,
        ref_type="COUPON",
        ref_id=coupon_id,
        description=description,
        desc_code=desc_code,
        desc_params=desc_params,
        minutes=None,
        amount_fen=amount,
        snapshot=snapshot,
        created_at=clock.now(),
        created_by=actor.staff_id,
    )
    session.add(line)
    lines.append(line)
    order.adjust_fen += amount
    order.total_fen += amount
    return line


async def attach(
    session: AsyncSession,
    order: SalesOrder,
    lines: list[OrderLine],
    coupon: Coupon,
    cuts: dict[str, int],
    *,
    actor: Principal,
) -> int:
    """锁定券并加券行（券行已锁）。返回优惠金额。"""
    off = sum(cuts.values())
    _add_line(
        session,
        order,
        lines,
        -off,
        f"优惠券（{coupon.name}）",
        coupon.id,
        {
            "coupon_id": str(coupon.id),
            "template_id": str(coupon.template_id),
            "template_version": coupon.template_version,
            "kind": coupon.kind,
            "name": coupon.name,
            "stackable": coupon.stackable,
            "seat_cuts": cuts,
        },
        actor,
        "COUPON",
        {"name": coupon.name},
    )
    coupon.status, coupon.order_id = COUPON_LOCKED, order.id
    coupon.version += 1
    order.version += 1
    await session.flush()
    return off


async def detach(
    session: AsyncSession, order: SalesOrder, lines: list[OrderLine], *, actor: Principal
) -> Coupon | None:
    """撤下订单当前的券：追加冲回行，券回到可用。"""
    live = live_coupon_lines(lines)
    coupon = await session.scalar(
        select(Coupon)
        .where(Coupon.order_id == order.id, Coupon.status == COUPON_LOCKED)
        .with_for_update()
    )
    for x in live:
        _add_line(
            session,
            order,
            lines,
            -x.amount_fen,
            f"取消{x.description}",
            x.ref_id,
            {
                **x.snapshot,
                "reversal_of": str(x.id),
                "seat_cuts": {k: -int(v) for k, v in dict(x.snapshot["seat_cuts"]).items()},
            },
            actor,
            "LINE_REVERSAL",
            {
                "inner_code": x.desc_code,
                "inner_params": x.desc_params,
                "inner_description": x.description,
            },
        )
    if coupon is not None:
        coupon.status, coupon.order_id = COUPON_AVAILABLE, None
        coupon.version += 1
    order.version += 1
    await session.flush()
    return coupon


async def lock_best(
    session: AsyncSession, order: SalesOrder, payer_user_id: uuid.UUID, *, actor: Principal
) -> int:
    """报价时自动选付款人最划算的券（相同时先到期的）。返回优惠金额（0 = 没有可用的）。"""
    if order.source_type != SRC_CHECKOUT:
        return 0
    lines = await _lines(session, order.id)
    seats = coupon_seats(lines)
    best: tuple[int, Coupon, dict[str, int]] | None = None
    for c in await usable_coupons(session, payer_user_id, clock.now(), lock=True):
        cuts = cuts_for(c, seats)
        off = sum(cuts.values())
        if off > 0 and (best is None or off > best[0]):
            best = (off, c, cuts)
    if best is None:
        return 0
    return await attach(session, order, lines, best[1], best[2], actor=actor)


async def change(
    session: AsyncSession,
    order: SalesOrder,
    coupon_id: uuid.UUID | None,
    *,
    user_id: uuid.UUID,
    actor: Principal,
) -> None:
    """换券 / 不用券（订单已锁、已检查可以换）。"""
    lines = await _lines(session, order.id)
    current = await current_coupon(session, order.id)
    if current is not None and current.id == coupon_id:
        return
    new: Coupon | None = None
    if coupon_id is not None:
        new = await session.scalar(
            select(Coupon)
            .where(Coupon.id == coupon_id, Coupon.store_id == current_store_id())
            .with_for_update()
        )
        if new is None or new.user_id != user_id:
            raise Conflict("TXN_COUPON_NOT_FOUND", "优惠券不存在")
        if new.status != COUPON_AVAILABLE:
            raise Conflict("TXN_COUPON_USED", "这张券已被使用")
        if new.expires_at <= clock.now():
            raise Conflict("TXN_COUPON_EXPIRED", "这张券已过期")
    await detach(session, order, lines, actor=actor)
    if new is not None:
        cuts = cuts_for(new, coupon_seats(lines))
        if not cuts:
            raise Conflict("TXN_COUPON_NOT_APPLICABLE", "这张券在这张订单上用不了")
        await attach(session, order, lines, new, cuts, actor=actor)
    await events.publish(
        session,
        "COUPON_APPLIED",
        {
            "order_id": str(order.id),
            "coupon_id": str(new.id) if new else None,
            "old_coupon_id": str(current.id) if current else None,
            "total_fen": order.total_fen,
        },
        entity_refs={"order_id": str(order.id)},
        actor=actor,
    )


async def release(session: AsyncSession, order_id: uuid.UUID) -> None:
    """报价作废：占用的券回到可用（订单行不动，订单已作废）。"""
    await session.execute(
        update(Coupon)
        .where(Coupon.order_id == order_id, Coupon.status == COUPON_LOCKED)
        .values(status=COUPON_AVAILABLE, order_id=None, version=Coupon.version + 1)
    )


async def use(session: AsyncSession, order: SalesOrder, *, actor: Principal) -> None:
    """订单付清（同一事务）：占用的券变为已使用。重复调用安全。"""
    rows = list(
        await session.scalars(
            select(Coupon)
            .where(Coupon.order_id == order.id, Coupon.status == COUPON_LOCKED)
            .with_for_update()
        )
    )
    for c in rows:
        c.status, c.used_at = COUPON_USED, clock.now()
        c.version += 1
        await events.publish(
            session,
            "COUPON_USED",
            {"coupon_id": str(c.id), "order_id": str(order.id)},
            entity_refs={"order_id": str(order.id)},
            actor=actor,
        )
    await session.flush()
