"""RSV 的路由（/api/v1/rsv）。写接口都要幂等键（api-conventions §4）。"""

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission
from app.core.db import DbSession
from app.plt.service import idempotency
from app.rsv.schemas import (
    Arrivals,
    CancelIn,
    PartyIn,
    PartyOut,
    ReservationIn,
    ReservationOut,
    ReservationUpdate,
    RsvSettings,
    StaffReservationIn,
    StaffWaitlistIn,
    WaitlistIn,
    WaitlistOut,
    WaitlistSummary,
)
from app.rsv.service import links, parties, reservations, waitlist
from app.str import service as str_service

router = APIRouter(prefix="/api/v1/rsv", tags=["rsv"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Manager = Annotated[Principal, require_permission("rsv.manage")]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]
Seater = Annotated[Principal, require_permission("ses.seat.add")]


async def _idem(
    session: DbSession,
    name: str,
    principal: Principal,
    key: str,
    body: dict[str, Any],
    fn: Any,
    status: int = 200,
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=f"rsv.{name}:{principal.actor_id}", key=key, body=body, fn=do
    )


# ---------- 设置 ----------


@router.get("/settings")
async def get_settings(session: DbSession, _: CurrentPrincipal) -> RsvSettings:
    return await reservations.get_settings(session)


@router.put("/settings", response_model=RsvSettings)
async def put_settings(
    body: RsvSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: reservations.put_settings(session, body, actor=principal),
    )


# ---------- 顾客 ----------


@router.post("/reservations", response_model=ReservationOut, status_code=201)
async def create(
    body: ReservationIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: reservations.create(session, body, actor=principal),
        201,
    )


@router.get("/me/reservations")
async def mine(session: DbSession, principal: CurrentPrincipal) -> list[ReservationOut]:
    assert principal.user_id is not None
    return await reservations.my_reservations(session, principal.user_id)


@router.patch("/reservations/{reservation_id}", response_model=ReservationOut)
async def update(
    reservation_id: uuid.UUID,
    body: ReservationUpdate,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"update:{reservation_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: reservations.update(session, reservation_id, body, actor=principal),
    )


@router.post("/reservations/{reservation_id}/cancel", response_model=ReservationOut)
async def cancel(
    reservation_id: uuid.UUID,
    body: CancelIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"cancel:{reservation_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: reservations.cancel(session, reservation_id, body, actor=principal),
    )


# ---------- 店员 ----------


@router.post("/staff/reservations", response_model=ReservationOut, status_code=201)
async def staff_create(
    body: StaffReservationIn, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "staff.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: reservations.staff_create(session, body, actor=principal),
        201,
    )


@router.get("/reservations")
async def by_day(session: DbSession, _: Manager, day: date | None = None) -> list[ReservationOut]:
    """某营业日（默认今天）的全部预约。"""
    d = day or await str_service.business_day(session)
    start, end = await str_service.day_bounds(session, d)
    return await reservations.list_by_day(session, start, end)


@router.get("/arrivals")
async def arrivals(session: DbSession, _: Seater) -> Arrivals:
    """今天待到店的预约、今天已成团的拼团（S-02 关联用）。"""
    return Arrivals(
        reservations=await links.arrivals(session), parties=await parties.arrivals(session)
    )


# ---------- 拼团（S7b） ----------


@router.post("/parties", response_model=PartyOut, status_code=201)
async def party_create(
    body: PartyIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "party.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: parties.create(session, body, actor=principal),
        201,
    )


@router.get("/parties")
async def party_lobby(
    session: DbSession,
    principal: CurrentPrincipal,
    day: date | None = None,
    title_id: uuid.UUID | None = None,
    beginner_friendly: bool | None = None,
    has_spots: bool = False,
) -> list[PartyOut]:
    """组局大厅：未来的、未结束的拼团。"""
    return await parties.lobby(
        session,
        viewer=principal.user_id,
        day=day,
        title_id=title_id,
        beginner_friendly=beginner_friendly,
        has_spots=has_spots,
    )


@router.get("/me/parties")
async def my_parties(session: DbSession, principal: CurrentPrincipal) -> list[PartyOut]:
    assert principal.user_id is not None
    return await parties.my_parties(session, principal.user_id)


@router.get("/parties/{party_id}")
async def party_detail(
    party_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> PartyOut:
    return await parties.detail(session, party_id, viewer=principal.user_id)


@router.post("/parties/{party_id}/join", response_model=PartyOut)
async def party_join(
    party_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"party.join:{party_id}",
        principal,
        key,
        {},
        lambda: parties.join(session, party_id, actor=principal),
    )


@router.post("/parties/{party_id}/leave", response_model=PartyOut)
async def party_leave(
    party_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"party.leave:{party_id}",
        principal,
        key,
        {},
        lambda: parties.leave(session, party_id, actor=principal),
    )


@router.post("/parties/{party_id}/cancel", response_model=PartyOut)
async def party_cancel(
    party_id: uuid.UUID,
    body: CancelIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"party.cancel:{party_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: parties.cancel(session, party_id, body, actor=principal),
    )


@router.get("/staff/parties")
async def party_by_day(session: DbSession, _: Manager, day: date | None = None) -> list[PartyOut]:
    """某营业日（默认今天）的全部拼团（含已取消、已到店）。"""
    d = day or await str_service.business_day(session)
    start, end = await str_service.day_bounds(session, d)
    return await parties.list_by_day(session, start, end)


# ---------- 等位（S12a spec §5） ----------


@router.get("/waitlist/summary")
async def waitlist_summary(session: DbSession) -> WaitlistSummary:
    """首页用：只有组数，不需要登录。"""
    return await waitlist.summary(session)


@router.post("/waitlist", response_model=WaitlistOut, status_code=201)
async def waitlist_take(
    body: WaitlistIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "waitlist.take",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: waitlist.take(session, body, actor=principal),
        status=201,
    )


@router.get("/me/waitlist")
async def my_waitlist(session: DbSession, principal: CurrentPrincipal) -> WaitlistOut | None:
    assert principal.user_id is not None
    return await waitlist.mine(session, principal.user_id)


@router.post("/waitlist/{ticket_id}/cancel", response_model=WaitlistOut)
async def waitlist_cancel(
    ticket_id: uuid.UUID,
    body: CancelIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"waitlist.cancel:{ticket_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: waitlist.cancel(session, ticket_id, body, actor=principal),
    )


@router.get("/staff/waitlist")
async def waitlist_queue(session: DbSession, _: Manager) -> list[WaitlistOut]:
    """今天的队列：等待中、已叫号在前，之后是最近结束的。"""
    return await waitlist.today_queue(session)


@router.post("/staff/waitlist", response_model=WaitlistOut, status_code=201)
async def waitlist_staff_take(
    body: StaffWaitlistIn, session: DbSession, principal: Manager, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "waitlist.staff_take",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: waitlist.staff_take(session, body, actor=principal),
        status=201,
    )


def _waitlist_action(action: str, fn: Any) -> Any:
    async def route(
        ticket_id: uuid.UUID, session: DbSession, principal: Manager, key: IdemKey
    ) -> JSONResponse:
        return await _idem(
            session,
            f"waitlist.{action}:{ticket_id}",
            principal,
            key,
            {},
            lambda: fn(session, ticket_id, actor=principal),
        )

    route.__name__ = f"waitlist_{action}"
    return route


for _action, _fn, _doc in (
    ("call", waitlist.call, "叫号 / 再次叫号"),
    ("seat", waitlist.seat, "入座"),
    ("skip", waitlist.skip, "过号（只限已叫号）"),
):
    router.post(f"/waitlist/{{ticket_id}}/{_action}", response_model=WaitlistOut, summary=_doc)(
        _waitlist_action(_action, _fn)
    )
