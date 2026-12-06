"""OPS 的路由（/api/v1/ops）。写接口都要幂等键（api-conventions §4）。"""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission, require_staff
from app.core.db import DbSession
from app.ops.schemas import (
    AssignIn,
    CustomerTicketIn,
    CustomerTicketResult,
    ExceptionOut,
    MyTicketOut,
    OpsSettings,
    ReasonIn,
    ServiceTicketOut,
    StaffTicketIn,
)
from app.ops.service import exceptions, settings, tickets
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/ops", tags=["ops"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Handler = Annotated[Principal, require_permission("ops.ticket.handle")]
Assigner = Annotated[Principal, require_permission("ops.ticket.assign")]
ExcHandler = Annotated[Principal, require_permission("ops.exception.handle")]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]
Staff = Annotated[Principal, require_staff()]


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
        session, scope=f"ops.{name}:{principal.actor_id}", key=key, body=body, fn=do
    )


# ---------- 设置 ----------


@router.get("/settings")
async def get_settings(session: DbSession, _: Staff) -> OpsSettings:
    return await settings.get_settings(session)


@router.put("/settings", response_model=OpsSettings)
async def put_settings(
    body: OpsSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: settings.put_settings(session, body, actor=principal),
    )


# ---------- 顾客 ----------


@router.post("/me/tickets", response_model=CustomerTicketResult)
async def customer_call(
    body: CustomerTicketIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "call",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: tickets.customer_call(session, body, actor=principal),
    )


@router.get("/me/tickets")
async def my_tickets(session: DbSession, principal: CurrentPrincipal) -> list[MyTicketOut]:
    assert principal.user_id is not None
    return await tickets.my_tickets(session, principal.user_id)


@router.post("/me/tickets/{ticket_id}/cancel", response_model=MyTicketOut)
async def customer_cancel(
    ticket_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"call.cancel:{ticket_id}",
        principal,
        key,
        {},
        lambda: tickets.customer_cancel(session, ticket_id, actor=principal),
    )


# ---------- 店员：工单 ----------


@router.get("/tickets")
async def list_tickets(
    session: DbSession, principal: Handler, view: Literal["open", "mine", "all"] = "open"
) -> list[ServiceTicketOut]:
    return await tickets.list_tickets(session, view, viewer=principal)


@router.post("/tickets", response_model=ServiceTicketOut, status_code=201)
async def staff_create(
    body: StaffTicketIn, session: DbSession, principal: Handler, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: tickets.staff_create(session, body, actor=principal),
        201,
    )


def _action(name: str, fn: Any) -> Any:
    async def endpoint(
        ticket_id: uuid.UUID, session: DbSession, principal: Handler, key: IdemKey
    ) -> JSONResponse:
        return await _idem(
            session,
            f"{name}:{ticket_id}",
            principal,
            key,
            {},
            lambda: fn(session, ticket_id, actor=principal),
        )

    endpoint.__name__ = f"ticket_{name}"
    return endpoint


for _name, _fn in (
    ("claim", tickets.claim),
    ("release", tickets.release),
    ("complete", tickets.complete),
):
    router.add_api_route(
        f"/tickets/{{ticket_id}}/{_name}",
        _action(_name, _fn),
        methods=["POST"],
        response_model=ServiceTicketOut,
    )


@router.post("/tickets/{ticket_id}/cancel", response_model=ServiceTicketOut)
async def cancel(
    ticket_id: uuid.UUID, body: ReasonIn, session: DbSession, principal: Handler, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"cancel:{ticket_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: tickets.cancel(session, ticket_id, body.reason, actor=principal),
    )


@router.post("/tickets/{ticket_id}/assign", response_model=ServiceTicketOut)
async def assign(
    ticket_id: uuid.UUID, body: AssignIn, session: DbSession, principal: Assigner, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"assign:{ticket_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: tickets.assign(session, ticket_id, body.staff_id, actor=principal),
    )


# ---------- 店员：异常 ----------


@router.get("/exceptions")
async def list_exceptions(
    session: DbSession, _: ExcHandler, view: Literal["open", "recent"] = "open"
) -> list[ExceptionOut]:
    return await exceptions.list_exceptions(session, view)


@router.post("/exceptions/{case_id}/dismiss", response_model=ExceptionOut)
async def dismiss(
    case_id: uuid.UUID, body: ReasonIn, session: DbSession, principal: ExcHandler, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"dismiss:{case_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: exceptions.dismiss(session, case_id, body.reason, actor=principal),
    )
