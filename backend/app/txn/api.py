"""TXN 的路由（/api/v1/txn）。写接口都要幂等键（api-conventions §4）；支付回调只认签名。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission
from app.core.auth import require_staff as staff_dep
from app.core.db import DbSession
from app.iam import service as iam_service
from app.plt.service import idempotency
from app.txn.schemas import (
    AdjustIn,
    DebtLookupIn,
    HolidayItem,
    HolidaysIn,
    MembershipOrderIn,
    OfflinePaymentIn,
    OrderBrief,
    OrderOut,
    PayInitOut,
    PaymentStatusOut,
    PayOrderOut,
    PricingVersionIn,
    PricingVersionOut,
    PricingVersionUpdate,
    PublishIn,
    TopupOrderIn,
    UserDebtsOut,
    WalletPayIn,
)
from app.txn.service import benefits, orders, pay, pricing, sales
from app.txn.service.benefits import MemberPricing

router = APIRouter(prefix="/api/v1/txn", tags=["txn"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Staff = Annotated[Principal, staff_dep()]
Cashier = Annotated[Principal, require_permission("txn.payment.offline")]
PricingAdmin = Annotated[Principal, require_permission("txn.pricing.manage")]
Finance = Annotated[Principal, require_permission("txn.finance.view")]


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
        session, scope=f"txn.{name}:{principal.actor_id}", key=key, body=body, fn=do
    )


# ---------- 价格版本与节假日（后台） ----------


@router.get("/pricing-versions")
async def list_pricing(session: DbSession, _: PricingAdmin) -> list[PricingVersionOut]:
    return await pricing.list_versions(session)


@router.post("/pricing-versions", status_code=201, response_model=PricingVersionOut)
async def create_pricing(
    body: PricingVersionIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "pricing.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: pricing.create_version(session, body, actor=principal),
        status=201,
    )


@router.put("/pricing-versions/{version_id}", response_model=PricingVersionOut)
async def update_pricing(
    version_id: uuid.UUID,
    body: PricingVersionUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "pricing.update",
        principal,
        key,
        {"id": str(version_id), **body.model_dump(mode="json")},
        lambda: pricing.update_version(session, version_id, body, actor=principal),
    )


@router.post("/pricing-versions/{version_id}/publish", response_model=PricingVersionOut)
async def publish_pricing(
    version_id: uuid.UUID,
    body: PublishIn,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "pricing.publish",
        principal,
        key,
        {"id": str(version_id), **body.model_dump(mode="json")},
        lambda: pricing.publish_version(session, version_id, body, actor=principal),
    )


@router.post("/pricing-versions/{version_id}/retire", response_model=PricingVersionOut)
async def retire_pricing(
    version_id: uuid.UUID, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "pricing.retire",
        principal,
        key,
        {"id": str(version_id)},
        lambda: pricing.retire_version(session, version_id, actor=principal),
    )


@router.post(
    "/pricing-versions/{version_id}/copy", status_code=201, response_model=PricingVersionOut
)
async def copy_pricing(
    version_id: uuid.UUID, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "pricing.copy",
        principal,
        key,
        {"id": str(version_id)},
        lambda: pricing.copy_version(session, version_id, actor=principal),
        status=201,
    )


@router.get("/holidays", dependencies=[staff_dep()])
async def list_holidays(
    session: DbSession, year: Annotated[int, Query(ge=2000, le=2100)]
) -> list[HolidayItem]:
    return await pricing.list_holidays(session, year)


@router.put("/holidays", response_model=list[HolidayItem])
async def replace_holidays(
    body: HolidaysIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "holidays",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: pricing.replace_holidays(session, body, actor=principal),
    )


@router.get("/member-pricing", dependencies=[staff_dep()])
async def get_member_pricing(session: DbSession) -> MemberPricing:
    return await benefits.get_member_pricing(session)


@router.put("/member-pricing", response_model=MemberPricing)
async def put_member_pricing(
    body: MemberPricing, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    """会员价按谁算（billing-rules §4）：SEAT_USER 按玩家绑定的用户（默认）/ PAYER 按付款人。"""
    return await _idem(
        session,
        "member_pricing",
        principal,
        key,
        body.model_dump(),
        lambda: benefits.put_member_pricing(session, body, actor=principal),
    )


# ---------- 订单（店员 / 后台） ----------


@router.get("/orders")
async def list_orders(
    session: DbSession,
    _: Finance,
    business_day: date | None = None,
    status: str | None = None,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[OrderBrief]:
    return await orders.list_orders(
        session, business_day=business_day, status=status, before=before, limit=limit
    )


@router.get("/orders/{order_id}", dependencies=[staff_dep()])
async def get_order(order_id: uuid.UUID, session: DbSession) -> OrderOut:
    return await orders.get_order(session, order_id)


@router.post("/orders/{order_id}/offline-payments", response_model=OrderOut)
async def offline_payment(
    order_id: uuid.UUID,
    body: OfflinePaymentIn,
    session: DbSession,
    principal: Cashier,
    key: IdemKey,
) -> JSONResponse:
    """店员登记线下收款（现金、店内收款码等）。"""
    return await _idem(
        session,
        "offline",
        principal,
        key,
        {"order_id": str(order_id), **body.model_dump(mode="json")},
        lambda: orders.record_offline_payment(session, order_id, body, actor=principal),
    )


@router.post("/orders/{order_id}/wallet-payments", response_model=OrderOut)
async def staff_wallet_payment(
    order_id: uuid.UUID,
    body: WalletPayIn,
    session: DbSession,
    principal: Cashier,
    key: IdemKey,
) -> JSONResponse:
    """店员扫顾客动态会员码扣储值（S5b spec §4.6）。"""
    return await _idem(
        session,
        "wallet",
        principal,
        key,
        {"order_id": str(order_id), **body.model_dump()},
        lambda: sales.staff_wallet_pay(session, order_id, body.text, actor=principal),
    )


@router.post("/orders/{order_id}/adjust", response_model=OrderOut)
async def adjust_order(
    order_id: uuid.UUID, body: AdjustIn, session: DbSession, principal: Staff, key: IdemKey
) -> JSONResponse:
    """打折、抹零（txn.discount）、免单（txn.waive），按改价类型在服务里校验权限点。"""
    return await _idem(
        session,
        "adjust",
        principal,
        key,
        {"order_id": str(order_id), **body.model_dump(mode="json")},
        lambda: orders.adjust(session, order_id, body, actor=principal),
    )


async def _user_debts(session: DbSession, user_id: uuid.UUID) -> UserDebtsOut:
    brief = await iam_service.get_user_brief(session, user_id)
    debts = await orders.list_debts(session, user_id)
    return UserDebtsOut(
        user_id=user_id,
        user_code=brief.code if brief else "",
        nickname=brief.nickname if brief else None,
        orders=debts,
        total_due_fen=sum(o.total_fen - o.paid_fen for o in debts),
    )


@router.post("/debts/lookup", dependencies=[staff_dep()])
async def lookup_debts(body: DebtLookupIn, session: DbSession) -> UserDebtsOut:
    """店员扫顾客会员码查欠款（只查询，不触发任何操作）。"""
    user = await iam_service.identify_by_code(session, body.text)
    return await _user_debts(session, user.id)


@router.get("/users/{user_id}/debts")
async def user_debts(user_id: uuid.UUID, session: DbSession, _: Finance) -> UserDebtsOut:
    """M-07：某用户的欠款。"""
    return await _user_debts(session, user_id)


# ---------- 顾客 ----------


@router.get("/me/debts")
async def my_debts(session: DbSession, principal: CurrentPrincipal) -> UserDebtsOut:
    assert principal.user_id is not None
    return await _user_debts(session, principal.user_id)


@router.get("/pay/{pay_code}")
async def pay_view(pay_code: str, session: DbSession, principal: CurrentPrincipal) -> PayOrderOut:
    """C-07：扫订单码打开。欠款订单只有欠款人本人能看到。"""
    return await pay.pay_view(session, pay_code, user=principal)


@router.post("/membership-orders", status_code=201, response_model=OrderOut)
async def membership_order(
    body: MembershipOrderIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """购买会员卡：顾客为自己下单；店员代下时填 user_id（需 txn.payment.offline）。"""
    return await _idem(
        session,
        "membership_order",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: sales.create_membership_order(
            session, body.product_id, user_id=body.user_id, actor=principal
        ),
        status=201,
    )


@router.post("/topup-orders", status_code=201, response_model=OrderOut)
async def topup_order(
    body: TopupOrderIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "topup_order",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: sales.create_topup_order(
            session, body.amount_fen, user_id=body.user_id, actor=principal
        ),
        status=201,
    )


@router.post("/pay/{pay_code}/wallet", response_model=PayOrderOut)
async def pay_wallet(
    pay_code: str, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """C-07：用自己的储值支付。"""
    return await _idem(
        session,
        "pay_wallet",
        principal,
        key,
        {"pay_code": pay_code},
        lambda: pay.pay_wallet(session, pay_code, user=principal),
    )


@router.post("/pay/{pay_code}/wechat", response_model=PayInitOut)
async def pay_wechat(
    pay_code: str, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "pay",
        principal,
        key,
        {"pay_code": pay_code},
        lambda: pay.initiate(session, pay_code, user=principal),
    )


@router.get("/payments/{payment_id}")
async def payment_status(
    payment_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> PaymentStatusOut:
    return await pay.payment_status(session, payment_id, user=principal)


# ---------- 支付平台回调 ----------


@router.post("/callbacks/wechat", include_in_schema=False)
async def wechat_callback(request: Request, session: DbSession) -> JSONResponse:
    """支付结果回调：验签失败 401；重放返回成功但不重复入账（AC-07）。"""
    ok = await pay.handle_callback(session, dict(request.headers), await request.body())
    if ok:
        return JSONResponse({"code": "SUCCESS", "message": "成功"})
    return JSONResponse({"code": "FAIL", "message": "未入账"}, status_code=400)
