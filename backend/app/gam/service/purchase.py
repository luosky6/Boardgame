"""库存采购信息（S17，GAM-16）与给 DAT 回本分析的只读统计接口（DAT-12）。"""

import uuid
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import NotFound
from app.core.store import current_store_id
from app.gam.models import (
    RETIRED,
    Asset,
    GameCopy,
    GameEdition,
    GameTitle,
    Rental,
    Wishlist,
)
from app.gam.schemas import CopyPurchaseIn, CopyPurchaseOut
from app.plt.service import audit, dicts

FIELDS = ("purchase_price_fen", "purchased_on", "purchase_channel")


def _out(copy: GameCopy, code: str) -> CopyPurchaseOut:
    return CopyPurchaseOut(
        copy_id=copy.asset_id,
        code=code,
        purchase_price_fen=copy.purchase_price_fen,
        purchased_on=copy.purchased_on,
        purchase_channel=copy.purchase_channel,  # type: ignore[arg-type]
    )


async def get_purchase(session: AsyncSession, copy_id: uuid.UUID) -> CopyPurchaseOut:
    row = (
        await session.execute(
            select(GameCopy, Asset.code)
            .join(Asset, Asset.id == GameCopy.asset_id)
            .where(GameCopy.asset_id == copy_id, Asset.store_id == current_store_id())
        )
    ).one_or_none()
    if row is None:
        raise NotFound("GAM_COPY_NOT_FOUND", "库存不存在")
    return _out(*row)


async def set_purchase(
    session: AsyncSession, data: CopyPurchaseIn, *, actor: Principal
) -> list[CopyPurchaseOut]:
    """批量设置采购信息：只改请求里给出的字段（规格 §2），每盒一条审计。"""
    fields = [f for f in FIELDS if f in data.model_fields_set]
    ids = list(dict.fromkeys(data.copy_ids))
    rows = (
        await session.execute(
            select(GameCopy, Asset.code)
            .join(Asset, Asset.id == GameCopy.asset_id)
            .where(GameCopy.asset_id.in_(ids), Asset.store_id == current_store_id())
            .order_by(Asset.code)
            .with_for_update(of=GameCopy)
        )
    ).all()
    if len(rows) != len(ids):
        raise NotFound("GAM_COPY_NOT_FOUND", "有库存不存在")
    channel = data.purchase_channel
    # 已经是这个值的不算新选：停用的渠道允许原样保留
    if channel is not None and any(c.purchase_channel != channel for c, _ in rows):
        await dicts.ensure_active(session, "gam.purchase_channel", channel)
    out = []
    for copy, code in rows:
        before = {f: _json(getattr(copy, f)) for f in fields}
        for f in fields:
            setattr(copy, f, getattr(data, f))
        after = {f: _json(getattr(copy, f)) for f in fields}
        if before != after:
            await audit.record(
                session,
                actor=actor,
                action="gam.copy.purchase",
                target_type="copy",
                target_id=copy.asset_id,
                before=before,
                after=after,
            )
        out.append(_out(copy, code))
    await session.flush()
    return out


def _json(v: object) -> object:
    return v.isoformat() if isinstance(v, date) else v


# ---------- 给 DAT 的只读统计接口（S17 plan §1） ----------


@dataclass(frozen=True)
class PurchaseCopyStat:
    copy_id: uuid.UUID
    code: str
    title_id: uuid.UUID
    title_name: str
    status: str
    purchase_price_fen: int | None
    purchased_on: date | None
    purchase_channel: str | None
    registered_at: datetime


async def purchase_copies(session: AsyncSession) -> list[PurchaseCopyStat]:
    """本店没有退役的库存及其采购信息。"""
    rows = await session.execute(
        select(
            GameCopy.asset_id,
            Asset.code,
            GameTitle.id,
            GameTitle.name,
            GameCopy.status,
            GameCopy.purchase_price_fen,
            GameCopy.purchased_on,
            GameCopy.purchase_channel,
            Asset.created_at,
        )
        .join(Asset, Asset.id == GameCopy.asset_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(Asset.store_id == current_store_id(), GameCopy.status != RETIRED)
        .order_by(Asset.code)
    )
    return [PurchaseCopyStat(*r) for r in rows.all()]


@dataclass(frozen=True)
class TitleStockStat:
    title_id: uuid.UUID
    name: str
    arrival_status: str
    active_copies: int  # 没有退役的库存数


async def title_stock(session: AsyncSession) -> list[TitleStockStat]:
    """本店全部作品的到店状态和在用库存数。"""
    n = (
        select(GameEdition.title_id, func.count().label("n"))
        .join(GameCopy, GameCopy.edition_id == GameEdition.id)
        .where(GameCopy.status != RETIRED)
        .group_by(GameEdition.title_id)
        .subquery()
    )
    rows = await session.execute(
        select(GameTitle.id, GameTitle.name, GameTitle.arrival_status, func.coalesce(n.c.n, 0))
        .outerjoin(n, n.c.title_id == GameTitle.id)
        .where(GameTitle.store_id == current_store_id())
    )
    return [TitleStockStat(*r) for r in rows.all()]


async def wish_counts(session: AsyncSession) -> dict[uuid.UUID, int]:
    """每个作品当前在想玩清单里的人数。"""
    rows = await session.execute(
        select(Wishlist.title_id, func.count())
        .where(Wishlist.store_id == current_store_id())
        .group_by(Wishlist.title_id)
    )
    return {t: int(c) for t, c in rows.all()}


async def rental_copies(session: AsyncSession) -> dict[uuid.UUID, uuid.UUID]:
    """本店全部租借 → 被租的库存。"""
    rows = await session.execute(
        select(Rental.id, Rental.copy_id).where(Rental.store_id == current_store_id())
    )
    return {r: c for r, c in rows.all()}


async def last_rented_at(session: AsyncSession) -> dict[uuid.UUID, datetime]:
    """每盒最近一次登记租出的时间。"""
    rows = await session.execute(
        select(Rental.copy_id, func.max(Rental.rented_at))
        .where(Rental.store_id == current_store_id())
        .group_by(Rental.copy_id)
    )
    return {c: at for c, at in rows.all()}
