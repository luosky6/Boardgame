"""S42：付款人注销后，储值付的钱线下退并登记。"""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.iam import service as iam
from app.iam.models import AppUser
from app.mbr.models import Membership, WalletAccount, WalletLedger
from app.plt.models import AuditLog, IdempotencyRecord
from app.plt.service.idempotency import request_hash
from app.str import service as store
from app.txn.models import Refund, SalesOrder
from app.txn.schemas import RefundIn
from app.txn.service import finance, recon, refunds, reports, sales
from tests.iam.helpers import make_staff
from tests.mbr.helpers import cfg, make_product, pay_offline, quote, set_wallet, topup
from tests.plt.helpers import client
from tests.ses.helpers import customer
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_refunds import do_refund


async def wallet_paid(*, bonus: int = 0, minutes: int = 300):  # type: ignore[no-untyped-def]
    """alice 充 1000（送 bonus），全部用来付一张订单。返回 (alice, 订单号, 支付号)。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 1000, "bonus_fen": bonus}], pay_discount_pct=100)
    o = await quote(item(t.ids["T001"], minutes))
    await topup(alice, 1000)
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)  # type: ignore[arg-type]
    return alice, o.id


async def settle(order_id: uuid.UUID) -> None:
    """余下的用现金付清，订单才能退款。"""
    async with UnitOfWork() as s:
        o = await s.get(SalesOrder, order_id)
        assert o is not None
        left = o.total_fen - o.paid_fen
    if left:
        await pay_offline(order_id, left)


async def leave(p) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=p) == []


async def option(order_id: uuid.UUID):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        opts = (await refunds.refund_options(s, order_id)).options
    return next((o for o in opts if o.channel == "WALLET"), None)


async def offline(order_id, payment_id, amount, channel="CASH", actor=MANAGER):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        rid = await refunds.refund(
            s,
            order_id,
            RefundIn(
                payment_id=payment_id,
                amount_fen=amount,
                reason="已给现金",
                offline_channel=channel,
            ),
            actor=actor,
        )
    return await refunds.outcome(rid)


async def snapshot(user_id: uuid.UUID) -> tuple[int, int, int]:
    async with UnitOfWork() as s:
        a = (
            await s.execute(select(WalletAccount).where(WalletAccount.user_id == user_id))
        ).scalar_one()
        n = await s.scalar(
            select(func.count()).select_from(WalletLedger).where(WalletLedger.account_id == a.id)
        )
        return a.principal_fen, a.bonus_fen, int(n or 0)


async def today_report():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        day = await store.business_day(s)
        rep = await reports.daily(s, day, day)
        start, end = await store.day_bounds(s, day, day)
        cash = await recon._channel_total(s, "CASH", start, end)
    return rep.total, cash


async def test_principal_only_and_reports():
    """AC-01、02、03：只退本金；日报和现金对账扣减，储值不动。"""
    alice, oid = await wallet_paid(bonus=200)
    await settle(oid)
    await leave(alice)
    o = await option(oid)
    assert o is not None and o.offline_only
    assert (o.refundable_fen, o.suggested_fen) == (1000, 1000)
    before, cash0 = await today_report()
    wallet0 = await snapshot(alice.user_id)
    with pytest.raises(AppError) as e:
        await offline(oid, o.payment_id, 1001)
    assert e.value.code == "TXN_REFUND_TOO_MUCH"
    out = await offline(oid, o.payment_id, 400)
    assert out.refunded_fen == 400
    assert (out.refunds[0].channel, out.refunds[0].status) == ("CASH", "SUCCEEDED")
    after, cash1 = await today_report()
    assert cash0 - cash1 == 400
    assert before.revenue_fen - after.revenue_fen == 400
    assert await snapshot(alice.user_id) == wallet0
    again = await option(oid)
    assert again is not None and again.refundable_fen == 600
    with pytest.raises(AppError):
        await offline(oid, o.payment_id, 601)
    await offline(oid, o.payment_id, 600, channel="OTHER_OFFLINE")
    assert await option(oid) is None  # 赠送部分不退


async def test_partial_wallet_refund_before_deletion():
    """AC-02：注销前退回过储值的本金要扣掉。"""
    alice, oid = await wallet_paid(bonus=200)
    await settle(oid)
    o = await option(oid)
    assert o is not None and not o.offline_only and o.refundable_fen == 1200
    await do_refund(oid, o.payment_id, 600)  # 本金 500、赠送 100
    async with UnitOfWork() as s:  # 余额清零才能注销
        a = (
            await s.execute(select(WalletAccount).where(WalletAccount.user_id == alice.user_id))
        ).scalar_one()
        assert (a.principal_fen, a.bonus_fen) == (500, 100)
        a.principal_fen = a.bonus_fen = 0
    await leave(alice)
    left = await option(oid)
    assert left is not None and left.refundable_fen == 500
    with pytest.raises(AppError) as e:
        await offline(oid, o.payment_id, 501)
    assert e.value.code == "TXN_REFUND_TOO_MUCH"
    await offline(oid, o.payment_id, 500)
    assert await option(oid) is None


async def test_concurrent_offline_refunds():
    """AC-02：两个店员同时登记，合计不超过本金。"""
    alice, oid = await wallet_paid()
    await settle(oid)
    await leave(alice)
    o = await option(oid)
    assert o is not None
    res = await asyncio.gather(
        *(offline(oid, o.payment_id, 700) for _ in range(2)), return_exceptions=True
    )
    failed = [x for x in res if isinstance(x, AppError)]
    assert len(failed) == 1 and failed[0].code == "TXN_REFUND_TOO_MUCH"
    left = await option(oid)
    assert left is not None and left.refundable_fen == 300


async def test_channel_rules():
    """AC-04：不该用线下渠道的拒绝，没选渠道的也拒绝，都不留记录。"""
    alice, oid = await wallet_paid()
    await settle(oid)
    async with UnitOfWork() as s:
        pays = {o.channel: o for o in (await refunds.refund_options(s, oid)).options}
    for p in pays.values():
        with pytest.raises(AppError) as e:
            await offline(oid, p.payment_id, 100)
        assert e.value.code == "TXN_REFUND_OFFLINE_NOT_ALLOWED"
    await leave(alice)
    with pytest.raises(AppError) as e:
        await do_refund(oid, pays["WALLET"].payment_id, 100)
    assert e.value.code == "TXN_REFUND_USER_DELETED"
    with pytest.raises(AppError) as e:
        await offline(oid, pays["CASH"].payment_id, 100)
    assert e.value.code == "TXN_REFUND_OFFLINE_NOT_ALLOWED"
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(Refund)) == 0


async def test_api_idempotent_and_list():
    """AC-05：同键只记一笔；列表有经手人和原支付渠道。"""
    alice, oid = await wallet_paid()
    await settle(oid)
    await leave(alice)
    o = await option(oid)
    assert o is not None
    _, boss = await make_staff("boss", "manager")
    assert boss.staff_id is not None
    actor = Principal(
        actor_type="USER",
        actor_id=boss.actor_id,
        staff_id=boss.staff_id,
        permissions=frozenset({"txn.refund"}),
    )
    h = {"Idempotency-Key": "offline-refund-1"}
    body = {
        "payment_id": str(o.payment_id),
        "amount_fen": 300,
        "reason": "已给现金",
        "offline_channel": "CASH",
    }
    async with client(actor) as c:
        for _ in range(2):
            r = await c.post(f"/api/v1/txn/orders/{oid}/refunds", json=body, headers=h)
            assert r.status_code == 200, r.text
            assert r.json()["refunded_fen"] == 300
        r = await c.post(
            f"/api/v1/txn/orders/{oid}/refunds",
            json={**body, "offline_channel": "OTHER_OFFLINE"},
            headers=h,
        )
        assert r.status_code == 409  # 同键换渠道
    async with UnitOfWork() as s:
        rows = await finance.list_refunds(s, business_day=None, channel="CASH", limit=10)
        names = await iam.staff_names(s, [boss.staff_id])
    assert len(rows) == 1
    assert (rows[0].paid_channel, rows[0].by_name) == ("WALLET", names[boss.staff_id])


async def test_audit_permission_and_old_key():
    """规格 §2.4：没权限 403；审计记两个渠道；加字段之前发出的请求，重试仍算同一个。"""
    alice, oid = await wallet_paid()
    await settle(oid)
    async with UnitOfWork() as s:
        pays = {o.channel: o for o in (await refunds.refund_options(s, oid)).options}
    await leave(alice)
    url = f"/api/v1/txn/orders/{oid}/refunds"
    body = {"payment_id": str(pays["WALLET"].payment_id), "amount_fen": 300, "reason": "已给现金"}
    clerk = Principal(actor_type="USER", actor_id="clerk", staff_id=uuid.uuid4())
    async with client(clerk) as c:
        r = await c.post(
            url, json={**body, "offline_channel": "CASH"}, headers={"Idempotency-Key": "x"}
        )
        assert r.status_code == 403
    out = await offline(oid, pays["WALLET"].payment_id, 300)
    async with UnitOfWork() as s:
        log = (
            await s.execute(select(AuditLog).where(AuditLog.action == "txn.refund"))
        ).scalar_one()
        assert log.after is not None and log.reason == "已给现金"
        assert (log.after["channel"], log.after["paid_channel"]) == ("CASH", "WALLET")
        old = {**body, "payment_id": str(pays["CASH"].payment_id), "line_ids": []}
        s.add(
            IdempotencyRecord(
                id=uuid.uuid4(),
                scope=f"txn.refund:{MANAGER.actor_id}",
                key="old",
                request_hash=request_hash({"id": str(oid), **old}),
                response_status=200,
                response_body={"refund_id": str(out.refunds[0].id)},
            )
        )
    async with client(MANAGER) as c:
        r = await c.post(url, json=old, headers={"Idempotency-Key": "old"})
        assert r.status_code == 200, r.text
        assert r.json()["refunded_fen"] == 300


async def test_gift_membership_ends():
    """AC-06：储值代买的会员卡，付款人注销后线下退款，会员卡终止。"""
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    product = await make_product("month", cfg())
    await set_wallet(
        tiers=[{"amount_fen": product.price_fen, "bonus_fen": 0}], pay_discount_pct=100
    )
    await topup(alice, product.price_fen)
    async with UnitOfWork() as s:
        order = await sales.create_membership_order(
            s, product.id, user_id=bob.user_id, actor=MANAGER
        )
    async with UnitOfWork() as s:
        await sales.pay_with_wallet(s, order.id, payer_user_id=alice.user_id, actor=alice)  # type: ignore[arg-type]
    await leave(alice)
    o = await option(order.id)
    assert o is not None and o.offline_only
    await offline(order.id, o.payment_id, o.refundable_fen)
    async with UnitOfWork() as s:
        m = (
            await s.execute(select(Membership).where(Membership.user_id == bob.user_id))
        ).scalar_one()
        assert m.status == "REFUNDED"
        assert (await s.get(AppUser, bob.user_id)) is not None
