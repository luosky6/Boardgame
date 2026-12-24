"""服务工单（OPS-01~03，S8a spec §3）：顾客呼叫、店员新建、事件生成；领取、放弃、完成、取消、指派。

- 写操作先锁工单行（FOR UPDATE），并发领取只有一人成功。
- 顾客呼叫同桌同类未完成的只有一条（部分唯一索引兜底，并发冲突时返回已有工单）。
- 归位工单由 GAM 事件生成、完成、取消（hooks.py）。
"""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.logging import mask_text
from app.core.store import current_store_id
from app.gam import service as gam
from app.iam import service as iam
from app.ops.models import (
    CANCELLED,
    DONE,
    IN_PROGRESS,
    OPEN,
    RESHELVE,
    SRC_EVENT,
    SRC_STAFF,
    SRC_USER,
    TICKET_ACTIVE,
    ServiceTicket,
)
from app.ops.schemas import (
    CompleteIn,
    CustomerTicketIn,
    CustomerTicketResult,
    MyTicketOut,
    ServiceTicketOut,
    StaffTicketIn,
)
from app.ops.service.settings import SYSTEM, get_settings
from app.plt.service import audit, events
from app.ses import service as ses
from app.str import service as str_service

ASSIGN = "ops.ticket.assign"


# ---------- 读取与展示 ----------


async def _load(session: AsyncSession, tid: uuid.UUID, *, lock: bool = False) -> ServiceTicket:
    stmt = select(ServiceTicket).where(
        ServiceTicket.id == tid, ServiceTicket.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound("OPS_TICKET_NOT_FOUND", "工单不存在")
    return row


async def _table_codes(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {t.id: t.code for t in await str_service.list_tables(session)}


async def outs(
    session: AsyncSession, rows: list[ServiceTicket], *, viewer: Principal | None = None
) -> list[ServiceTicketOut]:
    if not rows:
        return []
    prio = (await get_settings(session)).ticket_priority
    tables = await _table_codes(session)
    copies = await gam.copy_labels(session, [r.copy_id for r in rows if r.copy_id])
    names = await iam.staff_names(
        session, list({r.assignee_staff_id for r in rows if r.assignee_staff_id})
    )
    me = viewer.staff_id if viewer else None
    return [
        ServiceTicketOut(
            id=r.id,
            type=r.type,  # type: ignore[arg-type]
            status=r.status,  # type: ignore[arg-type]
            source=r.source,  # type: ignore[arg-type]
            priority=prio.get(r.type, 5),  # type: ignore[call-overload]
            table_id=r.table_id,
            table_code=tables.get(r.table_id) if r.table_id else None,
            copy_id=r.copy_id,
            copy_label=copies.get(r.copy_id) if r.copy_id else None,
            note=r.note,
            assignee_staff_id=r.assignee_staff_id,
            assignee_name=names.get(r.assignee_staff_id) if r.assignee_staff_id else None,
            mine=me is not None and r.assignee_staff_id == me,
            created_at=r.created_at,
            claimed_at=r.claimed_at,
            done_at=r.done_at,
            cancelled_at=r.cancelled_at,
            cancel_reason=r.cancel_reason,
            teach_title_id=r.teach_title_id,
            teach_players=r.teach_players,
            version=r.version,
        )
        for r in rows
    ]


async def one_out(session: AsyncSession, r: ServiceTicket, viewer: Principal) -> ServiceTicketOut:
    return (await outs(session, [r], viewer=viewer))[0]


async def list_tickets(
    session: AsyncSession, view: str, *, viewer: Principal
) -> list[ServiceTicketOut]:
    """open：待领取（优先级 → 先到先得）；mine：我负责的处理中；all：今天营业日内创建的。"""
    stmt = select(ServiceTicket).where(ServiceTicket.store_id == current_store_id())
    if view == "open":
        stmt = stmt.where(ServiceTicket.status == OPEN)
    elif view == "mine":
        stmt = stmt.where(
            ServiceTicket.status == IN_PROGRESS,
            ServiceTicket.assignee_staff_id == viewer.staff_id,
        )
    else:
        day = await str_service.business_day(session)
        start, end = await str_service.day_bounds(session, day)
        stmt = stmt.where(ServiceTicket.created_at >= start, ServiceTicket.created_at < end)
    rows = list(await session.scalars(stmt.order_by(ServiceTicket.created_at, ServiceTicket.id)))
    out = await outs(session, rows, viewer=viewer)
    if view == "open":
        out.sort(key=lambda t: (t.priority, t.created_at))
    elif view == "all":
        out.reverse()
    return out


async def _my_out(session: AsyncSession, r: ServiceTicket) -> MyTicketOut:
    tables = await _table_codes(session)
    return MyTicketOut(
        id=r.id,
        type=r.type,  # type: ignore[arg-type]
        status=r.status,  # type: ignore[arg-type]
        table_code=tables.get(r.table_id) if r.table_id else None,
        created_at=r.created_at,
    )


async def my_tickets(session: AsyncSession, user_id: uuid.UUID) -> list[MyTicketOut]:
    """顾客：本人发起的未完成工单（最近 1 天）。"""
    rows = await session.scalars(
        select(ServiceTicket)
        .where(
            ServiceTicket.store_id == current_store_id(),
            ServiceTicket.requested_by_user_id == user_id,
            ServiceTicket.status.in_(TICKET_ACTIVE),
            ServiceTicket.created_at >= clock.now() - timedelta(days=1),
        )
        .order_by(ServiceTicket.created_at)
    )
    return [await _my_out(session, r) for r in rows]


# ---------- 事件 ----------


async def publish(
    session: AsyncSession, r: ServiceTicket, type_: str, actor: Principal, **extra: object
) -> None:
    tables = await _table_codes(session) if r.table_id else {}
    await events.publish(
        session,
        type_,
        {
            "ticket_id": str(r.id),
            "type": r.type,
            "source": r.source,
            "table_id": str(r.table_id) if r.table_id else None,
            "table_code": tables.get(r.table_id) if r.table_id else None,
            "copy_id": str(r.copy_id) if r.copy_id else None,
            "assignee_staff_id": str(r.assignee_staff_id) if r.assignee_staff_id else None,
            **extra,
        },
        entity_refs={"ticket_id": str(r.id)},
        entity_key=f"ticket:{r.id}",
        actor=actor,
    )


def _new(
    *,
    type_: str,
    source: str,
    table_id: uuid.UUID | None = None,
    table_session_id: uuid.UUID | None = None,
    copy_id: uuid.UUID | None = None,
    note: str | None = None,
    user_id: uuid.UUID | None = None,
    staff_id: uuid.UUID | None = None,
) -> ServiceTicket:
    now = clock.now()
    return ServiceTicket(
        id=new_id(),
        store_id=current_store_id(),
        type=type_,
        status=OPEN,
        source=source,
        table_id=table_id,
        table_session_id=table_session_id,
        copy_id=copy_id,
        note=note or None,
        requested_by_user_id=user_id,
        created_by_staff_id=staff_id,
        created_at=now,
        status_at=now,
        version=1,
    )


def _set_status(r: ServiceTicket, status: str) -> None:
    now = clock.now()
    r.status = status
    r.status_at = now
    r.version += 1
    if status == IN_PROGRESS:
        r.claimed_at = now
    elif status == DONE:
        r.done_at = now
    elif status == CANCELLED:
        r.cancelled_at = now


# ---------- 发起 ----------


async def _active_user_ticket(
    session: AsyncSession, table_id: uuid.UUID, type_: str
) -> ServiceTicket | None:
    """锁住再判断：正好被店员完成的不算，顾客可以重新发起。"""
    return (
        await session.execute(
            select(ServiceTicket)
            .where(
                ServiceTicket.table_id == table_id,
                ServiceTicket.type == type_,
                ServiceTicket.source == SRC_USER,
                ServiceTicket.status.in_(TICKET_ACTIVE),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()


async def _again(
    session: AsyncSession, r: ServiceTicket, note: str | None, actor: Principal
) -> CustomerTicketResult:
    """同桌又叫了一次：还是原来那条；学到别的地方了就换成新的备注，不重复通知。"""
    if note and note != r.note:
        r.note = note
        r.version += 1
        await publish(session, r, "TICKET_NOTED", actor)
    return CustomerTicketResult(ticket=await _my_out(session, r), existing=True)


async def customer_call(
    session: AsyncSession, data: CustomerTicketIn, *, actor: Principal
) -> CustomerTicketResult:
    """顾客呼叫：只有在桌（绑定了计费中玩家）的顾客；同桌同类未完成的只有一条。"""
    assert actor.user_id is not None
    seat = await ses.get_active_seat(session, actor.user_id)
    if seat is None:
        raise Conflict("OPS_NOT_SEATED", "入桌后才能呼叫服务")
    note = mask_text(data.note) if data.note else None  # 备注由顾客端带来，手机号等不留
    existing = await _active_user_ticket(session, seat.table_id, data.type)
    if existing is not None:
        return await _again(session, existing, note, actor)
    r = _new(
        type_=data.type,
        source=SRC_USER,
        table_id=seat.table_id,
        user_id=actor.user_id,
        note=note,
    )
    try:
        async with session.begin_nested():
            session.add(r)
            await session.flush()
    except IntegrityError:
        # 同桌另一位顾客同时呼叫了同一类型
        existing = await _active_user_ticket(session, seat.table_id, data.type)
        if existing is None:  # 又正好被处理完
            raise Conflict("OPS_TICKET_STATE", "请再试一次") from None
        return await _again(session, existing, note, actor)
    await publish(session, r, "TICKET_CREATED", actor)
    return CustomerTicketResult(ticket=await _my_out(session, r), existing=False)


async def customer_cancel(
    session: AsyncSession, tid: uuid.UUID, *, actor: Principal
) -> MyTicketOut:
    r = await _load(session, tid, lock=True)
    if r.requested_by_user_id is None or r.requested_by_user_id != actor.user_id:
        raise Forbidden("OPS_NOT_OWNER", "只能撤回自己发起的呼叫")
    if r.status != OPEN:
        raise Conflict("OPS_TICKET_STATE", "店员已在处理，不能撤回")
    _set_status(r, CANCELLED)
    r.cancel_reason = "顾客撤回"
    await session.flush()
    await publish(session, r, "TICKET_CANCELLED", actor, reason="顾客撤回")
    return await _my_out(session, r)


async def staff_create(
    session: AsyncSession, data: StaffTicketIn, *, actor: Principal
) -> ServiceTicketOut:
    if data.table_id is not None:
        await str_service.get_table(session, data.table_id)
    r = _new(
        type_=data.type,
        source=SRC_STAFF,
        table_id=data.table_id,
        copy_id=data.copy_id,
        note=data.note,
        staff_id=actor.staff_id,
    )
    session.add(r)
    await session.flush()
    await publish(session, r, "TICKET_CREATED", actor)
    return await one_out(session, r, actor)


# ---------- 处理 ----------


async def claim(session: AsyncSession, tid: uuid.UUID, *, actor: Principal) -> ServiceTicketOut:
    r = await _load(session, tid, lock=True)
    if r.status != OPEN:
        raise Conflict("OPS_TICKET_TAKEN", "工单已被领取或已结束")
    r.assignee_staff_id = actor.staff_id
    _set_status(r, IN_PROGRESS)
    await session.flush()
    await publish(session, r, "TICKET_CLAIMED", actor, by="CLAIM")
    return await one_out(session, r, actor)


async def assign(
    session: AsyncSession, tid: uuid.UUID, staff_id: uuid.UUID, *, actor: Principal
) -> ServiceTicketOut:
    r = await _load(session, tid, lock=True)
    if r.status not in TICKET_ACTIVE:
        raise Conflict("OPS_TICKET_STATE", "工单已结束，不能指派")
    names = await iam.staff_names(session, [staff_id])
    if staff_id not in names:
        raise NotFound("OPS_STAFF_NOT_FOUND", "店员不存在")
    before = r.assignee_staff_id
    r.assignee_staff_id = staff_id
    if r.status == OPEN:
        _set_status(r, IN_PROGRESS)
    else:
        r.version += 1
    await session.flush()
    await publish(session, r, "TICKET_CLAIMED", actor, by="ASSIGN")
    await audit.record(
        session,
        actor=actor,
        action="ops.ticket.assign",
        target_type="ticket",
        target_id=r.id,
        before={"assignee_staff_id": str(before) if before else None},
        after={"assignee_staff_id": str(staff_id)},
    )
    return await one_out(session, r, actor)


def _check_owner(r: ServiceTicket, actor: Principal, what: str) -> None:
    if r.assignee_staff_id != actor.staff_id and not actor.has(ASSIGN):
        raise Forbidden("OPS_NOT_ASSIGNEE", f"只有负责人能{what}这个工单")


async def release(session: AsyncSession, tid: uuid.UUID, *, actor: Principal) -> ServiceTicketOut:
    r = await _load(session, tid, lock=True)
    if r.status != IN_PROGRESS:
        raise Conflict("OPS_TICKET_STATE", "工单不在处理中")
    _check_owner(r, actor, "放弃")
    r.assignee_staff_id = None
    _set_status(r, OPEN)
    r.claimed_at = None
    await session.flush()
    await publish(session, r, "TICKET_RELEASED", actor)
    return await one_out(session, r, actor)


TEACH_TYPES = ("TEACH", "RULES")


async def complete(
    session: AsyncSession,
    tid: uuid.UUID,
    data: CompleteIn | None = None,
    *,
    actor: Principal,
) -> ServiceTicketOut:
    r = await _load(session, tid, lock=True)
    if r.status != IN_PROGRESS:
        raise Conflict("OPS_TICKET_STATE", "请先领取工单")
    _check_owner(r, actor, "完成")
    if r.type == RESHELVE:
        raise Conflict("OPS_RESHELVE_AUTO", "归位工单在库存归位时自动完成，请到桌游页归位")
    if data and (data.title_id or data.players):
        # S8b：教学记录（不收费，只记工作量）
        if r.type not in TEACH_TYPES:
            raise Conflict("OPS_NOT_TEACHING", "只有教学、规则讲解工单记录桌游和人数")
        if data.title_id and not await gam.title_names(session, [data.title_id], listed_only=True):
            raise NotFound("GAM_TITLE_NOT_FOUND", "作品不存在")
        r.teach_title_id = data.title_id
        r.teach_players = data.players
    _set_status(r, DONE)
    await session.flush()
    await publish(session, r, "TICKET_COMPLETED", actor)
    return await one_out(session, r, actor)


async def cancel(
    session: AsyncSession, tid: uuid.UUID, reason: str, *, actor: Principal
) -> ServiceTicketOut:
    r = await _load(session, tid, lock=True)
    if r.status not in TICKET_ACTIVE:
        raise Conflict("OPS_TICKET_STATE", "工单已结束")
    if r.status == IN_PROGRESS:
        _check_owner(r, actor, "取消")
    if r.type == RESHELVE:
        raise Conflict("OPS_RESHELVE_AUTO", "归位工单在库存归位或被拿走时自动结束")
    _set_status(r, CANCELLED)
    r.cancel_reason = reason
    await session.flush()
    await publish(session, r, "TICKET_CANCELLED", actor, reason=reason)
    return await one_out(session, r, actor)


# ---------- 事件生成（归位工单） ----------


async def _reshelve_ticket(
    session: AsyncSession, copy_id: uuid.UUID, *, lock: bool = True
) -> ServiceTicket | None:
    stmt = select(ServiceTicket).where(
        ServiceTicket.copy_id == copy_id,
        ServiceTicket.type == RESHELVE,
        ServiceTicket.status.in_(TICKET_ACTIVE),
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


async def on_to_reshelve(session: AsyncSession, copy_id: uuid.UUID, table_id: uuid.UUID) -> None:
    if await _reshelve_ticket(session, copy_id) is not None:
        return
    r = _new(type_=RESHELVE, source=SRC_EVENT, table_id=table_id, copy_id=copy_id)
    session.add(r)
    await session.flush()
    await publish(session, r, "TICKET_CREATED", SYSTEM)


async def on_reshelved(session: AsyncSession, copy_id: uuid.UUID) -> None:
    r = await _reshelve_ticket(session, copy_id)
    if r is None:
        return
    _set_status(r, DONE)
    await session.flush()
    await publish(session, r, "TICKET_COMPLETED", SYSTEM, auto=True)


async def on_placed(session: AsyncSession, copy_id: uuid.UUID) -> None:
    r = await _reshelve_ticket(session, copy_id)
    if r is None:
        return
    _set_status(r, CANCELLED)
    r.cancel_reason = "库存已被拿到别的桌"
    await session.flush()
    await publish(session, r, "TICKET_CANCELLED", SYSTEM, reason=r.cancel_reason, auto=True)
