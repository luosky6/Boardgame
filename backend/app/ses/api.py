"""SES 的路由（/api/v1/ses）。写接口都要幂等键（api-conventions §4）。"""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, OptionalPrincipal, Principal, require_permission
from app.core.auth import require_staff as staff_dep
from app.core.db import DbSession
from app.plt.service import idempotency
from app.ses import service
from app.ses.schemas import (
    BindIn,
    BoardOut,
    CheckoutBrief,
    CheckoutIn,
    CheckoutOut,
    CloseSeatsIn,
    CorrectStartIn,
    CustomerBindIn,
    MoveIn,
    MoveOut,
    MySeatOut,
    NoteIn,
    ProductOrderIn,
    RegisterIn,
    RemoveIn,
    SessionOut,
    SwapIn,
    TableEntryOut,
    UnbindIn,
)
from app.txn import service as txn

router = APIRouter(prefix="/api/v1/ses", tags=["ses"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Staff = Annotated[Principal, staff_dep()]
Adder = Annotated[Principal, require_permission("ses.seat.add")]
Binder = Annotated[Principal, require_permission("ses.seat.bind")]
Remover = Annotated[Principal, require_permission("ses.seat.remove")]
Corrector = Annotated[Principal, require_permission("ses.seat.correct_start")]
Mover = Annotated[Principal, require_permission("ses.seats.move")]
Cashier = Annotated[Principal, require_permission("ses.checkout.assist")]
DebtTaker = Annotated[Principal, require_permission("ses.checkout.debt")]
WriterOff = Annotated[Principal, require_permission("ses.checkout.write_off")]


def _scope(name: str, p: Principal) -> str:
    return f"ses.{name}:{p.actor_id}"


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
        if isinstance(out, list):
            return status, [o.model_dump(mode="json") for o in out]
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope(name, principal), key=key, body=body, fn=do
    )


# ---------- 顾客 ----------


@router.get("/tables/{token}", responses={410: {"description": "标签已更换失效"}})
async def table_entry(
    token: str, session: DbSession, principal: OptionalPrincipal
) -> TableEntryOut:
    """C-05：扫桌位码打开的页面。只打开页面，不触发任何操作（硬性规则 7）。"""
    return await service.table_entry(session, token, principal=principal)


@router.post("/tables/{token}/bind", response_model=MySeatOut)
async def bind_self(
    token: str,
    body: CustomerBindIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    """顾客按访客编号选择"就是我"，绑定自己的计时。"""
    return await _idem(
        session,
        "bind_self",
        principal,
        key,
        {"token": token, **body.model_dump(mode="json")},
        lambda: service.bind_by_customer(session, token, body, principal=principal),
    )


@router.get("/me/current")
async def my_current(session: DbSession, principal: CurrentPrincipal) -> MySeatOut | None:
    """我正在计时的玩家（只含本人）。"""
    return await service.my_current(session, principal=principal)


@router.get("/me/charges")
async def my_charges(session: DbSession, principal: CurrentPrincipal) -> list[txn.ChargeOut]:
    """我的玩家还没结账的点单（C-06）。"""
    if principal.user_id is None:
        return []
    return await service.my_charges(session, principal.user_id)


@router.post("/product-orders", status_code=201, response_model=txn.ProductOrderOut)
async def place_product_order(
    body: ProductOrderIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """点单（C-09）：顾客给自己点；店员带 seat_id 替玩家点。"""
    return await _idem(
        session,
        "product_order",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.place_order(session, body, actor=principal),
        status=201,
    )


# ---------- 店员 ----------


@router.get("/seats/{seat_id}/charges", dependencies=[staff_dep()])
async def seat_charges(seat_id: uuid.UUID, session: DbSession) -> list[txn.ChargeOut]:
    return await service.seat_charges(session, seat_id)


@router.get("/board", dependencies=[staff_dep()])
async def board(session: DbSession) -> BoardOut:
    """可视化桌况：全部桌位、会话和计费中的玩家。"""
    return await service.board(session)


@router.get("/sessions/{session_id}", dependencies=[staff_dep()])
async def get_session(session_id: uuid.UUID, session: DbSession) -> SessionOut:
    return await service.get_session(session, session_id)


@router.post("/tables/{table_id}/players", status_code=201, response_model=SessionOut)
async def register_players(
    table_id: uuid.UUID, body: RegisterIn, session: DbSession, principal: Adder, key: IdemKey
) -> JSONResponse:
    """入桌登记：空闲桌同时锁桌（还需 ses.table.lock）。

    同一个键换了任何内容都报冲突；会员码只参与算摘要，幂等记录里没有明文（S37）。
    """
    return await _idem(
        session,
        "register",
        principal,
        key,
        {"table_id": str(table_id), **body.model_dump(mode="json")},
        lambda: service.register_players(session, table_id, body, actor=principal),
        status=201,
    )


@router.post("/seats/{seat_id}/bind", response_model=SessionOut)
async def bind_seat(
    seat_id: uuid.UUID, body: BindIn, session: DbSession, principal: Binder, key: IdemKey
) -> JSONResponse:
    """店员扫会员码绑定（会员码只做身份识别，不进幂等记录）。"""
    return await _idem(
        session,
        "bind",
        principal,
        key,
        {"seat_id": str(seat_id)},
        lambda: service.bind_by_staff(session, seat_id, body, actor=principal),
    )


@router.post("/seats/{seat_id}/unbind", response_model=SessionOut)
async def unbind_seat(
    seat_id: uuid.UUID, body: UnbindIn, session: DbSession, principal: Binder, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "unbind",
        principal,
        key,
        {"seat_id": str(seat_id), **body.model_dump()},
        lambda: service.unbind(session, seat_id, body, actor=principal),
    )


@router.post("/seats/swap-binding", response_model=SessionOut)
async def swap_binding(
    body: SwapIn, session: DbSession, principal: Binder, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "swap",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.swap_binding(session, body, actor=principal),
    )


@router.put("/seats/{seat_id}/note", response_model=SessionOut)
async def set_note(
    seat_id: uuid.UUID, body: NoteIn, session: DbSession, principal: Staff, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "note",
        principal,
        key,
        {"seat_id": str(seat_id), **body.model_dump()},
        lambda: service.set_note(session, seat_id, body, actor=principal),
    )


@router.post("/seats/remove", response_model=list[SessionOut])
async def remove_seats(
    body: RemoveIn, session: DbSession, principal: Remover, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "remove",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.remove_seats(session, body, actor=principal),
    )


@router.post("/seats/correct-start", response_model=list[SessionOut])
async def correct_start(
    body: CorrectStartIn, session: DbSession, principal: Corrector, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "correct_start",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.correct_start(session, body, actor=principal),
    )


@router.post("/seats/move", response_model=MoveOut)
async def move_seats(
    body: MoveIn, session: DbSession, principal: Mover, key: IdemKey
) -> JSONResponse:
    """换桌 / 合桌 / 拆桌：目标空闲时自动锁桌（还需 ses.table.lock）。"""
    return await _idem(
        session,
        "move",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.move_seats(session, body, actor=principal),
    )


# ---------- 结账（S5a） ----------


@router.post("/checkouts", status_code=201, response_model=CheckoutOut)
async def start_checkout(
    body: CheckoutIn, session: DbSession, principal: Cashier, key: IdemKey
) -> JSONResponse:
    """发起结账：选中的玩家进入结账中，生成报价订单（保留时间见门店设置）。"""
    return await _idem(
        session,
        "checkout.start",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.start_checkout(session, body, actor=principal),
        status=201,
    )


@router.get("/checkouts", dependencies=[staff_dep()])
async def list_checkouts(session: DbSession) -> list[CheckoutBrief]:
    """未完成的结账单（S-07 列表）。"""
    return await service.list_open_checkouts(session)


@router.get("/checkouts/{checkout_id}", dependencies=[staff_dep()])
async def get_checkout(checkout_id: uuid.UUID, session: DbSession) -> CheckoutOut:
    return await service.get_checkout(session, checkout_id)


@router.post("/checkouts/{checkout_id}/cancel", response_model=CheckoutOut)
async def cancel_checkout(
    checkout_id: uuid.UUID, session: DbSession, principal: Cashier, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "checkout.cancel",
        principal,
        key,
        {"id": str(checkout_id)},
        lambda: service.cancel_checkout(session, checkout_id, actor=principal),
    )


@router.post("/checkouts/{checkout_id}/renew", response_model=CheckoutOut)
async def renew_quote(
    checkout_id: uuid.UUID, session: DbSession, principal: Cashier, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "checkout.renew",
        principal,
        key,
        {"id": str(checkout_id)},
        lambda: service.renew_quote(session, checkout_id, actor=principal),
    )


@router.post("/seats/debt", response_model=list[SessionOut])
async def close_with_debt(
    body: CloseSeatsIn, session: DbSession, principal: DebtTaker, key: IdemKey
) -> JSONResponse:
    """代结账转欠款（店长）：已绑定的玩家按离开时间计费，生成欠款订单。"""
    return await _idem(
        session,
        "seats.debt",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.close_with_debt(session, body, actor=principal),
    )


@router.post("/seats/write-off", response_model=list[SessionOut])
async def write_off(
    body: CloseSeatsIn, session: DbSession, principal: WriterOff, key: IdemKey
) -> JSONResponse:
    """登记坏账（店长）：未绑定的玩家按离开时间计费，订单不计入收入。"""
    return await _idem(
        session,
        "seats.write_off",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.write_off(session, body, actor=principal),
    )
