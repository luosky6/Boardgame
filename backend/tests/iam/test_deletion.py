"""S39 注销前把钱和未完成的事处理完：S39-AC-01~05。都走正式应用入口，检查由 app.main 登记。"""

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam.schemas import RentalIn
from app.gam.service import rentals
from app.iam import service as iam
from app.iam.models import AppUser, Role, Staff, WechatIdentity
from app.iam.schemas import StaffUpdate
from app.iam.service import staff as staff_service
from app.mbr.models import Membership
from app.mbr.service import memberships, wallet
from app.rsv.schemas import PartyIn, ReservationIn
from app.rsv.service import parties, reservations
from app.ses import service as ses
from app.ses.schemas import CloseSeatsIn, CustomerBindIn
from app.txn.adapters.pay import MockPayProvider, PayRequest
from app.txn.models import SalesOrder
from app.txn.schemas import OfflinePaymentIn
from app.txn.service import orders, pay, refunds, sales
from tests.gam.helpers import make_copy, make_world
from tests.gam.test_rentals import drain, give_back, rent
from tests.gam.test_rentals import settings as rental_settings
from tests.iam.helpers import make_staff
from tests.mbr.helpers import buy, cfg, make_product, pay_offline, quote, set_wallet, topup
from tests.plt.helpers import client
from tests.rsv.test_parties import create as new_party
from tests.rsv.test_parties import join, leave
from tests.rsv.test_reservations import cancel as cancel_reservation
from tests.rsv.test_reservations import create as reserve
from tests.rsv.test_reservations import settings as rsv_settings
from tests.ses.helpers import CLERK, customer, identity_code, register, self_bind
from tests.txn.helpers import MANAGER, item, setup_pricing
from tests.txn.test_pay import _callback
from tests.txn.test_refund_sweep import FakeProvider, _pay_wechat, provider  # noqa: F401
from tests.txn.test_refunds import do_refund

pytestmark = pytest.mark.asyncio


async def blocked(p: Principal) -> list[str]:
    """申请注销，返回被拦下的说明码；空列表 = 已注销。"""
    async with client(p) as c:
        r = await c.post("/api/v1/iam/me/deletion", headers={"Idempotency-Key": str(uuid.uuid4())})
    if r.status_code == 204:
        async with UnitOfWork() as s:
            user = await s.get(AppUser, p.user_id)
            wx = await s.scalar(select(WechatIdentity).where(WechatIdentity.user_id == p.user_id))
        assert user is not None and user.status == "DELETED" and wx is None
        assert user.nickname is None and user.phone_enc is None and user.phone_masked is None
        return []
    assert r.status_code == 409 and r.json()["code"] == "IAM_DELETION_BLOCKED", r.text
    d = r.json()["details"]
    assert len(d["reasons"]) == len(d["reason_items"]) and all(d["reasons"])
    async with UnitOfWork() as s:
        user = await s.get(AppUser, p.user_id)
        assert user is not None and user.status == "ACTIVE" and user.deleted_at is None
    return sorted(i["code"] for i in d["reason_items"])


async def adjust(p: Principal, bucket: str, fen: int) -> None:
    async with UnitOfWork() as s:
        assert p.user_id is not None
        await wallet.adjust(
            s, p.user_id, bucket=bucket, amount_fen=fen, reason="测试", actor=MANAGER
        )


async def the_order(order_id: uuid.UUID) -> SalesOrder:
    async with UnitOfWork() as s:
        o = await s.get(SalesOrder, order_id)
        assert o is not None
        return o


async def test_wallet_blocks_until_cleared():
    """AC-01、04：有余额不能注销，只有赠送也不行；清零后可以。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 3000}])
    o = await topup(alice, 30000)
    assert await blocked(alice) == ["MBR_WALLET_LEFT"]
    async with UnitOfWork() as s:
        assert (await wallet.balance(s, alice.user_id)).total_fen == 33000  # type: ignore[arg-type]
    await adjust(alice, "PRINCIPAL", -30000)
    assert await blocked(alice) == ["MBR_WALLET_LEFT"]
    await adjust(alice, "BONUS", -3000)
    assert await blocked(alice) == []
    after = await the_order(o.id)
    assert (after.status, after.paid_fen, after.bill_to_user_id) == ("PAID", 30000, alice.user_id)


async def test_membership_blocks_until_expired_or_refunded():
    """AC-01、04：有效卡和还没开始的续费卡都拦；退掉或到期后可以。"""
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    card = await make_product("M", cfg())
    first = await buy(alice, card.id)
    second = await buy(alice, card.id)
    await do_refund(first.id, first.payments[0].id, first.payments[0].amount_fen)
    assert await blocked(alice) == ["MBR_CARD_VALID"]  # 只剩还没开始的续费卡
    await do_refund(second.id, second.payments[0].id, second.payments[0].amount_fen)
    assert await blocked(alice) == []
    await buy(bob, card.id)
    assert await blocked(bob) == ["MBR_CARD_VALID"]
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=31)))
    assert await blocked(bob) == []


async def test_debt_and_playing():
    """AC-01、04：计时中、转成欠款都拦；付清后可以。"""
    t = await setup_pricing()
    alice = await customer("alice")
    sess = await register(t.ids["T001"], 1, [await identity_code(alice)])
    assert await blocked(alice) == ["SES_PLAYING"]
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    async with UnitOfWork() as s:
        await ses.close_with_debt(
            s, CloseSeatsIn(seat_ids=[sess.seats[0].id], reason="先走了"), actor=MANAGER
        )
    async with UnitOfWork() as s:
        [debt] = await orders.list_debts(s, alice.user_id)  # type: ignore[arg-type]
    assert await blocked(alice) == ["TXN_DEBT"]
    await pay_offline(debt.id, debt.total_fen)
    assert await blocked(alice) == []


async def test_open_order_blocks_until_expired():
    """AC-02：没付清也没过期的订单先拦下；过期后可以。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
    async with UnitOfWork() as s:
        await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    assert await blocked(alice) == ["TXN_ORDER_OPEN"]
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    assert await blocked(alice) == []


async def test_deposit_refund_and_reservation(provider: FakeProvider):  # noqa: F811
    """AC-02、03、04：预约和押金一起列出；取消后押金在退，拦到退款完成。"""
    await setup_pricing()
    await rsv_settings(deposit_fen=5000)
    alice = await customer("alice")
    r = await reserve(alice, hours=5)
    assert await blocked(alice) == ["RSV_UPCOMING", "TXN_ORDER_OPEN"]
    assert r.deposit_order_id is not None
    await _pay_wechat(await the_order(r.deposit_order_id), alice)
    await drain()
    assert await blocked(alice) == ["RSV_UPCOMING", "TXN_DEPOSIT_HELD"]
    await cancel_reservation(r.id, alice)
    await drain()
    assert await blocked(alice) == ["TXN_REFUND_PENDING"]
    rid = provider.submitted[-1]
    provider.results[rid] = "SUCCEEDED"
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    async with UnitOfWork() as s:
        await refunds.sweep_pending(s)
    assert await blocked(alice) == []


async def test_party_blocks_organizer_and_member():
    """AC-02：发起人和加入的人都拦；退出后可以。"""
    await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    p = await new_party(alice)
    await join(p.id, bob)
    assert await blocked(alice) == ["RSV_PARTY_ACTIVE"]
    assert await blocked(bob) == ["RSV_PARTY_ACTIVE"]
    await leave(p.id, bob)
    assert await blocked(bob) == []


async def test_rental_blocks_until_returned():
    """AC-02、04：租借没归还不能注销。"""
    await setup_pricing()
    world = await make_world()
    await rental_settings(deposit_fen=0, rent_fen_per_day=0)
    alice = await customer("alice")
    r = await rent(alice, (await make_copy(world))[2].id)
    assert await blocked(alice) == ["GAM_RENTAL_OPEN"]
    await give_back(r)
    assert await blocked(alice) == []


Op = Callable[[AsyncSession], Awaitable[Any]]


async def _ops(kind: str, alice: Principal) -> Op:
    """准备好前置数据，返回一个会让 alice 不能注销的操作。"""
    if kind == "topup_order":
        await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
        return lambda s: sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    if kind == "wallet_adjust":
        uid = alice.user_id
        assert uid is not None
        return lambda s: wallet.adjust(
            s, uid, bucket="PRINCIPAL", amount_fen=100, reason="补", actor=MANAGER
        )
    if kind == "reservation":
        data = ReservationIn(start_at=clock.now() + timedelta(hours=5), minutes=120, party_size=2)
        return lambda s: reservations.create(s, data, actor=alice)
    if kind == "party":
        pdata = PartyIn(
            start_at=clock.now() + timedelta(hours=5), minutes=120, min_size=2, max_size=4
        )
        return lambda s: parties.create(s, pdata, actor=alice)
    if kind == "party_join":
        p = await new_party(await customer("host"))
        return lambda s: parties.join(s, p.id, actor=alice)
    assert kind == "rental"
    world = await make_world()
    await rental_settings(deposit_fen=0, rent_fen_per_day=0)
    copy_id, code = (await make_copy(world))[2].id, await identity_code(alice)
    rdata = RentalIn(copy_id=copy_id, identity_code=code, days=1)
    return lambda s: rentals.create(s, rdata, actor=CLERK)


CODES = {
    "topup_order": "TXN_ORDER_OPEN",
    "wallet_adjust": "MBR_WALLET_LEFT",
    "reservation": "RSV_UPCOMING",
    "party": "RSV_PARTY_ACTIVE",
    "party_join": "RSV_PARTY_ACTIVE",
    "rental": "GAM_RENTAL_OPEN",
}
KINDS = list(CODES)


async def _waits(task: asyncio.Task[Any]) -> None:
    done, _ = await asyncio.wait({task}, timeout=0.4)
    assert not done, "另一边还没提交，应当等待"


@pytest.mark.parametrize("kind", KINDS)
async def test_operation_first_then_deletion_blocked(kind: str):
    """AC-05：操作还没提交时申请注销，要等它完成，然后被拦下。"""
    await setup_pricing()
    alice = await customer("alice")
    op = await _ops(kind, alice)
    async with UnitOfWork() as s:
        await op(s)
        await s.flush()
        task = asyncio.create_task(blocked(alice))
        await _waits(task)
    assert await task == [CODES[kind]]


@pytest.mark.parametrize("kind", KINDS)
async def test_deletion_first_then_operation_rejected(kind: str):
    """AC-05：注销还没提交时来的操作要等，注销成功后被拒绝。"""
    await setup_pricing()
    alice = await customer("alice")
    op = await _ops(kind, alice)

    async def run() -> str:
        try:
            async with UnitOfWork() as s:
                await op(s)
        except AppError as e:
            return e.code
        return "OK"

    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=alice) == []
        task = asyncio.create_task(run())
        await _waits(task)
    # 租借靠会员码认人，注销后会员码失效
    assert await task in ("IAM_USER_DELETED", "IAM_IDENTITY_CODE_EXPIRED")


async def test_payment_and_bind_race():
    """AC-05：付款入账、本人绑定玩家正在进行时，注销要等并被拦下。"""
    t = await setup_pricing()
    alice, bob = await customer("alice"), await customer("bob")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
    async with UnitOfWork() as s:
        o = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    async with UnitOfWork() as s:
        await orders.record_offline_payment(
            s, o.id, OfflinePaymentIn(channel="CASH", amount_fen=30000), actor=CLERK
        )
        task = asyncio.create_task(blocked(alice))
        await _waits(task)
    assert await task == ["MBR_WALLET_LEFT"]
    first = (await register(t.ids["T002"], 1)).seats[0]
    async with UnitOfWork() as s:
        await ses.bind_by_customer(
            s, t.tokens["T002"], CustomerBindIn(seat_id=first.id), principal=bob
        )
        task = asyncio.create_task(blocked(bob))
        await _waits(task)
    assert await task == ["SES_PLAYING"]
    bob = await customer("bob2")
    seat = (await register(t.ids["T001"], 1)).seats[0]
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=bob) == []
        bind = asyncio.create_task(self_bind(t.tokens["T001"], bob, seat.id))
        await _waits(bind)
    with pytest.raises(AppError) as e:
        await bind
    assert e.value.code == "IAM_USER_DELETED"


async def test_accounts_deleted_before_the_fix():
    """以前带着租借、余额注销的账号：仍能归还并记费用、清零余额，不能再加钱。"""
    await setup_pricing()
    world = await make_world()
    await rental_settings(deposit_fen=0, rent_fen_per_day=500)
    alice = await customer("alice")
    r = await rent(alice, (await make_copy(world))[2].id)
    await adjust(alice, "PRINCIPAL", 1000)
    async with UnitOfWork() as s:
        user = await s.get(AppUser, alice.user_id)
        assert user is not None
        user.status, user.deleted_at = "DELETED", clock.now()
    await give_back(r)
    async with UnitOfWork() as s:
        assert len(await orders.list_debts(s, alice.user_id)) == 1  # type: ignore[arg-type]
    await adjust(alice, "PRINCIPAL", -1000)
    with pytest.raises(AppError) as e:
        await adjust(alice, "PRINCIPAL", 1000)
    assert e.value.code == "IAM_USER_DELETED"


async def test_suspended_card_cannot_come_back():
    """§2 第 3 项：停用的卡不拦注销；注销后不能再恢复。"""
    await setup_pricing()
    alice = await customer("alice")
    await buy(alice, (await make_product("M", cfg())).id)
    async with UnitOfWork() as s:
        mid = await s.scalar(select(Membership.id))
        assert mid is not None
        await memberships.suspend(s, mid, "测试", actor=MANAGER)
    assert await blocked(alice) == []
    with pytest.raises(AppError) as e:
        async with UnitOfWork() as s:
            await memberships.resume(s, mid, "测试", actor=MANAGER)
    assert e.value.code == "IAM_USER_DELETED"


async def test_paying_while_quote_expires(monkeypatch: pytest.MonkeyPatch):
    """§2 第 4 项：等平台下单时报价过期，注销要等，并因正在支付被拦下。"""
    await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
    async with UnitOfWork() as s:
        o = await sales.create_topup_order(s, 30000, user_id=None, actor=alice)
    assert o.quote_expires_at is not None

    class Slow(MockPayProvider):
        def create(self, req: PayRequest) -> dict[str, Any]:
            time.sleep(1.2)
            return super().create(req)

    monkeypatch.setattr(pay, "get_provider", lambda: Slow())

    async def go() -> uuid.UUID:
        async with UnitOfWork() as s:
            return (await pay.initiate(s, o.pay_code, user=alice)).payment_id

    clock.set_clock(clock.FrozenClock(o.quote_expires_at - timedelta(seconds=1)))
    paying = asyncio.create_task(go())
    await asyncio.sleep(0.4)
    clock.set_clock(clock.FrozenClock(o.quote_expires_at + timedelta(seconds=1)))
    assert await blocked(alice) == ["TXN_ORDER_OPEN"]
    assert await _callback(await paying, 30000)
    assert await blocked(alice) == ["MBR_WALLET_LEFT"]


async def test_overpaid_then_refunded():
    """§2 第 4、5 项：付了一部分要先付清；迟到的回调造成多收，退完就能注销。"""
    await setup_pricing()
    alice = await customer("alice")
    card = await make_product("M", cfg())
    async with UnitOfWork() as s:
        o = await sales.create_membership_order(s, card.id, user_id=None, actor=alice)
    async with UnitOfWork() as s:
        init = await pay.initiate(s, o.pay_code, user=alice)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=6)))
    async with UnitOfWork() as s:
        await pay.settle_overdue(s, init.payment_id)
    await pay_offline(o.id, 4000)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=1)))
    assert await blocked(alice) == ["TXN_ORDER_OPEN"]
    await _callback(init.payment_id, o.total_fen)
    assert await blocked(alice) == ["TXN_REFUND_PENDING"]
    async with UnitOfWork() as s:
        options = (await refunds.refund_options(s, o.id)).options
    for x in options:
        await do_refund(o.id, x.payment_id, x.refundable_fen)
    assert await blocked(alice) == []


async def test_forfeited_deposit_does_not_block():
    """§2 第 6 项：押金被没收后不再拦。"""
    await setup_pricing()
    await rsv_settings(deposit_fen=5000)
    alice = await customer("alice")
    r = await reserve(alice, hours=5)
    assert r.deposit_order_id is not None
    await pay_offline(r.deposit_order_id, 5000)
    await drain()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=8)))
    async with UnitOfWork() as s:
        await reservations.sweep(s)
    await drain()
    assert (await the_order(r.deposit_order_id)).forfeited_at is not None
    assert await blocked(alice) == []


async def test_refund_waits_for_deletion():
    """§3：退款登记和注销互斥，不会从两项检查之间漏过去。"""
    await setup_pricing()
    alice = await customer("alice")
    o = await buy(alice, (await make_product("M", cfg())).id)
    async with UnitOfWork() as s:
        await iam.hold_user(s, alice.user_id)  # type: ignore[arg-type]
        await do_refund(o.id, o.payments[0].id, o.payments[0].amount_fen)  # 共享锁互不影响
    async with UnitOfWork() as s:
        await s.get(AppUser, alice.user_id, with_for_update=True)
        task = asyncio.create_task(do_refund(o.id, o.payments[0].id, 1))
        await _waits(task)
    with pytest.raises(AppError) as e:
        await task
    assert e.value.code == "TXN_REFUND_TOO_MUCH"


@pytest.mark.parametrize("what", ["phone", "staff"])
async def test_deletion_first_then_phone_or_staff(what: str):
    """§3：注销还没提交时来的手机号、加员工，注销后都不能写进去。"""
    alice = await customer("alice")
    async with UnitOfWork() as s:
        role_id = (await iam.ensure_preset_roles(s))["staff"]

    async def run() -> None:
        async with UnitOfWork() as s:
            if what == "phone":
                await iam.set_phone(s, "mock-phone:13800138000", principal=alice)
                return
            user, role = await s.get(AppUser, alice.user_id), await s.get(Role, role_id)
            assert user is not None and role is not None
            await staff_service._bind(s, user, role, "x", actor=MANAGER, action="iam.staff.add")

    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=alice) == []
        task = asyncio.create_task(run())
        await _waits(task)
    with pytest.raises(AppError) as e:
        await task
    assert e.value.code == "IAM_USER_DELETED"
    async with UnitOfWork() as s:
        user = await s.get(AppUser, alice.user_id)
        assert user is not None and user.phone_enc is None and user.phone_masked is None
        assert await s.scalar(select(Staff.id).where(Staff.user_id == alice.user_id)) is None


async def test_disabled_staff_deleted_cannot_be_restored():
    """§3：停用的员工注销后，店长不能再把他改回在职。"""
    _, boss = await make_staff("boss", "manager")
    _, p = await make_staff("alice")

    async def to(status: str) -> None:
        async with UnitOfWork() as s:
            x = await s.scalar(select(Staff).where(Staff.user_id == p.user_id))
            assert x is not None
            data = StaffUpdate(
                display_name=x.display_name, role_id=x.role_id, status=status, version=x.version
            )
            await iam.update_staff(s, x.id, data, actor=boss)

    assert await blocked(p) == ["IAM_STAFF_ACTIVE"]
    await to("DISABLED")
    await to("ACTIVE")
    await to("DISABLED")
    assert await blocked(p) == []
    with pytest.raises(AppError) as e:
        await to("ACTIVE")
    assert e.value.code == "IAM_USER_DELETED"


async def test_wallet_payment_not_refunded_after_deletion():
    """AC-07：付款人注销后，储值付的那笔不能退回储值，什么都不改；现金付的那笔照常能退。"""
    t = await setup_pricing()
    alice = await customer("alice")
    await set_wallet(tiers=[{"amount_fen": 1000, "bonus_fen": 0}], pay_discount_pct=100)
    o = await quote(item(t.ids["T001"], 300))
    await topup(alice, 1000)
    async with UnitOfWork() as s:
        out = await sales.pay_with_wallet(s, o.id, payer_user_id=alice.user_id, actor=alice)  # type: ignore[arg-type]
    await pay_offline(o.id, out.total_fen - out.paid_fen)
    assert await blocked(alice) == []
    async with UnitOfWork() as s:
        pays = {x.channel: x for x in (await refunds.refund_options(s, o.id)).options}
    with pytest.raises(AppError) as e:
        await do_refund(o.id, pays["WALLET"].payment_id, 1000)
    assert e.value.code == "TXN_REFUND_USER_DELETED"
    async with UnitOfWork() as s:
        assert (await wallet.balance(s, alice.user_id)).total_fen == 0  # type: ignore[arg-type]
    after = await the_order(o.id)
    assert (after.status, after.refunded_fen) == ("PAID", 0)
    await do_refund(o.id, pays["CASH"].payment_id, 100)
    assert (await the_order(o.id)).refunded_fen == 100
