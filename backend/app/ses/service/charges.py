"""点单入口（S5c spec §4.2）：SES 校验玩家，再交给 TXN 记点单或生成商品订单。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import Forbidden
from app.ses.models import ACTIVE
from app.ses.schemas import ProductOrderIn
from app.ses.service.common import load_seat, lock_sessions_of, require_active
from app.ses.service.queries import _my_seat
from app.txn import service as txn


async def place_order(
    session: AsyncSession, data: ProductOrderIn, *, actor: Principal
) -> txn.ProductOrderOut:
    if data.seat_id is not None:
        if actor.staff_id is None:
            raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以替玩家点单")
        _, (seat,) = await lock_sessions_of(session, [data.seat_id])
        require_active(seat)
        ref: txn.SeatRef | None = txn.SeatRef(seat.id, seat.label, seat.user_id)
        buyer = seat.user_id
    else:
        if actor.user_id is None:
            raise Forbidden("CORE_PERMISSION_DENIED", "请先登录")
        mine = await _my_seat(session, actor.user_id)
        # 正在结账中的玩家不能再挂单（TXN 会提示"需要先入桌"）；下单即付的照常
        ref = (
            txn.SeatRef(mine.id, mine.label, mine.user_id)
            if mine and mine.status == ACTIVE
            else None
        )
        buyer = actor.user_id
    return await txn.place_product_order(
        session, seat=ref, buyer_user_id=buyer, items=data.items, actor=actor
    )


async def my_charges(session: AsyncSession, user_id: uuid.UUID) -> list[txn.ChargeOut]:
    mine = await _my_seat(session, user_id)
    return await txn.seat_charges(session, [mine.id]) if mine else []


async def seat_charges(session: AsyncSession, seat_id: uuid.UUID) -> list[txn.ChargeOut]:
    seat = await load_seat(session, seat_id)
    return await txn.seat_charges(session, [seat.id])
