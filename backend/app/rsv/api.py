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
    CancelIn,
    ReservationIn,
    ReservationOut,
    ReservationUpdate,
    RsvSettings,
    StaffReservationIn,
)
from app.rsv.service import links, reservations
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
async def arrivals(session: DbSession, _: Seater) -> list[ReservationOut]:
    """今天待到店的预约（S-02 关联用）。"""
    return await links.arrivals(session)
