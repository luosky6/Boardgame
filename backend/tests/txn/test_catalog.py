"""S5c 点单：目录、挂到结账 / 下单即付、结账带点单、会员商品折扣、储值范围（S5c-AC-01~07）。"""

import uuid
from typing import Any

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.ses import service as ses
from app.ses.schemas import CheckoutIn, RemoveIn
from app.txn.models import PendingCharge
from app.txn.schemas import CartItem, CatalogProductIn, CategoryIn
from app.txn.service import catalog, charges, orders, sales
from tests.mbr.helpers import buy, cfg, make_product, quote, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, customer, error, identity_code, register
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing


async def make_catalog(**rules: Any) -> dict[str, uuid.UUID]:
    """饮料（挂到结账，1000）、零食（下单即付，500）。rules 覆盖分类开关：drink_x / snack_x。"""

    def pick(prefix: str) -> dict[str, Any]:
        return {k.removeprefix(prefix): v for k, v in rules.items() if k.startswith(prefix)}

    async with UnitOfWork() as s:
        drink = await catalog.create_category(
            s, CategoryIn(name="饮料", pay_timing="AT_CHECKOUT", **pick("drink_")), actor=MANAGER
        )
        snack = await catalog.create_category(
            s,
            CategoryIn(name="零食", sort=1, pay_timing="IMMEDIATE", **pick("snack_")),
            actor=MANAGER,
        )
        cola = await catalog.create_product(
            s,
            CatalogProductIn(category_id=drink.id, code="COLA", name="可乐", price_fen=1000),
            actor=MANAGER,
        )
        chips = await catalog.create_product(
            s,
            CatalogProductIn(category_id=snack.id, code="CHIPS", name="薯片", price_fen=500),
            actor=MANAGER,
        )
    return {"drink": drink.id, "snack": snack.id, "cola": cola.id, "chips": chips.id}


async def order_for_seat(
    seat_id: uuid.UUID, user_id: uuid.UUID | None, *cart: tuple[uuid.UUID, int]
):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await charges.place_product_order(
            s,
            seat=charges.SeatRef(seat_id, "T1-01", user_id),
            buyer_user_id=user_id,
            items=[CartItem(product_id=p, qty=n) for p, n in cart],
            actor=CASHIER,
        )


async def _charge_status(seat_id: uuid.UUID) -> list[str]:
    async with UnitOfWork() as s:
        rows = await s.execute(select(PendingCharge.status).where(PendingCharge.seat_id == seat_id))
        return sorted(r[0] for r in rows)


def kinds(order) -> list[tuple[str, int]]:  # type: ignore[no-untyped-def]
    return [(x.kind, x.amount_fen) for x in order.lines]


async def test_customer_orders_at_table_and_checkout_includes_charges():
    """S5c-AC-01、02、04：顾客在桌点挂到结账的饮料；结账带上；取消结账后回到待结账；不在桌 409。"""
    t = await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog()
    async with client(alice) as c:
        r = await c.get("/api/v1/txn/catalog")
        assert [x["name"] for x in r.json()["categories"]] == ["饮料", "零食"]
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["cola"]), "qty": 2}]},
            headers={"Idempotency-Key": "o1"},
        )
        assert r.status_code == 409 and r.json()["code"] == "TXN_NEED_SEAT"
    out = await register(t.ids["T001"], 1, codes=[await identity_code(alice)])
    seat_id = out.seats[0].id
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["cola"]), "qty": 2}]},
            headers={"Idempotency-Key": "o2"},
        )
        assert r.status_code == 201, r.text
        assert r.json()["order"] is None and r.json()["charges"][0]["qty"] == 2
        mine = (await c.get("/api/v1/ses/me/charges")).json()
        assert [(x["name"], x["status"]) for x in mine] == [("可乐", "PENDING")]
    async with UnitOfWork() as s:
        co = await ses.start_checkout(s, CheckoutIn(seat_ids=[seat_id]), actor=CLERK)
    assert ("PRODUCT", 2000) in kinds(co.order)
    assert co.order.total_fen == 2000 + 1200 * 0 + co.order.lines[0].amount_fen
    assert await _charge_status(seat_id) == ["BILLED"]
    async with UnitOfWork() as s:
        await ses.cancel_checkout(s, co.id, actor=CLERK)
    assert await _charge_status(seat_id) == ["PENDING"]
    async with UnitOfWork() as s:
        co2 = await ses.start_checkout(s, CheckoutIn(seat_ids=[seat_id]), actor=CLERK)
    assert ("PRODUCT", 2000) in kinds(co2.order)


async def test_immediate_product_order_without_seat():
    """S5c-AC-03：下单即付的商品生成商品订单，不要求在桌。"""
    await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog()
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["chips"]), "qty": 3}]},
            headers={"Idempotency-Key": "o"},
        )
        assert r.status_code == 201, r.text
        order = r.json()["order"]
        assert order["source_type"] == "PRODUCT" and order["status"] == "QUOTED"
        assert order["total_fen"] == 1500 and order["bill_to_user_id"] == str(alice.user_id)
        v = (await c.get(f"/api/v1/txn/pay/{order['pay_code']}")).json()
        assert v["kind"] == "PRODUCT" and v["due_fen"] == 1500


async def test_member_product_discount_by_category():
    """S5c-AC-05：会员卡商品 9 折；只作用于允许会员折扣的分类。"""
    t = await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog(snack_member_discount_allowed=False)
    # 零食也改成挂到结账，方便放进同一张结账单
    async with UnitOfWork() as s:
        snack = next(c for c in await catalog.list_categories(s) if c.name == "零食")
        from app.txn.schemas import CategoryUpdate

        await catalog.update_category(
            s,
            snack.id,
            CategoryUpdate(
                **{**snack.model_dump(), "pay_timing": "AT_CHECKOUT", "version": snack.version}
            ),
            actor=MANAGER,
        )
    p = await make_product("D9", cfg(product_discount_pct=90))
    await buy(alice, p.id)
    it = item(t.ids["T001"], 100, alice.user_id)
    await order_for_seat(it.seat_id, alice.user_id, (cat["cola"], 2), (cat["chips"], 2))
    o = await quote(it)
    assert ("PRODUCT", 2000) in kinds(o) and ("PRODUCT", 1000) in kinds(o)
    assert ("MEMBER_DISCOUNT", -200) in kinds(o)
    md = next(x for x in o.lines if x.kind == "MEMBER_DISCOUNT")
    assert md.desc_code == "MEMBER_PRODUCT_DISCOUNT"
    assert md.desc_params["plan"] == "卡D9" and md.desc_params["pct"] == 90
    assert md.description == f"{md.desc_params['label']}会员商品折扣（卡D9 90%）"
    # 不在卡上：原价
    it2 = item(t.ids["T001"], 100)
    await order_for_seat(it2.seat_id, None, (cat["cola"], 1))
    assert not [k for k, _ in kinds(await quote(it2)) if k == "MEMBER_DISCOUNT"]


async def test_wallet_rules_by_category():
    """S5c-AC-06：储值 95 折只作用于允许储值折扣的商品；不允许储值的商品要用其他方式付。"""
    t = await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog(snack_wallet_allowed=False)
    async with UnitOfWork() as s:
        snack = next(c for c in await catalog.list_categories(s) if c.name == "零食")
        from app.txn.schemas import CategoryUpdate

        await catalog.update_category(
            s,
            snack.id,
            CategoryUpdate(
                **{**snack.model_dump(), "pay_timing": "AT_CHECKOUT", "version": snack.version}
            ),
            actor=MANAGER,
        )
    await set_wallet(tiers=[{"amount_fen": 100000}], pay_discount_pct=95)
    await topup(alice, 100000)
    it = item(t.ids["T001"], 100)  # 时长费 2000
    await order_for_seat(it.seat_id, None, (cat["cola"], 2), (cat["chips"], 2))  # 2000 + 1000
    o = await quote(it)
    assert o.total_fen == 5000
    assert o.wallet_cap_fen == 4000 and o.wallet_discountable_fen == 4000
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)
        after = await orders.get_order(s, o.id)
    # 4000 × 95% = 3800；还欠零食 1000
    assert after.paid_fen == 3800 and after.due_fen == 1000 and after.status == "QUOTED"
    async with UnitOfWork() as s:
        e = await error(sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice))
    assert e.code == "TXN_WALLET_NOT_ALLOWED"


async def test_cancel_charge_and_remove_seat_guard():
    """S5c-AC-07：店员取消点单（审计），结账不含；有点单的玩家不能移除。"""
    t = await setup_pricing()
    cat = await make_catalog()
    out = await register(t.ids["T001"], 1)
    seat_id = out.seats[0].id
    res = await order_for_seat(seat_id, None, (cat["cola"], 1))
    async with UnitOfWork() as s:
        e = await error(
            ses.remove_seats(s, RemoveIn(seat_ids=[seat_id], reason="登记错"), actor=CLERK)
        )
    assert e.code == "SES_SEAT_HAS_CHARGES"
    async with client(CASHIER) as c:
        r = await c.get(f"/api/v1/ses/seats/{seat_id}/charges")
        assert len(r.json()) == 1
        r = await c.post(
            f"/api/v1/txn/charges/{res.charges[0].id}/cancel",
            json={"reason": "顾客不要了"},
            headers={"Idempotency-Key": "c"},
        )
        assert r.status_code == 200 and r.json()["status"] == "CANCELLED", r.text
        r = await c.post(
            f"/api/v1/txn/charges/{res.charges[0].id}/cancel",
            json={"reason": "再来"},
            headers={"Idempotency-Key": "c2"},
        )
        assert r.status_code == 409 and r.json()["code"] == "TXN_CHARGE_STATE"
    async with UnitOfWork() as s:
        assert await s.scalar(select(AuditLog.id).where(AuditLog.action == "txn.charge.cancel"))
        co = await ses.start_checkout(s, CheckoutIn(seat_ids=[seat_id]), actor=CLERK)
    assert "PRODUCT" not in [k for k, _ in kinds(co.order)]


async def test_staff_orders_for_seat_and_unavailable_product():
    """店员代点；停售商品 409；顾客不能带 seat_id。"""
    t = await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog()
    out = await register(t.ids["T001"], 1)
    seat_id = out.seats[0].id
    async with client(CASHIER) as c:
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"seat_id": str(seat_id), "items": [{"product_id": str(cat["cola"]), "qty": 1}]},
            headers={"Idempotency-Key": "s"},
        )
        assert r.status_code == 201, r.text
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"seat_id": str(seat_id), "items": [{"product_id": str(cat["cola"]), "qty": 1}]},
            headers={"Idempotency-Key": "a"},
        )
        assert r.status_code == 403
    async with UnitOfWork() as s:
        prods = await catalog.list_products(s)
        cola = next(p for p in prods if p.code == "COLA")
        from app.txn.schemas import CatalogProductUpdate

        await catalog.update_product(
            s,
            cola.id,
            CatalogProductUpdate(**{**cola.model_dump(), "status": "OFF_SALE"}),
            actor=MANAGER,
        )
    async with UnitOfWork() as s:
        e = await error(
            charges.place_product_order(
                s,
                seat=charges.SeatRef(seat_id, "T1-01", None),
                buyer_user_id=None,
                items=[CartItem(product_id=cat["cola"], qty=1)],
                actor=CASHIER,
            )
        )
    assert e.code == "TXN_PRODUCT_UNAVAILABLE"
