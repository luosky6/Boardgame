"""租借（S12b，GAM-13、TXN-11）：店员登记租出、押金、到期提醒与逾期、延期、归还验收、丢失。

- 租出只能由店员登记（硬性规则 7）；顾客由身份码识别。
- 押金、费用只经 TXN 公开接口：押金单独记账不算收入，归还后原路全额退回，丢失没收；
  租金、逾期费、赔偿合成一张待付费用订单（欠款）。退还、没收由系统操作（SYSTEM）。
- 金额、租期全部来自配置 gam.rental（core-flow §5 ？ → 默认不收费）。
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import on_commit
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam.models import (
    MAINTENANCE,
    ON_SHELF,
    R_ACTIVE,
    R_CANCELLED,
    R_LOST,
    R_OVERDUE,
    R_PENDING,
    R_RETURNED,
    RENTAL_OPEN,
    RENTED,
    RETIRED,
    SHELF,
    Asset,
    ComponentManifest,
    GameCopy,
    GameEdition,
    GameTitle,
    Rental,
)
from app.gam.schemas import (
    ManifestItem,
    RentalCancelIn,
    RentalExtendIn,
    RentalIn,
    RentalLostIn,
    RentalOut,
    RentalQuote,
    RentalReturnIn,
    RentalSettings,
)
from app.gam.service import upkeep
from app.gam.service.copies import _load as load_copy
from app.gam.service.copies import move_location
from app.iam import service as iam
from app.plt.service import audit, config, dicts, events, notify
from app.txn import service as txn

SETTINGS_KEY = "gam.rental"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="gam.rental")
DAY = timedelta(hours=24)
ACTIVE_LIKE = (R_ACTIVE, R_OVERDUE)
RECENT = timedelta(days=30)  # 店员列表"最近归还"
MINE_RECENT = timedelta(days=90)


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> RentalSettings:
    value = await config.get(session, SETTINGS_KEY)
    return RentalSettings.model_validate(value) if value else RentalSettings()


async def put_settings(
    session: AsyncSession, data: RentalSettings, *, actor: Principal
) -> RentalSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        RentalSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 内部 ----------


def _days(delta: timedelta) -> int:
    """按 24 小时向上取整的天数（不足 0 记 0）。"""
    if delta <= timedelta(0):
        return 0
    return -(-delta // DAY)


async def _load(session: AsyncSession, rid: uuid.UUID, *, lock: bool = False) -> Rental:
    stmt = select(Rental).where(Rental.id == rid, Rental.store_id == current_store_id())
    if lock:
        stmt = stmt.with_for_update()
    r = await session.scalar(stmt)
    if r is None:
        raise NotFound("GAM_RENTAL_NOT_FOUND", "租借不存在")
    return r


def _require(r: Rental, allowed: tuple[str, ...], version: int | None = None) -> None:
    if r.status not in allowed:
        raise Conflict(
            "GAM_RENTAL_STATE", "这条租借的状态已变化，请刷新", details={"status": r.status}
        )
    if version is not None and r.version != version:
        raise Conflict("GAM_RENTAL_STATE", "这条租借已在别处修改，请刷新后重试")


def _set_status(r: Rental, status: str, now: datetime) -> None:
    r.status, r.status_at = status, now
    r.version += 1


async def _publish(
    session: AsyncSession, r: Rental, event_type: str, actor: Principal, **extra: object
) -> None:
    await events.publish(
        session,
        event_type,
        {"rental_id": str(r.id), "copy_id": str(r.copy_id), "status": r.status, **extra},
        entity_refs={"rental_id": str(r.id), "copy_id": str(r.copy_id), "user_id": str(r.user_id)},
        entity_key=f"rental:{r.id}",
        actor=actor,
    )


async def _copy_to(
    session: AsyncSession,
    copy_id: uuid.UUID,
    to: str,
    *,
    actor: Principal,
    now: datetime,
    reason: str | None = None,
) -> None:
    """库存随租借变化：在架 ⇄ 已租出；归还缺件损坏 → 维修中；丢失 → 退役。"""
    copy, asset, _, _ = await load_copy(session, copy_id, lock=True)
    old = copy.status
    if to == RENTED:
        await move_location(session, asset.id, now)  # 带出店：结束货架位置
    elif to == ON_SHELF and copy.home_shelf_zone_id is not None:
        await move_location(
            session, asset.id, now, location_type=SHELF, location_id=copy.home_shelf_zone_id
        )
    if to == MAINTENANCE:
        await upkeep.open_auto(session, asset.id, reason or "租借归还送修", actor=actor, now=now)
    copy.status = to
    copy.version += 1
    await session.flush()
    await events.publish(
        session,
        "ASSET_STATE_CHANGED",
        {"copy_id": str(asset.id), "from_status": old, "to_status": to, "reason": reason},
        entity_refs={"copy_id": str(asset.id)},
        entity_key=f"copy:{asset.id}",
        actor=actor,
    )


def _notify(session: AsyncSession, user_id: uuid.UUID, template: str, data: dict[str, str]) -> None:
    def _send() -> None:
        notify.send([user_id], template, data)

    on_commit(session, _send)


async def _title_name(session: AsyncSession, copy_id: uuid.UUID) -> str:
    _, _, _, title = await load_copy(session, copy_id)
    return title.name


# ---------- 输出 ----------


async def _outs(
    session: AsyncSession, rows: list[Rental], *, with_manifest: bool = False
) -> list[RentalOut]:
    if not rows:
        return []
    copy_ids = list({r.copy_id for r in rows})
    names = {
        asset_id: (code, tid, tname)
        for asset_id, code, tid, tname in (
            await session.execute(
                select(Asset.id, Asset.code, GameTitle.id, GameTitle.name)
                .join(GameCopy, GameCopy.asset_id == Asset.id)
                .join(GameEdition, GameEdition.id == GameCopy.edition_id)
                .join(GameTitle, GameTitle.id == GameEdition.title_id)
                .where(Asset.id.in_(copy_ids))
            )
        ).all()
    }
    users = {}
    for uid in {r.user_id for r in rows}:
        users[uid] = await iam.get_user_brief(session, uid)
    out = []
    for r in rows:
        code, tid, tname = names[r.copy_id]
        user = users.get(r.user_id)
        dep = await txn.deposit_state(session, r.deposit_order_id) if r.deposit_order_id else None
        fee = await txn.get_order(session, r.fee_order_id) if r.fee_order_id else None
        manifest = None
        if with_manifest:
            m = await session.get(ComponentManifest, r.copy_id)
            manifest = [ManifestItem.model_validate(i) for i in m.items] if m else []
        out.append(
            RentalOut(
                id=r.id,
                copy_id=r.copy_id,
                copy_code=code,
                title_id=tid,
                title_name=tname,
                user_code=user.code if user else None,
                user_nickname=user.nickname if user else None,
                status=r.status,  # type: ignore[arg-type]
                days=r.days,
                note=r.note,
                deposit_fen=r.deposit_fen,
                deposit_order_id=r.deposit_order_id,
                deposit_status=dep.status if dep else None,
                deposit_pay_code=dep.pay_code if dep and dep.status == "QUOTED" else None,
                deposit_refunded_fen=dep.refunded_fen if dep else 0,
                deposit_forfeited=bool(dep and dep.forfeited),
                rented_at=r.rented_at,
                started_at=r.started_at,
                due_at=r.due_at,
                returned_at=r.returned_at,
                condition=r.condition,  # type: ignore[arg-type]
                condition_note=r.condition_note,
                rent_fen=r.rent_fen,
                overdue_fen=r.overdue_fen,
                damage_fen=r.damage_fen,
                fee_order_id=r.fee_order_id,
                fee_pay_code=fee.pay_code if fee and fee.due_fen > 0 else None,
                fee_status=fee.status if fee else None,
                cancel_reason=r.cancel_reason,
                status_at=r.status_at,
                version=r.version,
                manifest=manifest,
            )
        )
    return out


async def _out(session: AsyncSession, r: Rental, *, with_manifest: bool = True) -> RentalOut:
    (o,) = await _outs(session, [r], with_manifest=with_manifest)
    return o


async def detail(session: AsyncSession, rid: uuid.UUID, *, principal: Principal) -> RentalOut:
    """详情：有 gam.rental 的店员，或租借人本人。"""
    r = await _load(session, rid)
    if not principal.has("gam.rental") and r.user_id != principal.user_id:
        raise Forbidden("GAM_RENTAL_FORBIDDEN", "只能查看自己的租借")
    return await _out(session, r)


async def list_rentals(
    session: AsyncSession, *, view: str = "open", copy_id: uuid.UUID | None = None
) -> list[RentalOut]:
    """店员列表：open = 未结束（逾期在前、到期早的在前）；recent = 最近 30 天结束的。"""
    stmt = select(Rental).where(Rental.store_id == current_store_id())
    if copy_id is not None:
        stmt = stmt.where(Rental.copy_id == copy_id)
    if view == "open":
        stmt = stmt.where(Rental.status.in_(RENTAL_OPEN)).order_by(
            (Rental.status != R_OVERDUE), Rental.due_at.asc().nulls_last(), Rental.rented_at
        )
    else:
        stmt = (
            stmt.where(Rental.status.not_in(RENTAL_OPEN), Rental.status_at >= clock.now() - RECENT)
            .order_by(Rental.status_at.desc())
            .limit(100)
        )
    return await _outs(session, list((await session.scalars(stmt)).all()))


async def mine(session: AsyncSession, user_id: uuid.UUID) -> list[RentalOut]:
    """我的租借（C-17）：未结束的和最近 90 天结束的。"""
    rows = await session.scalars(
        select(Rental)
        .where(
            Rental.store_id == current_store_id(),
            Rental.user_id == user_id,
            (Rental.status.in_(RENTAL_OPEN)) | (Rental.status_at >= clock.now() - MINE_RECENT),
        )
        .order_by(Rental.rented_at.desc())
        .limit(50)
    )
    return await _outs(session, list(rows.all()))


# ---------- 租出、取消、生效 ----------


async def create(session: AsyncSession, data: RentalIn, *, actor: Principal) -> RentalOut:
    s = await get_settings(session)
    if not s.enabled:
        raise AppError("GAM_RENTAL_DISABLED", "本店暂不提供租借")
    if data.days > s.max_days:
        raise AppError("GAM_RENTAL_DAYS", f"租期最多 {s.max_days} 天")
    user = await iam.identify_by_code(session, data.identity_code)
    # 同一位顾客并发租出时串行，保证"同时未结束的租借"上限
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"gam.rental.user:{user.id}"}
    )
    if await txn.has_outstanding_debt(session, user.id):
        raise Conflict("GAM_RENTAL_DEBT", "顾客有未补缴的欠款，补缴后才能租借")
    n = await session.scalar(
        select(func.count())
        .select_from(Rental)
        .where(Rental.user_id == user.id, Rental.status.in_(RENTAL_OPEN))
    )
    if (n or 0) >= s.max_active_per_user:
        raise Conflict(
            "GAM_RENTAL_TOO_MANY", f"每位顾客同时最多租 {s.max_active_per_user} 盒，请先归还"
        )
    copy, asset, _, title = await load_copy(session, data.copy_id, lock=True)
    if copy.status != ON_SHELF:
        status = await dicts.label(session, "gam.copy_status", copy.status)
        raise Conflict(
            "GAM_COPY_NOT_RENTABLE",
            f"这盒{status}，不能租出",
            details={"status": copy.status},
        )
    now = clock.now()
    r = Rental(
        id=new_id(),
        store_id=current_store_id(),
        copy_id=asset.id,
        user_id=user.id,
        status=R_PENDING if s.deposit_fen > 0 else R_ACTIVE,
        days=data.days,
        note=data.note or None,
        deposit_fen=s.deposit_fen,
        rented_at=now,
        status_at=now,
        created_by=actor.staff_id,
        version=1,
    )
    if r.status == R_ACTIVE:
        r.started_at, r.due_at = now, now + data.days * DAY
    session.add(r)
    await session.flush()
    if s.deposit_fen > 0:
        dep = await txn.create_rental_deposit_order(
            session, rental_id=r.id, amount_fen=s.deposit_fen, user_id=user.id, actor=actor
        )
        r.deposit_order_id = dep.order_id
        await session.flush()
    await _copy_to(session, asset.id, RENTED, actor=actor, now=now, reason="租出")
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.create",
        target_type="rental",
        target_id=r.id,
        after={"copy": asset.code, "days": r.days, "deposit_fen": r.deposit_fen},
    )
    await _publish(session, r, "RENTAL_CREATED", actor, days=r.days, deposit_fen=r.deposit_fen)
    if r.status == R_ACTIVE:
        await _publish(session, r, "RENTAL_STARTED", actor, due_at=r.due_at.isoformat())  # type: ignore[union-attr]
    return await _out(session, r)


async def cancel(
    session: AsyncSession, rid: uuid.UUID, data: RentalCancelIn, *, actor: Principal
) -> RentalOut:
    """取消待付押金的租借：作废押金订单（正在支付时拒绝），库存回到在架。"""
    r = await _load(session, rid, lock=True)
    _require(r, (R_PENDING,))
    if r.deposit_order_id and not await txn.void_unpaid_deposit(
        session, r.deposit_order_id, reason=data.reason, actor=SYSTEM
    ):
        raise Conflict("GAM_RENTAL_STATE", "押金已付，租借已生效，请刷新")
    await _cancel(session, r, data.reason, actor)
    return await _out(session, r)


async def _cancel(session: AsyncSession, r: Rental, reason: str, actor: Principal) -> None:
    now = clock.now()
    _set_status(r, R_CANCELLED, now)
    r.cancel_reason = reason
    await session.flush()
    await _copy_to(session, r.copy_id, ON_SHELF, actor=actor, now=now, reason="租借取消")
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.cancel",
        target_type="rental",
        target_id=r.id,
        reason=reason,
    )
    await _publish(session, r, "RENTAL_CANCELLED", actor, reason=reason)


async def on_deposit_paid(session: AsyncSession, rid: uuid.UUID) -> None:
    """押金付清：待付 → 租借中，到期从付清时刻起算；租借已取消 → 自动全额退还。"""
    r = await session.scalar(select(Rental).where(Rental.id == rid).with_for_update())
    if r is None:
        return
    if r.status == R_PENDING:
        now = clock.now()
        _set_status(r, R_ACTIVE, now)
        r.started_at, r.due_at = now, now + r.days * DAY
        await session.flush()
        await _publish(session, r, "RENTAL_STARTED", SYSTEM, due_at=r.due_at.isoformat())
    elif r.status == R_CANCELLED and r.deposit_order_id:
        await txn.refund_deposit(
            session, r.deposit_order_id, reason="租借已取消，退还押金", actor=SYSTEM
        )


# ---------- 延期、归还、丢失 ----------


async def extend(
    session: AsyncSession, rid: uuid.UUID, data: RentalExtendIn, *, actor: Principal
) -> RentalOut:
    """延期：到期时刻改为现在起 days 天后；总租期不超过 max_days（从生效算起）。"""
    r = await _load(session, rid, lock=True)
    _require(r, ACTIVE_LIKE, data.version)
    s = await get_settings(session)
    now = clock.now()
    assert r.started_at is not None and r.due_at is not None
    new_due = now + data.days * DAY
    total = _days(new_due - r.started_at)
    if total > s.max_days:
        raise AppError("GAM_RENTAL_DAYS", f"从租出算起最多租 {s.max_days} 天")
    old_due, old_status = r.due_at, r.status
    r.due_at, r.days, r.reminded_at = new_due, total, None
    if r.status == R_OVERDUE:
        _set_status(r, R_ACTIVE, now)
    else:
        r.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.extend",
        target_type="rental",
        target_id=r.id,
        before={"due_at": old_due.isoformat(), "status": old_status},
        after={"due_at": new_due.isoformat(), "status": r.status},
    )
    await _publish(session, r, "RENTAL_EXTENDED", actor, due_at=new_due.isoformat())
    return await _out(session, r)


def quote_of(r: Rental, s: RentalSettings, now: datetime) -> RentalQuote:
    assert r.started_at is not None and r.due_at is not None
    rented = max(1, _days(now - r.started_at))
    overdue = _days(now - r.due_at)
    return RentalQuote(
        rented_days=rented,
        overdue_days=overdue,
        rent_fen=s.rent_fen_per_day * rented,
        overdue_fen=s.overdue_fen_per_day * overdue,
    )


async def quote(session: AsyncSession, rid: uuid.UUID) -> RentalQuote:
    r = await _load(session, rid)
    _require(r, ACTIVE_LIKE)
    return quote_of(r, await get_settings(session), clock.now())


async def _fee_order(
    session: AsyncSession, r: Rental, items: list[tuple[str, int, str]], actor: Principal
) -> None:
    if sum(fen for _, fen, _ in items) <= 0:
        return
    fee = await txn.create_rental_fee_order(
        session, rental_id=r.id, items=items, user_id=r.user_id, actor=actor
    )
    r.fee_order_id = fee.order_id


async def return_(
    session: AsyncSession, rid: uuid.UUID, data: RentalReturnIn, *, actor: Principal
) -> RentalOut:
    """归还验收：算租金、逾期费，加上赔偿生成待付费用订单；押金全额退回；库存上架或送修。"""
    r = await _load(session, rid, lock=True)
    _require(r, ACTIVE_LIKE, data.version)
    now = clock.now()
    q = quote_of(r, await get_settings(session), now)
    _set_status(r, R_RETURNED, now)
    r.returned_at, r.returned_by = now, actor.staff_id
    r.condition, r.condition_note = data.condition, data.note or None
    r.rent_fen, r.overdue_fen, r.damage_fen = q.rent_fen, q.overdue_fen, data.damage_fen
    await session.flush()
    await _fee_order(
        session,
        r,
        [
            ("租金", q.rent_fen, "RENTAL_RENT"),
            ("逾期费", q.overdue_fen, "RENTAL_OVERDUE_FEE"),
            ("损坏赔偿", data.damage_fen, "RENTAL_DAMAGE"),
        ],
        actor,
    )
    if r.deposit_order_id:
        await txn.refund_deposit(
            session, r.deposit_order_id, reason="租借归还，退还押金", actor=SYSTEM
        )
    if data.condition == "OK":
        await _copy_to(session, r.copy_id, ON_SHELF, actor=actor, now=now, reason="租借归还")
    else:
        condition = await dicts.label(session, "gam.condition", data.condition)
        reason = f"租借归还{condition}：{data.note}"
        await _copy_to(session, r.copy_id, MAINTENANCE, actor=actor, now=now, reason=reason)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.return",
        target_type="rental",
        target_id=r.id,
        after={
            "condition": r.condition,
            "rent_fen": r.rent_fen,
            "overdue_fen": r.overdue_fen,
            "damage_fen": r.damage_fen,
        },
        reason=data.note,
    )
    await _publish(
        session,
        r,
        "RENTAL_RETURNED",
        actor,
        condition=r.condition,
        fee_fen=r.rent_fen + r.overdue_fen + r.damage_fen,
    )
    return await _out(session, r)


async def lost(
    session: AsyncSession, rid: uuid.UUID, data: RentalLostIn, *, actor: Principal
) -> RentalOut:
    """登记丢失（gam.catalog.manage）：没收押金，可填赔偿（费用订单），库存退役。"""
    if not actor.has("gam.catalog.manage"):
        raise Forbidden(
            "CORE_PERMISSION_DENIED",
            "没有登记丢失的权限",
            details={"permission": "gam.catalog.manage"},
        )
    r = await _load(session, rid, lock=True)
    _require(r, ACTIVE_LIKE, data.version)
    now = clock.now()
    _set_status(r, R_LOST, now)
    r.condition_note, r.damage_fen = data.reason, data.damage_fen
    await session.flush()
    await _fee_order(session, r, [("丢失赔偿", data.damage_fen, "RENTAL_LOST")], actor)
    if r.deposit_order_id:
        await txn.forfeit_deposit(
            session, r.deposit_order_id, reason="租借丢失，没收押金", actor=SYSTEM
        )
    await _copy_to(
        session, r.copy_id, RETIRED, actor=actor, now=now, reason=f"租借丢失：{data.reason}"
    )
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.rental.lost",
        target_type="rental",
        target_id=r.id,
        after={"damage_fen": r.damage_fen},
        reason=data.reason,
    )
    await _publish(session, r, "RENTAL_LOST", actor, damage_fen=r.damage_fen)
    return await _out(session, r)


# ---------- 统计（S13a，DAT-08） ----------


@dataclass(frozen=True)
class RentalStats:
    rented: int  # 区间内登记租出
    returned: int
    lost: int
    overdue_now: int  # 此刻逾期中


async def stats(session: AsyncSession, t0: datetime, t1: datetime) -> RentalStats:
    store = current_store_id()

    async def n(*conds: object) -> int:
        return (
            await session.scalar(
                select(func.count()).select_from(Rental).where(Rental.store_id == store, *conds)  # type: ignore[arg-type]
            )
        ) or 0

    return RentalStats(
        rented=await n(Rental.rented_at >= t0, Rental.rented_at < t1),
        returned=await n(Rental.returned_at >= t0, Rental.returned_at < t1),
        lost=await n(Rental.status == R_LOST, Rental.status_at >= t0, Rental.status_at < t1),
        overdue_now=await n(Rental.status == R_OVERDUE),
    )


# ---------- 定时任务 ----------


async def sweep(session: AsyncSession) -> int:
    """每 5 分钟：到期提醒（只一次）、逾期、押金过期未付取消。返回处理条数。"""
    s = await get_settings(session)
    now = clock.now()
    n = 0
    store = current_store_id()
    if s.remind_hours > 0:
        soon = await session.scalars(
            select(Rental)
            .where(
                Rental.store_id == store,
                Rental.status == R_ACTIVE,
                Rental.reminded_at.is_(None),
                Rental.due_at > now,
                Rental.due_at <= now + timedelta(hours=s.remind_hours),
            )
            .with_for_update(skip_locked=True)
        )
        for r in list(soon):
            r.reminded_at = now
            assert r.due_at is not None
            _notify(
                session,
                r.user_id,
                "RENTAL_DUE_SOON",
                {"title": await _title_name(session, r.copy_id), "due_at": r.due_at.isoformat()},
            )
            n += 1
    late = await session.scalars(
        select(Rental)
        .where(Rental.store_id == store, Rental.status == R_ACTIVE, Rental.due_at <= now)
        .with_for_update(skip_locked=True)
    )
    for r in list(late):
        _set_status(r, R_OVERDUE, now)
        await session.flush()
        await _publish(session, r, "RENTAL_OVERDUE", SYSTEM)
        assert r.due_at is not None
        _notify(
            session,
            r.user_id,
            "RENTAL_OVERDUE",
            {"title": await _title_name(session, r.copy_id), "due_at": r.due_at.isoformat()},
        )
        n += 1
    pending = await session.scalars(
        select(Rental)
        .where(
            Rental.store_id == store,
            Rental.status == R_PENDING,
            Rental.deposit_order_id.is_not(None),
        )
        .with_for_update(skip_locked=True)
    )
    for r in list(pending):
        assert r.deposit_order_id is not None
        dep = await txn.deposit_state(session, r.deposit_order_id)
        if dep.status == "VOIDED" or (dep.expired and not dep.payment_in_progress):
            if dep.status == "QUOTED":
                await txn.void_unpaid_deposit(
                    session, r.deposit_order_id, reason="押金未支付", actor=SYSTEM
                )
            await _cancel(session, r, "押金未支付", SYSTEM)
            n += 1
    return n


async def has_open(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """有没归还的租借，包括待付押金的（注销前检查，S39）。"""
    stmt = select(Rental.id).where(Rental.user_id == user_id, Rental.status.in_(RENTAL_OPEN))
    return bool(await session.scalar(stmt.limit(1)))


__all__ = [
    "RentalStats",
    "stats",
    "cancel",
    "create",
    "detail",
    "ensure_default_settings",
    "extend",
    "get_settings",
    "has_open",
    "list_rentals",
    "lost",
    "mine",
    "on_deposit_paid",
    "put_settings",
    "quote",
    "return_",
    "sweep",
]
