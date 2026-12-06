"""OPS 的路由（/api/v1/ops）。写接口都要幂等键（api-conventions §4）。"""

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission, require_staff
from app.core.db import DbSession
from app.ops.schemas import (
    AssignIn,
    CheckIn,
    ChecklistTemplateIn,
    ChecklistTemplateOut,
    ChecklistToday,
    CompleteIn,
    CustomerTicketIn,
    CustomerTicketResult,
    ExceptionOut,
    HandoverIn,
    HandoverOut,
    HandoverSummary,
    MyTicketOut,
    OpsSettings,
    ReasonIn,
    RegistrationIn,
    RegistrationOut,
    RegistrationSummary,
    ServiceTicketOut,
    StaffTicketIn,
    WantIn,
    WantOut,
    WorkReport,
)
from app.ops.service import (
    checklists,
    exceptions,
    handovers,
    registrations,
    settings,
    tickets,
    work,
)
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/ops", tags=["ops"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Handler = Annotated[Principal, require_permission("ops.ticket.handle")]
Assigner = Annotated[Principal, require_permission("ops.ticket.assign")]
ExcHandler = Annotated[Principal, require_permission("ops.exception.handle")]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]
Staff = Annotated[Principal, require_staff()]
Runner = Annotated[Principal, require_permission("ops.checklist.run")]
TemplateAdmin = Annotated[Principal, require_permission("ops.checklist.template")]
Registrar = Annotated[Principal, require_permission("ops.register")]
Reporter = Annotated[Principal, require_permission("dat.report.view")]
StaffAdmin = Annotated[Principal, require_permission("iam.staff.manage")]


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
):
    router.add_api_route(
        f"/tickets/{{ticket_id}}/{_name}",
        _action(_name, _fn),
        methods=["POST"],
        response_model=ServiceTicketOut,
    )


@router.post("/tickets/{ticket_id}/complete", response_model=ServiceTicketOut)
async def complete(
    ticket_id: uuid.UUID,
    session: DbSession,
    principal: Handler,
    key: IdemKey,
    body: CompleteIn | None = None,
) -> JSONResponse:
    """完成工单；教学、规则讲解可带桌游和人数（S8b）。"""
    return await _idem(
        session,
        f"complete:{ticket_id}",
        principal,
        key,
        body.model_dump(mode="json") if body else {},
        lambda: tickets.complete(session, ticket_id, body, actor=principal),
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


# ---------- S8b 检查清单 ----------


@router.get("/checklists/today")
async def checklists_today(session: DbSession, _: Runner) -> list[ChecklistToday]:
    return await checklists.today(session)


@router.post("/checklists/{template_id}/items/{key}", response_model=ChecklistToday)
async def check_item(
    template_id: uuid.UUID,
    key: str,
    body: CheckIn,
    session: DbSession,
    principal: Runner,
    idem: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"check:{template_id}:{key}",
        principal,
        idem,
        body.model_dump(mode="json"),
        lambda: checklists.check(session, template_id, key, body, actor=principal),
    )


@router.get("/checklist-templates")
async def list_templates(session: DbSession, _: TemplateAdmin) -> list[ChecklistTemplateOut]:
    return await checklists.list_templates(session)


@router.post("/checklist-templates", status_code=201, response_model=ChecklistTemplateOut)
async def create_template(
    body: ChecklistTemplateIn, session: DbSession, principal: TemplateAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "template",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: checklists.create_template(session, body, actor=principal),
        status=201,
    )


@router.put("/checklist-templates/{template_id}", response_model=ChecklistTemplateOut)
async def update_template(
    template_id: uuid.UUID,
    body: ChecklistTemplateIn,
    session: DbSession,
    principal: TemplateAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        f"template:{template_id}",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: checklists.update_template(session, template_id, body, actor=principal),
    )


# ---------- S8b 交接班 ----------


@router.get("/handovers/preview")
async def handover_preview(session: DbSession, _: Runner) -> HandoverSummary:
    return await handovers.preview(session)


@router.get("/handovers")
async def list_handovers(session: DbSession, principal: Runner) -> list[HandoverOut]:
    return await handovers.list_handovers(session, viewer=principal)


@router.post("/handovers", status_code=201, response_model=HandoverOut)
async def create_handover(
    body: HandoverIn, session: DbSession, principal: Runner, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "handover",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: handovers.create(session, body, actor=principal),
        status=201,
    )


@router.post("/handovers/{handover_id}/acknowledge", response_model=HandoverOut)
async def acknowledge_handover(
    handover_id: uuid.UUID, session: DbSession, principal: Runner, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"handover-ack:{handover_id}",
        principal,
        key,
        {},
        lambda: handovers.acknowledge(session, handover_id, actor=principal),
    )


@router.post("/handovers/{handover_id}/cancel", response_model=HandoverOut)
async def cancel_handover(
    handover_id: uuid.UUID, session: DbSession, principal: Runner, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        f"handover-cancel:{handover_id}",
        principal,
        key,
        {},
        lambda: handovers.cancel(session, handover_id, actor=principal),
    )


# ---------- S8b 登记 ----------


@router.get("/registrations")
async def list_registrations(
    session: DbSession, principal: Registrar, day: date | None = None
) -> list[RegistrationOut]:
    return await registrations.list_day(session, day, viewer=principal)


@router.post("/registrations", status_code=201, response_model=RegistrationOut)
async def create_registration(
    body: RegistrationIn, session: DbSession, principal: Registrar, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "registration",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: registrations.create(session, body, actor=principal),
        status=201,
    )


@router.delete("/registrations/{kind}/{registration_id}", status_code=204)
async def delete_registration(
    kind: Literal["UNMET", "CHURN"],
    registration_id: uuid.UUID,
    session: DbSession,
    principal: Registrar,
) -> None:
    await registrations.remove(session, kind, registration_id, actor=principal)


@router.get("/registrations/summary")
async def registration_summary(
    session: DbSession, principal: Reporter, start: date, end: date
) -> RegistrationSummary:
    return await registrations.summary(session, start, end, viewer=principal)


@router.post("/me/wants", response_model=WantOut)
async def want(
    body: WantIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """顾客在桌游详情点"想玩"（没有在架库存时记一条未满足需求）。"""
    return await _idem(
        session,
        "want",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: registrations.want(session, body, actor=principal),
    )


# ---------- S8b 工作记录 ----------


@router.get("/me/work")
async def my_work(session: DbSession, principal: Staff, start: date, end: date) -> WorkReport:
    return await work.report(session, start, end, staff_id=principal.staff_id)


@router.get("/work")
async def all_work(session: DbSession, _: StaffAdmin, start: date, end: date) -> WorkReport:
    return await work.report(session, start, end)
