"""给 TXN 收入日报用的只读汇总（S5d plan §1）。只返回数据，不含任何个人资料。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.store import current_store_id
from app.mbr.models import Membership, WalletAccount, WalletLedger


@dataclass(frozen=True)
class LedgerEntry:
    type: str  # TOPUP / BONUS / SPEND / REFUND / REVERSAL
    bucket: str  # PRINCIPAL / BONUS
    amount_fen: int  # 入账为正、扣减为负
    ref_type: str | None
    ref_id: uuid.UUID | None
    created_at: datetime


async def ledger_entries(
    session: AsyncSession, start: datetime, end: datetime
) -> list[LedgerEntry]:
    """本门店 [start, end) 内的全部储值流水。"""
    rows = await session.execute(
        select(WalletLedger)
        .join(WalletAccount, WalletAccount.id == WalletLedger.account_id)
        .where(
            WalletAccount.store_id == current_store_id(),
            WalletLedger.created_at >= start,
            WalletLedger.created_at < end,
        )
    )
    return [
        LedgerEntry(e.type, e.bucket, e.amount_fen, e.ref_type, e.ref_id, e.created_at)
        for e in rows.scalars()
    ]


async def wallet_totals(session: AsyncSession) -> tuple[int, int]:
    """全店当前储值余额（本金, 赠送）。"""
    row = (
        await session.execute(
            select(
                func.coalesce(func.sum(WalletAccount.principal_fen), 0),
                func.coalesce(func.sum(WalletAccount.bonus_fen), 0),
            ).where(WalletAccount.store_id == current_store_id())
        )
    ).one()
    return int(row[0]), int(row[1])


async def memberships_by_orders(
    session: AsyncSession, order_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[date, date]]:
    """会员卡订单 → 卡的有效期（首日, 末日）。"""
    if not order_ids:
        return {}
    rows = await session.execute(
        select(
            Membership.source_order_id, Membership.valid_from_day, Membership.valid_to_day
        ).where(
            Membership.store_id == current_store_id(), Membership.source_order_id.in_(order_ids)
        )
    )
    return {oid: (a, b) for oid, a, b in rows if oid is not None}
