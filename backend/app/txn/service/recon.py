"""对账（TXN-09，S5d spec §4.1）：按渠道、按营业日比对系统与对方账单 / 清点金额。

只生成比对结果；处理差异只填说明，不改动任何订单、支付或资金。
"""

import uuid
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit, dicts, events
from app.str import service as store
from app.txn.models import (
    AMOUNT_MISMATCH,
    CONFIRMED,
    ITEM_PAY,
    ITEM_REFUND,
    ITEM_TOTAL,
    ITEM_VOUCHER,
    MATCHED,
    ONLY_EXTERNAL,
    ONLY_INTERNAL,
    RECON_BALANCED,
    RECON_COUNT,
    RECON_HAS_DIFF,
    RECON_IMPORT,
    RECON_RESOLVED,
    REDEEMED,
    REFUND_SUCCEEDED,
    VOUCHER,
    WECHAT,
    Payment,
    ReconciliationBatch,
    ReconciliationItem,
    Refund,
    SalesOrder,
    VoucherRedemption,
)
from app.txn.schemas import ReconBatchBrief, ReconBatchOut, ReconIn, ReconItemOut
from app.txn.service.vouchers import normalize_code


@dataclass
class _Internal:
    kind: str
    ref_id: uuid.UUID
    order_id: uuid.UUID
    amount_fen: int
    keys: tuple[str, ...]  # 能和对方单号对上的键


@dataclass
class _Item:
    kind: str
    result: str
    ref_id: uuid.UUID | None
    order_id: uuid.UUID | None
    external_ref: str | None
    internal_fen: int | None
    external_fen: int | None


def _compare(internal: list[_Internal], external: list[tuple[str, str, int]]) -> list[_Item]:
    """逐笔比对。external 为 (kind, ref, amount)；系统侧按顺序在前，只在对方的排在后面。"""
    index: dict[tuple[str, str], _Internal] = {}
    for x in internal:
        for k in x.keys:
            index[(x.kind, k)] = x
    seen: dict[uuid.UUID, tuple[str, int]] = {}
    extra: list[_Item] = []
    for kind, ref, amount in external:
        hit = index.get((kind, ref))
        if hit is None or hit.ref_id in seen:
            extra.append(_Item(kind, ONLY_EXTERNAL, None, None, ref, None, amount))
        else:
            seen[hit.ref_id] = (ref, amount)
    out: list[_Item] = []
    for x in internal:
        if x.ref_id in seen:
            ref, amount = seen[x.ref_id]
            result = MATCHED if amount == x.amount_fen else AMOUNT_MISMATCH
            out.append(_Item(x.kind, result, x.ref_id, x.order_id, ref, x.amount_fen, amount))
        else:
            out.append(_Item(x.kind, ONLY_INTERNAL, x.ref_id, x.order_id, None, x.amount_fen, None))
    return out + extra


async def _wechat_internal(session: AsyncSession, start, end) -> list[_Internal]:  # type: ignore[no-untyped-def]
    pays = await session.execute(
        select(Payment)
        .where(
            Payment.store_id == current_store_id(),
            Payment.channel == WECHAT,
            Payment.status == CONFIRMED,
            Payment.confirmed_at >= start,
            Payment.confirmed_at < end,
        )
        .order_by(Payment.confirmed_at)
    )
    refunds = await session.execute(
        select(Refund)
        .where(
            Refund.store_id == current_store_id(),
            Refund.channel == WECHAT,
            Refund.status == REFUND_SUCCEEDED,
            Refund.completed_at >= start,
            Refund.completed_at < end,
        )
        .order_by(Refund.completed_at)
    )
    out = [
        _Internal(
            ITEM_PAY,
            p.id,
            p.order_id,
            p.amount_fen,
            tuple(k for k in (str(p.id), p.provider_txn_id) if k),
        )
        for p in pays.scalars()
    ]
    out += [
        _Internal(
            ITEM_REFUND,
            r.id,
            r.order_id,
            r.amount_fen,
            tuple(k for k in (str(r.id), r.provider_refund_id) if k),
        )
        for r in refunds.scalars()
    ]
    return out


async def _voucher_internal(
    session: AsyncSession,
    platform: str,
    start,
    end,  # type: ignore[no-untyped-def]
) -> list[_Internal]:
    rows = await session.execute(
        select(VoucherRedemption)
        .where(
            VoucherRedemption.store_id == current_store_id(),
            VoucherRedemption.platform == platform,
            VoucherRedemption.status == REDEEMED,
            VoucherRedemption.created_at >= start,
            VoucherRedemption.created_at < end,
        )
        .order_by(VoucherRedemption.created_at)
    )
    return [
        _Internal(ITEM_VOUCHER, v.id, v.order_id, v.settle_price_fen, (v.code,))
        for v in rows.scalars()
    ]


async def _channel_total(session: AsyncSession, channel: str, start, end) -> int:  # type: ignore[no-untyped-def]
    paid = await session.scalar(
        select(func.coalesce(func.sum(Payment.amount_fen), 0)).where(
            Payment.store_id == current_store_id(),
            Payment.channel == channel,
            Payment.status == CONFIRMED,
            Payment.confirmed_at >= start,
            Payment.confirmed_at < end,
        )
    )
    refunded = await session.scalar(
        select(func.coalesce(func.sum(Refund.amount_fen), 0)).where(
            Refund.store_id == current_store_id(),
            Refund.channel == channel,
            Refund.status == REFUND_SUCCEEDED,
            Refund.completed_at >= start,
            Refund.completed_at < end,
        )
    )
    return int(paid or 0) - int(refunded or 0)


def _external_rows(data: ReconIn) -> list[tuple[str, str, int]]:
    rows: list[tuple[str, str, int]] = []
    seen: set[tuple[str, str]] = set()
    for i, r in enumerate(data.rows, start=1):
        if data.channel == WECHAT and r.kind not in (ITEM_PAY, ITEM_REFUND):
            raise AppError("TXN_RECON_ROW_KIND", f"第 {i} 行：微信账单只能是支付或退款")
        if data.channel == VOUCHER and r.kind != ITEM_VOUCHER:
            raise AppError("TXN_RECON_ROW_KIND", f"第 {i} 行：团购明细只能是券码")
        ref = normalize_code(r.ref) if r.kind == ITEM_VOUCHER else r.ref
        if (r.kind, ref) in seen:
            raise AppError("TXN_RECON_DUPLICATE_REF", f"第 {i} 行：单号重复（{ref}）")
        seen.add((r.kind, ref))
        rows.append((r.kind, ref, r.amount_fen))
    return rows


async def create(session: AsyncSession, data: ReconIn, *, actor: Principal) -> ReconBatchOut:
    today = await store.business_day(session)
    if data.business_day > today:
        raise AppError("TXN_RECON_FUTURE_DAY", "不能对还没到的营业日对账")
    if (data.channel == VOUCHER) != (data.platform is not None):
        raise AppError("TXN_RECON_PLATFORM", "团购券对账要选平台，其他渠道不选")
    if data.platform is not None:
        await dicts.ensure_active(session, "txn.voucher_platform", data.platform)
    counting = data.channel not in (WECHAT, VOUCHER)
    if counting and data.counted_fen is None:
        raise AppError("TXN_RECON_COUNT_REQUIRED", "请录入清点金额")
    if not counting and data.counted_fen is not None:
        raise AppError("TXN_RECON_COUNT_REQUIRED", "导入账单的渠道不录清点金额")
    start, end = await store.day_bounds(session, data.business_day)

    if counting:
        expected = await _channel_total(session, data.channel, start, end)
        counted = data.counted_fen or 0
        items = [
            _Item(
                ITEM_TOTAL,
                MATCHED if counted == expected else AMOUNT_MISMATCH,
                None,
                None,
                None,
                expected,
                counted,
            )
        ]
        internal_fen, external_fen = expected, counted
    else:
        external = _external_rows(data)
        if data.channel == WECHAT:
            internal = await _wechat_internal(session, start, end)
        else:
            internal = await _voucher_internal(session, data.platform or "", start, end)
        items = _compare(internal, external)

        def signed(kind: str, amount: int) -> int:
            return -amount if kind == ITEM_REFUND else amount

        internal_fen = sum(signed(x.kind, x.amount_fen) for x in internal)
        external_fen = sum(signed(k, a) for k, _, a in external)

    diff = sum(1 for x in items if x.result != MATCHED)
    batch = ReconciliationBatch(
        id=new_id(),
        store_id=current_store_id(),
        channel=data.channel,
        platform=data.platform,
        business_day=data.business_day,
        source=RECON_COUNT if counting else RECON_IMPORT,
        status=RECON_HAS_DIFF if diff else RECON_BALANCED,
        internal_fen=internal_fen,
        external_fen=external_fen,
        matched_count=len(items) - diff,
        diff_count=diff,
        created_at=clock.now(),
        created_by=actor.staff_id,
    )
    session.add(batch)
    await session.flush()
    session.add_all(
        ReconciliationItem(
            id=new_id(),
            batch_id=batch.id,
            seq=i,
            kind=x.kind,
            result=x.result,
            ref_id=x.ref_id,
            order_id=x.order_id,
            external_ref=x.external_ref,
            internal_fen=x.internal_fen,
            external_fen=x.external_fen,
        )
        for i, x in enumerate(items, start=1)
    )
    await session.flush()
    summary = {
        "batch_id": str(batch.id),
        "channel": batch.channel,
        "platform": batch.platform,
        "business_day": batch.business_day.isoformat(),
        "internal_fen": internal_fen,
        "external_fen": external_fen,
        "diff_count": diff,
    }
    await events.publish(
        session,
        "RECONCILIATION_COMPLETED",
        summary,
        entity_key=f"recon:{batch.channel}:{batch.business_day.isoformat()}",
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.reconcile",
        target_type="reconciliation_batch",
        target_id=batch.id,
        after=summary,
    )
    return await get_batch(session, batch.id)


async def _load_batch(session: AsyncSession, batch_id: uuid.UUID, *, lock: bool = False):  # type: ignore[no-untyped-def]
    stmt = select(ReconciliationBatch).where(
        ReconciliationBatch.id == batch_id,
        ReconciliationBatch.store_id == current_store_id(),
    )
    if lock:
        stmt = stmt.with_for_update()
    batch = (await session.execute(stmt)).scalar_one_or_none()
    if batch is None:
        raise NotFound("TXN_RECON_NOT_FOUND", "对账记录不存在")
    return batch


async def get_batch(session: AsyncSession, batch_id: uuid.UUID) -> ReconBatchOut:
    batch = await _load_batch(session, batch_id)
    rows = (
        (
            await session.execute(
                select(ReconciliationItem)
                .where(ReconciliationItem.batch_id == batch.id)
                .order_by(ReconciliationItem.seq)
            )
        )
        .scalars()
        .all()
    )
    order_ids = {x.order_id for x in rows if x.order_id}
    codes: dict[uuid.UUID, str] = {}
    if order_ids:
        codes = dict(
            (
                await session.execute(
                    select(SalesOrder.id, SalesOrder.code).where(SalesOrder.id.in_(order_ids))
                )
            ).all()
        )
    items = [
        ReconItemOut.model_validate(x).model_copy(
            update={"order_code": codes.get(x.order_id) if x.order_id else None}
        )
        for x in rows
    ]
    return ReconBatchOut(**ReconBatchBrief.model_validate(batch).model_dump(), items=items)


async def list_batches(
    session: AsyncSession, *, business_day: date | None, channel: str | None, limit: int
) -> list[ReconBatchBrief]:
    stmt = select(ReconciliationBatch).where(ReconciliationBatch.store_id == current_store_id())
    if business_day is not None:
        stmt = stmt.where(ReconciliationBatch.business_day == business_day)
    if channel is not None:
        stmt = stmt.where(ReconciliationBatch.channel == channel)
    rows = await session.execute(
        stmt.order_by(
            ReconciliationBatch.business_day.desc(), ReconciliationBatch.created_at.desc()
        ).limit(limit)
    )
    return [ReconBatchBrief.model_validate(b) for b in rows.scalars()]


async def resolve_item(
    session: AsyncSession, item_id: uuid.UUID, note: str, *, actor: Principal
) -> ReconBatchOut:
    item = await session.get(ReconciliationItem, item_id)
    if item is None:
        raise NotFound("TXN_RECON_NOT_FOUND", "对账记录不存在")
    batch = await _load_batch(session, item.batch_id, lock=True)  # 锁批次，串行处理同一批的差异
    await session.refresh(item)
    if item.result == MATCHED or item.resolved_at is not None:
        raise Conflict("TXN_RECON_ITEM_RESOLVED", "这条已经处理过，或者不需要处理")
    item.resolved_at = clock.now()
    item.resolved_by = actor.staff_id
    item.resolution_note = note
    await session.flush()
    left = await session.scalar(
        select(func.count()).where(
            ReconciliationItem.batch_id == batch.id,
            ReconciliationItem.result != MATCHED,
            ReconciliationItem.resolved_at.is_(None),
        )
    )
    if not left:
        batch.status = RECON_RESOLVED
    await session.flush()
    payload = {"batch_id": str(batch.id), "item_id": str(item.id), "result": item.result}
    await events.publish(
        session,
        "RECONCILIATION_ITEM_RESOLVED",
        payload,
        entity_key=f"recon:{batch.channel}:{batch.business_day.isoformat()}",
        actor=actor,
    )
    await audit.record(
        session,
        actor=actor,
        action="txn.reconcile.resolve",
        target_type="reconciliation_item",
        target_id=item.id,
        after={**payload, "note": note},
    )
    return await get_batch(session, batch.id)
