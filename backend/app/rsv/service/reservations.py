"""预约（RSV-01~04，S7a spec §4）：创建、修改、取消、列表、押金联动、爽约。

- 所有写操作先锁预约行（FOR UPDATE）；同桌预留和每人条数用事务级 advisory 锁防并发。
- 押金只通过 TXN 公开接口处理；退还、没收由系统操作（SYSTEM），不需要店员退款权限。
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.iam import service as iam
from app.plt.service import audit, config, events
from app.rsv.models import (
    ACTIVE,
    BY_STAFF,
    BY_SYSTEM,
    BY_USER,
    CANCELLED,
    CONFIRMED,
    NO_SHOW,
    PENDING,
    Reservation,
)
from app.rsv.schemas import (
    CancelIn,
    ReservationIn,
    ReservationOut,
    ReservationUpdate,
    RsvSettings,
    StaffReservationIn,
    TitleRef,
)
from app.str import service as str_service
from app.txn import service as txn

SETTINGS_KEY = "rsv.settings"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="rsv")
MANAGE = "rsv.manage"
RECENT_DAYS = 30


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> RsvSettings:
    value = await config.get(session, SETTINGS_KEY)
    return RsvSettings.model_validate(value) if value else RsvSettings()


async def put_settings(
    session: AsyncSession, data: RsvSettings, *, actor: Principal
) -> RsvSettings:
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
        action="rsv.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession, data: RsvSettings) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 读取与展示 ----------


async def _load(session: AsyncSession, rid: uuid.UUID, *, lock: bool = False) -> Reservation:
    stmt = select(Reservation).where(
        Reservation.id == rid, Reservation.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("RSV_NOT_FOUND", "预约不存在")
    return row


async def outs(session: AsyncSession, rows: list[Reservation]) -> list[ReservationOut]:
    if not rows:
        return []
    tables = {t.id: t.code for t in await str_service.list_tables(session)}
    title_ids = list({uuid.UUID(str(x)) for r in rows for x in r.wish_title_ids})
    names = await gam.title_names(session, title_ids)
    users = {}
    for uid in {r.user_id for r in rows if r.user_id}:
        users[uid] = await iam.get_user_brief(session, uid)
    deposits = await txn.deposit_states(
        session, [r.deposit_order_id for r in rows if r.deposit_order_id]
    )
    out = []
    for r in rows:
        u = users.get(r.user_id) if r.user_id else None
        d = deposits.get(r.deposit_order_id) if r.deposit_order_id else None
        wish = [uuid.UUID(str(x)) for x in r.wish_title_ids]
        out.append(
            ReservationOut(
                id=r.id,
                user_id=r.user_id,
                user_code=u.code if u else None,
                user_nickname=u.nickname if u else None,
                start_at=r.start_at,
                end_at=r.end_at,
                minutes=int((r.end_at - r.start_at).total_seconds() // 60),
                party_size=r.party_size,
                wish_titles=[TitleRef(id=t, name=names[t]) for t in wish if t in names],
                held_table_id=r.held_table_id,
                held_table_code=tables.get(r.held_table_id) if r.held_table_id else None,
                note=r.note,
                status=r.status,  # type: ignore[arg-type]
                deposit_fen=r.deposit_fen,
                deposit_order_id=r.deposit_order_id,
                deposit_pay_code=d.pay_code if d and d.status == "QUOTED" else None,
                deposit_status=d.status if d else None,
                deposit_refunded_fen=d.refunded_fen if d else 0,
                deposit_forfeited=bool(d and d.forfeited),
                cancel_reason=r.cancel_reason,
                cancelled_by=r.cancelled_by,
                by_staff=r.created_by is not None,
                status_at=r.status_at,
                created_at=r.created_at,
                version=r.version,
            )
        )
    return out


async def one_out(session: AsyncSession, r: Reservation) -> ReservationOut:
    return (await outs(session, [r]))[0]


async def my_reservations(session: AsyncSession, user_id: uuid.UUID) -> list[ReservationOut]:
    """我的预约：有效的 + 最近 30 天的。"""
    since = clock.now() - timedelta(days=RECENT_DAYS)
    rows = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.user_id == user_id,
            or_(Reservation.status.in_(ACTIVE), Reservation.start_at >= since),
        )
        .order_by(Reservation.start_at.desc(), Reservation.id.desc())
        .limit(50)
    )
    return await outs(session, list(rows))


async def list_by_day(
    session: AsyncSession, day_start: datetime, day_end: datetime
) -> list[ReservationOut]:
    rows = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.start_at >= day_start,
            Reservation.start_at < day_end,
        )
        .order_by(Reservation.start_at, Reservation.id)
    )
    return await outs(session, list(rows))


# ---------- 校验 ----------


async def _check_time(
    session: AsyncSession, s: RsvSettings, start_at: datetime, minutes: int
) -> tuple[datetime, datetime]:
    now = clock.now()
    start = clock.ensure_utc(start_at)
    if start <= now:
        raise AppError("RSV_TIME_PAST", "预约时间已经过去了")
    if start > now + timedelta(days=s.max_days_ahead):
        raise AppError("RSV_TOO_FAR_AHEAD", f"最多只能提前 {s.max_days_ahead} 天预约")
    if not s.min_minutes <= minutes <= s.max_minutes:
        raise AppError("RSV_DURATION_INVALID", f"时长要在 {s.min_minutes}~{s.max_minutes} 分钟之间")
    end = start + timedelta(minutes=minutes)
    day = await str_service.business_day(session, start)
    hours = await str_service.business_hours_on(session, day)
    if hours is None or start < hours[0] or end > hours[1]:
        raise AppError("RSV_OUTSIDE_HOURS", "预约时段不在营业时间内")
    return start, end


def _check_party(s: RsvSettings, party_size: int) -> None:
    if party_size > s.max_party_size:
        raise AppError("RSV_PARTY_SIZE_INVALID", f"人数最多 {s.max_party_size} 人")


async def _check_wish(session: AsyncSession, ids: list[uuid.UUID]) -> list[str]:
    ids = list(dict.fromkeys(ids))
    wish_max = (await get_settings(session)).wish_max
    if len(ids) > wish_max:
        raise AppError(
            "RSV_WISH_TOO_MANY",
            f"想玩的桌游最多 {wish_max} 个",
            details={"limit": wish_max},
        )
    names = await gam.title_names(session, ids, listed_only=True)
    if len(names) != len(ids):
        raise AppError("RSV_WISH_INVALID", "想玩的桌游不存在或已下架")
    return [str(x) for x in ids]


async def _lock_key(session: AsyncSession, key: str) -> None:
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))


async def _check_table(
    session: AsyncSession,
    table_id: uuid.UUID,
    start: datetime,
    end: datetime,
    *,
    exclude: uuid.UUID | None = None,
) -> None:
    """同一张桌上有效预约的时段不能重叠（S7a spec §4.2）。"""
    table = await str_service.get_table(session, table_id)
    if table.service_status != "IN_SERVICE":
        raise Conflict("RSV_TABLE_UNAVAILABLE", "这张桌已停用，不能预留")
    await _lock_key(session, f"rsv.table:{table_id}")
    stmt = select(Reservation.id).where(
        Reservation.held_table_id == table_id,
        Reservation.status.in_(ACTIVE),
        Reservation.start_at < end,
        Reservation.end_at > start,
    )
    if exclude is not None:
        stmt = stmt.where(Reservation.id != exclude)
    if (await session.execute(stmt.limit(1))).first() is not None:
        raise Conflict("RSV_TABLE_TAKEN", f"{table.code} 在这个时段已被预留")


async def _check_user(session: AsyncSession, user_id: uuid.UUID, s: RsvSettings | None) -> None:
    """有欠款不能预约（AC-27）；顾客自己建时还限制同时有效的条数。"""
    if await txn.has_outstanding_debt(session, user_id):
        raise Conflict("RSV_DEBT_OUTSTANDING", "有未补缴的欠款，请先补缴再预约")
    if s is None:
        return
    await _lock_key(session, f"rsv.user:{user_id}")
    count = await session.scalar(
        select(func.count())
        .select_from(Reservation)
        .where(Reservation.user_id == user_id, Reservation.status.in_(ACTIVE))
    )
    if (count or 0) >= s.max_active_per_user:
        raise Conflict(
            "RSV_TOO_MANY", f"最多同时保留 {s.max_active_per_user} 条预约，请先取消不需要的"
        )


# ---------- 事件 ----------


async def _publish(
    session: AsyncSession, r: Reservation, type_: str, actor: Principal, **extra: object
) -> None:
    await events.publish(
        session,
        type_,
        {
            "reservation_id": str(r.id),
            "start_at": r.start_at.isoformat(),
            "party_size": r.party_size,
            "held_table_id": str(r.held_table_id) if r.held_table_id else None,
            **extra,
        },
        entity_refs={"reservation_id": str(r.id)},
        entity_key=f"reservation:{r.id}",
        actor=actor,
    )


def _set_status(r: Reservation, status: str) -> None:
    r.status = status
    r.status_at = clock.now()
    r.version += 1


# ---------- 创建 ----------


async def _new(
    session: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    start: datetime,
    end: datetime,
    party_size: int,
    wish: list[str],
    held_table_id: uuid.UUID | None,
    note: str | None,
    status: str,
    deposit_fen: int,
    created_by: uuid.UUID | None,
) -> Reservation:
    now = clock.now()
    r = Reservation(
        id=new_id(),
        store_id=current_store_id(),
        user_id=user_id,
        start_at=start,
        end_at=end,
        party_size=party_size,
        wish_title_ids=wish,
        held_table_id=held_table_id,
        note=note or None,
        status=status,
        deposit_fen=deposit_fen,
        status_at=now,
        created_by=created_by,
        created_at=now,
        version=1,
    )
    session.add(r)
    await session.flush()
    return r


async def create(session: AsyncSession, data: ReservationIn, *, actor: Principal) -> ReservationOut:
    """顾客为自己创建预约。押金 > 0 时先待支付。"""
    assert actor.user_id is not None
    await iam.require_user(session, actor.user_id)
    s = await get_settings(session)
    start, end = await _check_time(session, s, data.start_at, data.minutes)
    _check_party(s, data.party_size)
    wish = await _check_wish(session, data.wish_title_ids)
    await _check_user(session, actor.user_id, s)
    r = await _new(
        session,
        user_id=actor.user_id,
        start=start,
        end=end,
        party_size=data.party_size,
        wish=wish,
        held_table_id=None,
        note=None,
        status=PENDING if s.deposit_fen > 0 else CONFIRMED,
        deposit_fen=s.deposit_fen,
        created_by=None,
    )
    await _publish(session, r, "RESERVATION_CREATED", actor, deposit_fen=r.deposit_fen)
    if s.deposit_fen > 0:
        dep = await txn.create_deposit_order(
            session,
            reservation_id=r.id,
            amount_fen=s.deposit_fen,
            user_id=actor.user_id,
            actor=actor,
        )
        r.deposit_order_id = dep.order_id
        await session.flush()
    else:
        await _publish(session, r, "RESERVATION_CONFIRMED", actor)
    return await one_out(session, r)


async def staff_create(
    session: AsyncSession, data: StaffReservationIn, *, actor: Principal
) -> ReservationOut:
    """店员代建（电话预定）：直接确认、不收押金，可指定桌位、关联顾客。"""
    s = await get_settings(session)
    start, end = await _check_time(session, s, data.start_at, data.minutes)
    _check_party(s, data.party_size)
    wish = await _check_wish(session, data.wish_title_ids)
    user_id = None
    if data.identity_code:
        user_id = (await iam.identify_by_code(session, data.identity_code)).id
        await _check_user(session, user_id, None)
    if data.held_table_id:
        await _check_table(session, data.held_table_id, start, end)
    r = await _new(
        session,
        user_id=user_id,
        start=start,
        end=end,
        party_size=data.party_size,
        wish=wish,
        held_table_id=data.held_table_id,
        note=data.note,
        status=CONFIRMED,
        deposit_fen=0,
        created_by=actor.staff_id,
    )
    await _publish(session, r, "RESERVATION_CREATED", actor, deposit_fen=0)
    await _publish(session, r, "RESERVATION_CONFIRMED", actor)
    await audit.record(
        session,
        actor=actor,
        action="rsv.create",
        target_type="reservation",
        target_id=r.id,
        after=_audit_view(r),
    )
    return await one_out(session, r)


def _audit_view(r: Reservation) -> dict[str, object]:
    return {
        "start_at": r.start_at.isoformat(),
        "end_at": r.end_at.isoformat(),
        "party_size": r.party_size,
        "held_table_id": str(r.held_table_id) if r.held_table_id else None,
        "status": r.status,
    }


# ---------- 修改 ----------


def _can_touch(r: Reservation, actor: Principal) -> bool:
    """本人或有 rsv.manage 的店员。"""
    staff = actor.is_staff and actor.has(MANAGE)
    return staff or (r.user_id is not None and r.user_id == actor.user_id)


async def update(
    session: AsyncSession, rid: uuid.UUID, data: ReservationUpdate, *, actor: Principal
) -> ReservationOut:
    r = await _load(session, rid, lock=True)
    staff = actor.is_staff and actor.has(MANAGE)
    if not _can_touch(r, actor):
        raise Forbidden("RSV_NOT_OWNER", "只能修改自己的预约")
    if not staff and (data.held_table_id or data.clear_table or data.note is not None):
        raise Forbidden("RSV_STAFF_ONLY_FIELD", "桌位和备注只有店员能修改")
    if r.version != data.version:
        raise Conflict("CORE_VERSION_CONFLICT", "预约已被修改，请刷新后再试")
    if r.status not in ACTIVE:
        raise Conflict("RSV_NOT_EDITABLE", "这条预约已结束，不能修改")
    s = await get_settings(session)
    before = _audit_view(r)
    start, end = r.start_at, r.end_at
    if data.start_at is not None or data.minutes is not None:
        minutes = data.minutes or int((r.end_at - r.start_at).total_seconds() // 60)
        start, end = await _check_time(session, s, data.start_at or r.start_at, minutes)
    if data.party_size is not None:
        _check_party(s, data.party_size)
        r.party_size = data.party_size
    if data.wish_title_ids is not None:
        r.wish_title_ids = await _check_wish(session, data.wish_title_ids)
    table = r.held_table_id
    if data.clear_table:
        table = None
    elif data.held_table_id is not None:
        table = data.held_table_id
    if table is not None and (table != r.held_table_id or (start, end) != (r.start_at, r.end_at)):
        await _check_table(session, table, start, end, exclude=r.id)
    r.start_at, r.end_at, r.held_table_id = start, end, table
    if data.note is not None:
        r.note = data.note or None
    r.version += 1
    await session.flush()
    if staff:
        await audit.record(
            session,
            actor=actor,
            action="rsv.update",
            target_type="reservation",
            target_id=r.id,
            before=before,
            after=_audit_view(r),
        )
    return await one_out(session, r)


# ---------- 取消、确认、到店、爽约 ----------


async def cancel(
    session: AsyncSession, rid: uuid.UUID, data: CancelIn, *, actor: Principal
) -> ReservationOut:
    """取消（S7a spec §4.4）。押金：未付作废；已付按取消方和提前量退还或没收。"""
    r = await _load(session, rid, lock=True)
    if not _can_touch(r, actor):
        raise Forbidden("RSV_NOT_OWNER", "只能取消自己的预约")
    if r.status not in ACTIVE:
        raise Conflict("RSV_NOT_CANCELLABLE", "这条预约已结束，不能取消")
    own = r.user_id is not None and r.user_id == actor.user_id
    by = BY_USER if own else BY_STAFF
    if by == BY_STAFF and not data.reason:
        raise AppError("RSV_REASON_REQUIRED", "店员取消要填写原因")
    reason = data.reason or "顾客取消"
    refund = True
    if r.deposit_order_id:
        if await txn.void_unpaid_deposit(
            session, r.deposit_order_id, reason="预约取消", actor=SYSTEM
        ):
            refund = False  # 未付，已作废
        elif by == BY_USER:
            s = await get_settings(session)
            refund = clock.now() <= r.start_at - timedelta(hours=s.deposit_refund_hours)
    before = r.status
    _set_status(r, CANCELLED)
    r.cancel_reason, r.cancelled_by = reason, by
    await session.flush()
    if r.deposit_order_id:
        if refund:
            await txn.refund_deposit(
                session, r.deposit_order_id, reason="预约取消，退还押金", actor=SYSTEM
            )
        else:
            await txn.forfeit_deposit(
                session, r.deposit_order_id, reason="临近开始取消", actor=SYSTEM
            )
    await _publish(session, r, "RESERVATION_CANCELLED", actor, by=by, from_status=before)
    if by == BY_STAFF:
        await audit.record(
            session,
            actor=actor,
            action="rsv.cancel",
            target_type="reservation",
            target_id=r.id,
            reason=reason,
            before={"status": before},
            after={"status": CANCELLED},
        )
    return await one_out(session, r)


async def on_deposit_paid(session: AsyncSession, rid: uuid.UUID) -> None:
    """押金付清：待支付 → 确认；预约已结束（取消、过期）→ 自动全额退还。"""
    r = await _load(session, rid, lock=True)
    if r.status == PENDING:
        _set_status(r, CONFIRMED)
        await session.flush()
        await _publish(session, r, "RESERVATION_CONFIRMED", SYSTEM)
    elif r.status == CANCELLED and r.deposit_order_id:
        await txn.refund_deposit(
            session, r.deposit_order_id, reason="预约已取消，退还押金", actor=SYSTEM
        )


async def on_arrived(session: AsyncSession, rid: uuid.UUID) -> None:
    """到店后押金原路退回（默认规则，见 open-questions）。"""
    r = await _load(session, rid)
    if r.deposit_order_id:
        await txn.refund_deposit(
            session, r.deposit_order_id, reason="已到店，退还押金", actor=SYSTEM
        )


async def sweep(session: AsyncSession) -> int:
    """定时任务：爽约、押金过期。返回处理条数。"""
    s = await get_settings(session)
    now = clock.now()
    n = 0
    late = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.status == CONFIRMED,
            Reservation.start_at <= now - timedelta(minutes=s.no_show_minutes),
        )
        .with_for_update(skip_locked=True)
    )
    for r in list(late):
        _set_status(r, NO_SHOW)
        await session.flush()
        if r.deposit_order_id:
            await txn.forfeit_deposit(session, r.deposit_order_id, reason="爽约", actor=SYSTEM)
        await _publish(session, r, "RESERVATION_NO_SHOW", SYSTEM)
        n += 1
    pending = await session.scalars(
        select(Reservation)
        .where(
            Reservation.store_id == current_store_id(),
            Reservation.status == PENDING,
            Reservation.deposit_order_id.is_not(None),
        )
        .with_for_update(skip_locked=True)
    )
    for r in list(pending):
        assert r.deposit_order_id is not None
        dep = await txn.deposit_state(session, r.deposit_order_id)
        stale = dep.expired or r.start_at <= now
        if dep.status == "VOIDED" or (stale and not dep.payment_in_progress):
            if dep.status == "QUOTED":
                await txn.void_unpaid_deposit(
                    session, r.deposit_order_id, reason="押金未支付", actor=SYSTEM
                )
            _set_status(r, CANCELLED)
            r.cancel_reason, r.cancelled_by = "押金未支付", BY_SYSTEM
            await session.flush()
            await _publish(
                session, r, "RESERVATION_CANCELLED", SYSTEM, by=BY_SYSTEM, from_status=PENDING
            )
            n += 1
    return n


async def has_active(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """有待付押金或待到店的预约（注销前检查，S39）。"""
    stmt = select(Reservation.id).where(
        Reservation.user_id == user_id, Reservation.status.in_(ACTIVE)
    )
    return bool(await session.scalar(stmt.limit(1)))
