"""TXN 的路由（/api/v1/txn）。写接口都要幂等键（api-conventions §4）；支付回调只认签名。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.auth import CurrentPrincipal, Principal, Reason, require_permission
from app.core.auth import require_staff as staff_dep
from app.core.db import DbSession, run_after_commit
from app.iam import service as iam_service
from app.plt.service import idempotency
from app.txn.schemas import (
    AdjustIn,
    AdminCouponOut,
    CatalogOut,
    CatalogProductIn,
    CatalogProductOut,
    CatalogProductUpdate,
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    ChargeOut,
    CouponApplyIn,
    CouponIssueIn,
    CouponOut,
    CouponTemplateIn,
    CouponTemplateOut,
    CouponTemplateUpdate,
    DailyReportOut,
    DebtLookupIn,
    HolidayItem,
    HolidaysIn,
    MembershipOrderIn,
    OfflinePaymentIn,
    OrderBrief,
    OrderOut,
    PayInitOut,
    PaymentRow,
    PaymentStatusOut,
    PayOrderOut,
    PricingVersionIn,
    PricingVersionOut,
    PricingVersionUpdate,
    PromotionIn,
    PromotionOut,
    PromotionUpdate,
    PublishIn,
    ReconBatchBrief,
    ReconBatchOut,
    ReconIn,
    ReconResolveIn,
    RefundIn,
    RefundOptionsOut,
    RefundRow,
    TopupOrderIn,
    TxnSettings,
    UserDebtsOut,
    VoucherRedeemIn,
    VoucherTypeIn,
    VoucherTypeOut,
    VoucherTypeUpdate,
    WalletPayIn,
)
from app.txn.service import (
    benefits,
    catalog,
    charges,
    finance,
    orders,
    pay,
    pricing,
    recon,
    refunds,
    reports,
    sales,
    settings,
    vouchers,
)
from app.txn.service import promotions as promo_service
from app.txn.service.benefits import MemberPricing

router = APIRouter(prefix="/api/v1/txn", tags=["txn"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Staff = Annotated[Principal, staff_dep()]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]
Cashier = Annotated[Principal, require_permission("txn.payment.offline")]
PricingAdmin = Annotated[Principal, require_permission("txn.pricing.manage")]
Finance = Annotated[Principal, require_permission("txn.finance.view")]
Redeemer = Annotated[Principal, require_permission("txn.voucher.redeem")]
Refunder = Annotated[Principal, require_permission("txn.refund")]
Reconciler = Annotated[Principal, require_permission("txn.reconcile")]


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
    overpay_pending: bool = False,  # 只看多收还没退清的（S52）
    before: datetime | None = None,
    before_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[OrderBrief]:
    return await orders.list_orders(
        session,
        business_day=business_day,
        status=status,
        overpay_pending=overpay_pending,
        before=before,
        before_id=before_id,
        limit=limit,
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
        {"order_id": str(order_id), **body.model_dump(exclude_none=True)},
        lambda: sales.staff_wallet_pay(session, order_id, body, actor=principal),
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
        total_due_fen=sum(max(o.total_fen - o.paid_fen, 0) for o in debts),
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


@router.post("/pay/{pay_code}/coupon", response_model=PayOrderOut)
async def pay_coupon(
    pay_code: str,
    body: CouponApplyIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    """C-07：换券 / 不用券（S10a spec §4.2）。"""
    return await _idem(
        session,
        "pay_coupon",
        principal,
        key,
        {"pay_code": pay_code, **body.model_dump(mode="json")},
        lambda: pay.apply_coupon(session, pay_code, body.coupon_id, user=principal),
    )


@router.get("/me/coupons")
async def my_coupons(session: DbSession, principal: CurrentPrincipal) -> list[CouponOut]:
    """C-16：我的优惠券（不含作废的）。"""
    assert principal.user_id is not None
    return await promo_service.my_coupons(session, principal.user_id)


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
    await pay.settle_stale(session, pay_code, user=principal)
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


# ---------- 商品目录与团购券类型（S5c） ----------


@router.get("/settings")
async def get_txn_settings(session: DbSession, _: Staff) -> TxnSettings:
    """购物车单项上限、报表最长日期范围（后台日期选择器用）。"""
    return await settings.get_settings(session)


@router.put("/settings", response_model=TxnSettings)
async def put_txn_settings(
    body: TxnSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: settings.put_settings(session, body, actor=principal),
    )


@router.get("/catalog")
async def get_catalog(session: DbSession, _: CurrentPrincipal) -> CatalogOut:
    """顾客点单目录：在用分类下的在售商品。"""
    return await catalog.catalog(session)


@router.get("/admin/product-categories")
async def list_categories(session: DbSession, _: PricingAdmin) -> list[CategoryOut]:
    return await catalog.list_categories(session)


@router.post("/admin/product-categories", status_code=201, response_model=CategoryOut)
async def create_category(
    body: CategoryIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "category.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: catalog.create_category(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/product-categories/{category_id}", response_model=CategoryOut)
async def update_category(
    category_id: uuid.UUID,
    body: CategoryUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "category.update",
        principal,
        key,
        {"id": str(category_id), **body.model_dump(mode="json")},
        lambda: catalog.update_category(session, category_id, body, actor=principal),
    )


@router.get("/admin/products")
async def list_products(session: DbSession, _: PricingAdmin) -> list[CatalogProductOut]:
    return await catalog.list_products(session)


@router.post("/admin/products", status_code=201, response_model=CatalogProductOut)
async def create_product(
    body: CatalogProductIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "product.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: catalog.create_product(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/products/{product_id}", response_model=CatalogProductOut)
async def update_product(
    product_id: uuid.UUID,
    body: CatalogProductUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "product.update",
        principal,
        key,
        {"id": str(product_id), **body.model_dump(mode="json")},
        lambda: catalog.update_product(session, product_id, body, actor=principal),
    )


@router.get("/admin/voucher-types")
async def list_voucher_types_admin(session: DbSession, _: PricingAdmin) -> list[VoucherTypeOut]:
    return await catalog.list_voucher_types(session)


@router.post("/admin/voucher-types", status_code=201, response_model=VoucherTypeOut)
async def create_voucher_type(
    body: VoucherTypeIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "voucher_type.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: catalog.create_voucher_type(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/voucher-types/{type_id}", response_model=VoucherTypeOut)
async def update_voucher_type(
    type_id: uuid.UUID,
    body: VoucherTypeUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "voucher_type.update",
        principal,
        key,
        {"id": str(type_id), **body.model_dump(mode="json")},
        lambda: catalog.update_voucher_type(session, type_id, body, actor=principal),
    )


# ---------- 点单取消、团购券核销、退款（S5c） ----------


class _CancelIn(BaseModel):
    reason: Reason


@router.post("/charges/{charge_id}/cancel", response_model=ChargeOut)
async def cancel_charge(
    charge_id: uuid.UUID, body: _CancelIn, session: DbSession, principal: Cashier, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "charge.cancel",
        principal,
        key,
        {"id": str(charge_id), **body.model_dump(mode="json")},
        lambda: charges.cancel_charge(session, charge_id, reason=body.reason, actor=principal),
    )


@router.get("/voucher-types")
async def list_voucher_types(session: DbSession, _: Redeemer) -> list[VoucherTypeOut]:
    """店员核销时可选的券类型（在用的）。"""
    return await catalog.list_voucher_types(session, active_only=True)


@router.post("/orders/{order_id}/vouchers", response_model=OrderOut)
async def redeem_voucher(
    order_id: uuid.UUID,
    body: VoucherRedeemIn,
    session: DbSession,
    principal: Redeemer,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "voucher.redeem",
        principal,
        key,
        {"id": str(order_id), **body.model_dump(mode="json")},
        lambda: vouchers.redeem(session, order_id, body, actor=principal),
    )


@router.get("/orders/{order_id}/refund-options")
async def refund_options(order_id: uuid.UUID, session: DbSession, _: Refunder) -> RefundOptionsOut:
    return await refunds.refund_options(session, order_id)


@router.post("/orders/{order_id}/refunds", response_model=OrderOut)
async def create_refund(
    order_id: uuid.UUID, body: RefundIn, session: DbSession, principal: Refunder, key: IdemKey
) -> JSONResponse:
    """先提交退款记录，再等平台回复（S32 §3）。幂等记录只存退款编号，重放时返回最新结果。"""

    async def do() -> idempotency.Result:
        refund_id = await refunds.refund(session, order_id, body, actor=principal)
        return 200, {"refund_id": str(refund_id)}

    status, saved = await idempotency.run(
        session,
        scope=f"txn.refund:{principal.actor_id}",
        key=key,
        # 不写空值：S42 加字段之前发出的同一请求重试时仍算同一个
        body={"id": str(order_id), **body.model_dump(mode="json", exclude_none=True)},
        fn=do,
    )
    if "refund_id" not in saved:  # S32 之前的幂等记录存的是整张订单
        return JSONResponse(saved, status_code=status)
    await session.commit()
    await run_after_commit(session)
    out = await refunds.outcome(uuid.UUID(saved["refund_id"]))
    return JSONResponse(out.model_dump(mode="json"))


# ---------- 财务：支付 / 退款列表、对账、收入日报（S5d） ----------

Limit = Annotated[int, Query(ge=1, le=500)]


@router.get("/payments")
async def list_payments(
    session: DbSession,
    _: Finance,
    business_day: date | None = None,
    channel: str | None = None,
    limit: Limit = 200,
) -> list[PaymentRow]:
    return await finance.list_payments(
        session, business_day=business_day, channel=channel, limit=limit
    )


@router.get("/refunds")
async def list_refunds(
    session: DbSession,
    _: Finance,
    business_day: date | None = None,
    channel: str | None = None,
    limit: Limit = 200,
) -> list[RefundRow]:
    return await finance.list_refunds(
        session, business_day=business_day, channel=channel, limit=limit
    )


@router.get("/reconciliations")
async def list_reconciliations(
    session: DbSession,
    _: Finance,
    business_day: date | None = None,
    channel: str | None = None,
    limit: Limit = 100,
) -> list[ReconBatchBrief]:
    return await recon.list_batches(
        session, business_day=business_day, channel=channel, limit=limit
    )


@router.get("/reconciliations/{batch_id}")
async def get_reconciliation(batch_id: uuid.UUID, session: DbSession, _: Finance) -> ReconBatchOut:
    return await recon.get_batch(session, batch_id)


@router.post("/reconciliations", status_code=201, response_model=ReconBatchOut)
async def create_reconciliation(
    body: ReconIn, session: DbSession, principal: Reconciler, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "reconcile",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: recon.create(session, body, actor=principal),
        status=201,
    )


@router.post("/reconciliation-items/{item_id}/resolve", response_model=ReconBatchOut)
async def resolve_reconciliation_item(
    item_id: uuid.UUID,
    body: ReconResolveIn,
    session: DbSession,
    principal: Reconciler,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "reconcile_resolve",
        principal,
        key,
        {"id": str(item_id), **body.model_dump(mode="json")},
        lambda: recon.resolve_item(session, item_id, body.note, actor=principal),
    )


@router.get("/reports/daily")
async def daily_report(
    session: DbSession,
    _: Finance,
    from_: Annotated[date, Query(alias="from")],
    to: date,
) -> DailyReportOut:
    return await reports.daily(session, from_, to)


@router.get("/me/orders")
async def my_orders(
    session: DbSession,
    principal: CurrentPrincipal,
    before: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[OrderBrief]:
    assert principal.user_id is not None
    return await finance.my_orders(session, principal.user_id, before=before, limit=limit)


@router.get("/me/orders/{order_id}")
async def my_order(
    order_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> OrderOut:
    assert principal.user_id is not None
    return await finance.my_order(session, principal.user_id, order_id)


# ---------- 自动优惠与优惠券（后台，S10a） ----------


@router.get("/admin/promotions")
async def list_promotions(session: DbSession, _: PricingAdmin) -> list[PromotionOut]:
    return await promo_service.list_promotions(session)


@router.post("/admin/promotions", status_code=201, response_model=PromotionOut)
async def create_promotion(
    body: PromotionIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "promotion.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: promo_service.create_promotion(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/promotions/{promotion_id}", response_model=PromotionOut)
async def update_promotion(
    promotion_id: uuid.UUID,
    body: PromotionUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "promotion.update",
        principal,
        key,
        {"id": str(promotion_id), **body.model_dump(mode="json")},
        lambda: promo_service.update_promotion(session, promotion_id, body, actor=principal),
    )


@router.get("/admin/coupon-templates")
async def list_coupon_templates(session: DbSession, _: PricingAdmin) -> list[CouponTemplateOut]:
    return await promo_service.list_templates(session)


@router.post("/admin/coupon-templates", status_code=201, response_model=CouponTemplateOut)
async def create_coupon_template(
    body: CouponTemplateIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "coupon_template.create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: promo_service.create_template(session, body, actor=principal),
        status=201,
    )


@router.put("/admin/coupon-templates/{template_id}", response_model=CouponTemplateOut)
async def update_coupon_template(
    template_id: uuid.UUID,
    body: CouponTemplateUpdate,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "coupon_template.update",
        principal,
        key,
        {"id": str(template_id), **body.model_dump(mode="json")},
        lambda: promo_service.update_template(session, template_id, body, actor=principal),
    )


@router.post("/admin/coupons/issue", status_code=201, response_model=list[AdminCouponOut])
async def issue_coupons(
    body: CouponIssueIn, session: DbSession, principal: PricingAdmin, key: IdemKey
) -> JSONResponse:
    return await _idem(
        session,
        "coupon.issue",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: promo_service.issue(session, body, actor=principal),
        status=201,
    )


@router.get("/admin/coupons")
async def list_coupons(
    session: DbSession,
    _: PricingAdmin,
    user_code: Annotated[str | None, Query(max_length=20)] = None,
    status: Annotated[str | None, Query(pattern="^(AVAILABLE|LOCKED|USED|REVOKED)$")] = None,
) -> list[AdminCouponOut]:
    return await promo_service.list_admin(session, user_code=user_code, status=status)


class _RevokeIn(BaseModel):
    reason: Reason


@router.post("/admin/coupons/{coupon_id}/revoke", response_model=AdminCouponOut)
async def revoke_coupon(
    coupon_id: uuid.UUID,
    body: _RevokeIn,
    session: DbSession,
    principal: PricingAdmin,
    key: IdemKey,
) -> JSONResponse:
    return await _idem(
        session,
        "coupon.revoke",
        principal,
        key,
        {"id": str(coupon_id), **body.model_dump(mode="json")},
        lambda: promo_service.revoke(session, coupon_id, body.reason, actor=principal),
    )
