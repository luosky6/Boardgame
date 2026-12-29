"""S5a 订单：报价、过期、线下分笔收款、改价、作废、欠款（S5a-AC-07、10、11 的 TXN 部分）。"""

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.plt.models import AuditLog, Outbox
from app.txn.models import Payment
from app.txn.schemas import AdjustIn, OfflinePaymentIn, PricingVersionIn, PublishIn
from app.txn.service import orders, pricing
from tests.plt.helpers import client, count
from tests.ses.helpers import error
from tests.txn.helpers import CASHIER, HOURLY, MANAGER, config, item, setup_pricing


async def _quote(table_id: uuid.UUID, *minutes: int):
    async with UnitOfWork() as s:
        return await orders.quote(
            s,
            checkout_id=uuid.uuid4(),
            items=[item(table_id, m) for m in minutes],
            actor=CASHIER,
        )


async def _pay(order_id: uuid.UUID, amount: int, who=CASHIER):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await orders.record_offline_payment(
            s, order_id, OfflinePaymentIn(channel="CASH", amount_fen=amount), actor=who
        )


async def _event_count(type_: str) -> int:
    async with UnitOfWork() as s:
        rows = await s.execute(select(Outbox.id).where(Outbox.event_type == type_))
        return len(rows.all())


async def test_quote_one_line_per_seat_and_expiry():
    t = await setup_pricing()
    out = await _quote(t.ids["T001"], 90, 30)
    assert [line.amount_fen for line in out.lines] == [HOURLY * 3 // 2, HOURLY]  # 30 分钟按起步
    assert out.total_fen == out.due_fen == HOURLY * 5 // 2
    assert out.code.endswith("-0001") and out.quote_expires_at == clock.now() + timedelta(
        minutes=10
    )
    assert (await _quote(t.ids["T001"], 60)).code.endswith("-0002")
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=10)))
    e = await error(_pay(out.id, 100))
    assert e.code == "TXN_QUOTE_EXPIRED"


async def test_partial_offline_payments_then_paid():
    """S5a-AC-07：分两笔付清；第一笔后不再过期、不能作废。"""
    t = await setup_pricing()
    out = await _quote(t.ids["T001"], 100)  # 2000
    assert out.total_fen == 2000
    assert (await error(_pay(out.id, 2001))).code == "TXN_AMOUNT_INVALID"
    after = await _pay(out.id, 800)
    assert (after.status, after.due_fen) == ("QUOTED", 1200)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    async with UnitOfWork() as s:
        assert not (await orders.get_order(s, out.id)).expired
    async with UnitOfWork() as s:
        e = await error(orders.void_order(s, out.id, actor=CASHIER, reason="x"))
    assert e.code == "TXN_ORDER_HAS_PAYMENT"
    done = await _pay(out.id, 1200)
    assert (done.status, done.paid_fen, len(done.payments)) == ("PAID", 2000, 2)
    assert await _event_count("ORDER_PAID") == 1
    assert (await error(_pay(out.id, 1))).code == "TXN_ORDER_NOT_PAYABLE"


async def test_s37_offline_payment_replay():
    """S37-AC-05、08：同一个键重放仍是一笔；换键收相同金额是新的一笔；同键改金额报冲突。"""
    t = await setup_pricing()
    out = await _quote(t.ids["T001"], 100)  # 2000
    url = f"/api/v1/txn/orders/{out.id}/offline-payments"
    body = {"channel": "CASH", "amount_fen": 500}
    async with client(CASHIER) as c:
        first = await c.post(url, json=body, headers={"Idempotency-Key": "p1"})
        assert first.status_code == 200, first.text
        rows = await count(Payment), await count(AuditLog), await count(Outbox)
        again = await c.post(url, json=body, headers={"Idempotency-Key": "p1"})
        assert again.json() == first.json()
        assert (await count(Payment), await count(AuditLog), await count(Outbox)) == rows
        changed = await c.post(
            url, json={**body, "amount_fen": 600}, headers={"Idempotency-Key": "p1"}
        )
        assert changed.json()["code"] == "PLT_IDEMPOTENCY_CONFLICT"
        more = await c.post(url, json=body, headers={"Idempotency-Key": "p2"})
        assert (more.json()["paid_fen"], more.json()["due_fen"]) == (1000, 1000)


async def test_adjust_discount_round_off_waive_and_permissions():
    """S5a-AC-10：改价是单独一行，原行不变；无权限 403；免单直接 PAID。"""
    t = await setup_pricing()
    out = await _quote(t.ids["T001"], 100)  # 2000
    async with UnitOfWork() as s:
        e = await error(
            orders.adjust(
                s, out.id, AdjustIn(kind="DISCOUNT", rate_pct=90, reason="熟客"), actor=CASHIER
            )
        )
    assert e.status_code == 403
    async with UnitOfWork() as s:
        a = await orders.adjust(
            s, out.id, AdjustIn(kind="DISCOUNT", rate_pct=90, reason="熟客"), actor=MANAGER
        )
    assert (a.total_fen, a.adjust_fen, a.lines[0].amount_fen, a.lines[-1].amount_fen) == (
        1800,
        -200,
        2000,
        -200,
    )
    async with UnitOfWork() as s:
        a = await orders.adjust(
            s, out.id, AdjustIn(kind="ROUND_OFF", amount_fen=300, reason="抹零"), actor=MANAGER
        )
    assert a.total_fen == 1500
    # S22：订单行带说明模板码和参数，中文说明不变
    seat, disc, rnd = a.lines
    assert (seat.desc_code, seat.desc_params["minutes"]) == ("SEAT_TIME_FEE", 100)
    assert seat.description == f"{seat.desc_params['label']} 时长费 100 分钟"
    assert (disc.description, disc.desc_code, disc.desc_params) == (
        "打折（90%）",
        "DISCOUNT_RATE",
        {"rate": 90},
    )
    assert (rnd.description, rnd.desc_code, rnd.desc_params) == ("抹零", "ROUND_OFF", {})
    async with UnitOfWork() as s:
        e = await error(
            orders.adjust(
                s, out.id, AdjustIn(kind="ROUND_OFF", amount_fen=1600, reason="x"), actor=MANAGER
            )
        )
    assert e.code == "TXN_ADJUST_TOO_MUCH"
    other = await _quote(t.ids["T001"], 60)
    async with UnitOfWork() as s:
        w = await orders.adjust(s, other.id, AdjustIn(kind="WAIVE", reason="免单"), actor=MANAGER)
    assert (w.status, w.total_fen) == ("PAID", 0)
    assert (w.lines[-1].description, w.lines[-1].desc_code) == ("免单", "FREE_ORDER")


async def test_void_and_debt_orders():
    t = await setup_pricing()
    out = await _quote(t.ids["T001"], 60)
    async with UnitOfWork() as s:
        await orders.void_order(s, out.id, actor=CASHIER, reason="取消结账")
    async with UnitOfWork() as s:
        assert (await orders.get_order(s, out.id)).status == "VOIDED"
    user = uuid.uuid4()
    async with UnitOfWork() as s:
        assert not await orders.has_outstanding_debt(s, user)
        debts = await orders.create_debt_orders(
            s, items=[item(t.ids["T001"], 60, user)], actor=MANAGER
        )
    assert debts[0].status == "OUTSTANDING" and debts[0].bill_to_user_id == user
    async with UnitOfWork() as s:
        assert await orders.has_outstanding_debt(s, user)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=3)))
    paid = await _pay(debts[0].id, debts[0].total_fen)  # 欠款不过期
    assert paid.status == "PAID"
    async with UnitOfWork() as s:
        assert not await orders.has_outstanding_debt(s, user)
        wo = await orders.create_write_off_orders(s, items=[item(t.ids["T001"], 60)], actor=MANAGER)
    assert wo[0].status == "WRITTEN_OFF" and wo[0].due_fen == 0


async def test_no_pricing_and_version_switch():
    """S5a-AC-11：玩家按开始时刻选价格版本；没有生效版本时 409。"""
    t = await setup_pricing()
    async with UnitOfWork() as s:
        types = await pricing.list_versions(s)
        tid = next(iter(types[0].config.rates["HOLIDAY"]))
        cfg = config(tid).model_copy(deep=True)
        cfg.rates["HOLIDAY"][tid].hourly_fen = 2400
        v2 = await pricing.create_version(
            s, PricingVersionIn(name="新价", config=cfg), actor=MANAGER
        )
        await pricing.publish_version(
            s,
            v2.id,
            PublishIn(effective_from=clock.now() + timedelta(minutes=30), version=v2.version),
            actor=MANAGER,
        )
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=90)))
    old = await _quote(t.ids["T001"], 90)  # 开始于 V2 生效之前 → V1
    new = await _quote(t.ids["T001"], 60)  # 开始于 V2 生效之后 → V2
    assert old.lines[0].amount_fen == HOURLY * 3 // 2
    assert new.lines[0].amount_fen == 2400
    async with UnitOfWork() as s:
        e = await error(
            orders.quote(
                s,
                checkout_id=uuid.uuid4(),
                items=[item(t.ids["T001"], 60 * 24 * 5)],
                actor=CASHIER,
            )
        )
    assert e.code == "TXN_NO_PRICING"


async def test_pricing_publish_rules():
    await setup_pricing()
    async with UnitOfWork() as s:
        v = (await pricing.list_versions(s))[0]
        e = await error(
            pricing.publish_version(
                s, v.id, PublishIn(effective_from=clock.now(), version=v.version), actor=MANAGER
            )
        )
    assert e.code == "TXN_PRICING_PUBLISHED"
    async with UnitOfWork() as s:
        draft = await pricing.create_version(
            s,
            PricingVersionIn(name="缺桌型", config=config("not-a-type")),
            actor=MANAGER,
        )
        e = await error(
            pricing.publish_version(
                s,
                draft.id,
                PublishIn(effective_from=clock.now() + timedelta(hours=1), version=1),
                actor=MANAGER,
            )
        )
    assert e.code == "TXN_PRICING_INCOMPLETE"
    async with UnitOfWork() as s:
        e = await error(
            pricing.publish_version(
                s,
                draft.id,
                PublishIn(effective_from=clock.now() - timedelta(hours=1), version=1),
                actor=MANAGER,
            )
        )
    assert e.code == "TXN_EFFECTIVE_IN_PAST"
