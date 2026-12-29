"""S38-AC-06：没收到响应后用原来的键重放，不会再执行一次；换键才是新的操作。"""

import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.mbr.models import PointsLedger, PointsRedemption, WalletLedger
from app.plt.models import AuditLog, Outbox
from app.txn.models import Coupon, OrderLine, Payment, PendingCharge, Refund
from tests.mbr.helpers import pay_offline, quote, set_wallet, topup
from tests.mbr.test_points import _product, _reward, adjust, rules
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, customer, identity_code, register
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_catalog import make_catalog
from tests.txn.test_coupons import _template
from tests.txn.test_refunds import voucher_type

pytestmark = pytest.mark.asyncio

TABLES = (
    AuditLog,
    Outbox,
    Payment,
    Refund,
    OrderLine,
    PendingCharge,
    Coupon,
    WalletLedger,
    PointsLedger,
    PointsRedemption,
)


async def rows(*tables: Any) -> list[int]:
    async with UnitOfWork() as s:
        return [await s.scalar(select(func.count()).select_from(t)) or 0 for t in tables or TABLES]


async def replay(c: AsyncClient, url: str, body: dict[str, Any], table: Any) -> Any:
    """同一个键发两次，返回一样、什么都不增加；换键再发一次，返回这次的响应。"""
    before = await rows(table)
    first = await c.post(url, json=body, headers={"Idempotency-Key": "k1"})
    assert first.status_code in (200, 201), first.text
    after = await rows()
    assert (await rows(table))[0] > before[0]
    again = await c.post(url, json=body, headers={"Idempotency-Key": "k1"})
    assert (again.status_code, again.json()) == (first.status_code, first.json())
    assert await rows() == after
    return await c.post(url, json=body, headers={"Idempotency-Key": "k2"})


async def test_adjust_and_partial_refund():
    t = await setup_pricing()
    o = await quote(item(t.ids["T001"], 100))  # 2000
    async with client(MANAGER) as c:
        url = f"/api/v1/txn/orders/{o.id}"
        body = {"kind": "DISCOUNT", "rate_pct": 90, "reason": "熟客"}
        assert (await replay(c, f"{url}/adjust", body, OrderLine)).json()["total_fen"] == 1620
        paid = await pay_offline(o.id, 1620)
        refund = {"payment_id": str(paid.payments[0].id), "amount_fen": 100, "reason": "多收"}
        new = await replay(c, f"{url}/refunds", refund, Refund)
        assert new.json()["refunded_fen"] == 200


async def test_wallet_payment_and_voucher():
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(allow_custom=True, custom_min_fen=100, custom_max_fen=100000)
    await topup(alice, 500)
    o = await quote(item(t.ids["T001"], 100))  # 2000
    async with client(MANAGER) as c:
        url = f"/api/v1/txn/orders/{o.id}"
        body = {"text": await identity_code(alice)}
        new = await replay(c, f"{url}/wallet-payments", body, WalletLedger)
        assert new.status_code >= 400  # 余额已经扣完
        vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=1000)
        voucher = {"voucher_type_id": str(vt), "code": "S38001"}
        new = await replay(c, f"{url}/vouchers", voucher, Payment)
        assert new.json()["code"] == "TXN_VOUCHER_USED"


async def test_product_order_and_redeem():
    t = await setup_pricing()
    alice = await customer("alice")
    cola = str((await make_catalog())["cola"])
    seat = (await register(t.ids["T001"], 1)).seats[0].id
    async with client(CLERK) as c:
        body = {"items": [{"product_id": cola, "qty": 1}], "seat_id": str(seat)}
        assert (
            await replay(c, "/api/v1/ses/product-orders", body, PendingCharge)
        ).status_code == 201
        assert await rows(PendingCharge) == [2]
    await rules(enabled=True)
    await adjust(alice, 100)
    dice = await _reward(name="骰子", cost=30, kind="PRODUCT", product_id=(await _product()).id)
    async with client(alice) as c:
        body = {"reward_id": str(dice.id)}
        await replay(c, "/api/v1/mbr/me/points/redeem", body, PointsRedemption)
        assert (await c.get("/api/v1/mbr/me/points")).json()["balance"] == 40


async def test_admin_wallet_points_coupons():
    await setup_pricing()
    alice = await customer("alice")
    uid: uuid.UUID | None = alice.user_id
    tpl = await _template("AMOUNT_OFF", "减5", off_fen=500)
    async with client(alice) as c:
        code = (await c.get("/api/v1/iam/auth/session")).json()["user"]["code"]
    async with client(MANAGER) as c:
        body: dict[str, Any] = {"bucket": "PRINCIPAL", "amount_fen": 100, "reason": "补"}
        new = await replay(c, f"/api/v1/mbr/admin/users/{uid}/wallet-adjust", body, WalletLedger)
        assert new.json()["principal_fen"] == 200
        body = {"delta": 10, "reason": "补"}
        new = await replay(c, f"/api/v1/mbr/users/{uid}/points/adjust", body, PointsLedger)
        assert new.json()["balance"] == 20
        body = {"template_id": str(tpl.id), "user_code": code, "count": 2, "reason": None}
        await replay(c, "/api/v1/txn/admin/coupons/issue", body, Coupon)
        assert await rows(Coupon) == [4]
