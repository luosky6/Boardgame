"""S45：会员码办成一件事就作废；没办成还能用；店员确认的金额和实际扣款一致。"""

import asyncio
import uuid
from datetime import timedelta

import pytest

from app.core import clock
from app.core.db import UnitOfWork
from app.iam import service as iam
from app.ses import service as ses
from app.ses.schemas import BindIn, CheckoutIn, RegisterIn
from app.txn.schemas import WalletPayIn
from app.txn.service import sales
from tests.mbr.helpers import quote, set_wallet, topup
from tests.mbr.test_wallet import _balance
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, customer, error, identity_code
from tests.txn.helpers import CASHIER, item, setup_pricing

EXPIRED = "IAM_IDENTITY_CODE_EXPIRED"


async def enter(table_id: uuid.UUID, *codes: str):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await ses.register_players(
            s, table_id, RegisterIn(count=2, identity_codes=list(codes)), actor=CLERK
        )


async def charge(order_id: uuid.UUID, code: str, expected: int | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await sales.staff_wallet_pay(
            s, order_id, WalletPayIn(text=code, expected_fen=expected), actor=CASHIER
        )


async def look(code: str) -> None:
    async with UnitOfWork() as s:
        await iam.identify_by_code(s, code)


async def rich(name: str = "alice"):  # type: ignore[no-untyped-def]
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
    user = await customer(name)
    await topup(user, 30000)
    return user


async def test_used_once_across_uses():
    """AC-01：登记、绑定、指定付款人、扣储值之间，码只能用一次；查询不作废。"""
    t = await setup_pricing()
    alice = await rich()
    order = await quote(item(t.ids["T002"], 60))
    code = await identity_code(alice)
    await look(code)
    await look(code)
    out = await enter(t.ids["T001"], code)
    assert (await error(look(code))).code == EXPIRED
    assert (await error(charge(order.id, code))).code == EXPIRED

    bob = await customer("bob")
    code = await identity_code(bob)
    free = next(x.id for x in out.seats if x.user_id is None)
    async with UnitOfWork() as s:
        await ses.bind_by_staff(s, free, BindIn(identity_code=code), actor=CLERK)
    assert (await error(charge(order.id, code))).code == EXPIRED

    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    code = await identity_code(alice)
    async with UnitOfWork() as s:
        await ses.start_checkout(s, CheckoutIn(seat_ids=[free], payer_text=code), actor=CLERK)
    assert (await error(charge(order.id, code))).code == EXPIRED

    code = await identity_code(alice)
    await charge(order.id, code)
    assert (await error(enter(t.ids["T002"], code))).code == EXPIRED


async def test_failed_use_keeps_code():
    """AC-02：没办成不作废；60 秒后失效。"""
    t = await setup_pricing()
    alice, poor = await rich(), await customer("poor")
    order = await quote(item(t.ids["T001"], 60))
    code = await identity_code(poor)
    await error(charge(order.id, code))  # 没有余额
    await look(code)
    code = await identity_code(alice)
    assert (await error(enter(t.ids["T002"], code, code))).code == "SES_DUPLICATE_USER"
    await charge(order.id, code)
    code = await identity_code(alice)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(seconds=60)))
    assert (await error(enter(t.ids["T002"], code))).code == EXPIRED


@pytest.mark.parametrize("round_", range(3))
async def test_same_code_two_orders_race(round_: int):
    """AC-03：同一个码同时扣两张订单，只扣一笔。"""
    t = await setup_pricing()
    alice = await rich()
    a, b = [await quote(item(t.ids[c], 60)) for c in ("T001", "T002")]
    before = await _balance(alice)
    code = await identity_code(alice)
    got = await asyncio.gather(charge(a.id, code), charge(b.id, code), return_exceptions=True)
    failed = [x for x in got if isinstance(x, Exception)]
    assert len(failed) == 1 and getattr(failed[0], "code", "") == EXPIRED
    assert before[0] - (await _balance(alice))[0] == a.due_fen


async def test_same_code_wallet_and_register_race():
    """AC-03：扣储值和入桌登记同时用一个码，只有一个成功。"""
    t = await setup_pricing()
    alice = await rich()
    order = await quote(item(t.ids["T001"], 60))
    code = await identity_code(alice)
    got = await asyncio.gather(
        charge(order.id, code), enter(t.ids["T002"], code), return_exceptions=True
    )
    assert [getattr(x, "code", "") for x in got if isinstance(x, Exception)] == [EXPIRED]


async def test_retry_and_changed_amount():
    """AC-03 重试取回原结果；AC-04 金额变了不扣，码还能用。"""
    t = await setup_pricing()
    alice = await rich()
    order = await quote(item(t.ids["T001"], 60))
    before = await _balance(alice)
    code = await identity_code(alice)
    assert (await error(charge(order.id, code, order.wallet_price_fen + 1))).code == (
        "TXN_ORDER_CHANGED"
    )
    assert await _balance(alice) == before
    body = {"text": code, "expected_fen": order.wallet_price_fen}
    async with client(CASHIER) as c:
        for _ in range(2):
            r = await c.post(
                f"/api/v1/txn/orders/{order.id}/wallet-payments",
                json=body,
                headers={"Idempotency-Key": "once"},
            )
            assert r.status_code == 200 and r.json()["status"] == "PAID", r.text
    assert before[0] - (await _balance(alice))[0] == order.wallet_price_fen


async def test_discounted_price_matches():
    """AC-04：有储值折扣时，确认的储值价就是实际扣的钱。"""
    t = await setup_pricing()
    alice = await rich()
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}], pay_discount_pct=90)
    order = await quote(item(t.ids["T001"], 60))
    assert order.wallet_price_fen < order.due_fen
    before = await _balance(alice)
    await charge(order.id, await identity_code(alice), order.wallet_price_fen)
    assert before[0] - (await _balance(alice))[0] == order.wallet_price_fen
