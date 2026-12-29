"""S44：桌位有没结账的玩家时不能改桌型；桌型没有价格时不能给桌位用。"""

import asyncio
import uuid
from datetime import timedelta

import pytest

import app.txn.hooks  # noqa: F401  登记桌型价格检查
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.ses import service
from app.ses.schemas import RegisterIn, RemoveIn
from app.str import service as str_service
from app.str.schemas import TableIn, TableTypeIn, TableUpdate
from app.txn.pricing import PricingConfig
from app.txn.schemas import PricingVersionIn, PublishIn
from app.txn.service import pricing
from tests.ses.helpers import CLERK, error, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.ses.test_moves import _move
from tests.txn.helpers import MANAGER, config, setup_pricing


async def new_type(code: str = "VIP") -> uuid.UUID:
    async with UnitOfWork() as s:
        t = await str_service.create_table_type(
            s, TableTypeIn(code=code, name=code, sort=9), actor=MANAGER
        )
    return t.id


def config_for(types: list[str]) -> PricingConfig:
    one = config(types[0]).model_dump(mode="json")
    for day in one["rates"].values():
        day.update({x: day[types[0]] for x in types})
    return PricingConfig.model_validate(one)


async def publish(*, after: timedelta = timedelta(0)) -> None:
    """发布一版包含现有全部桌型的价格。"""
    async with UnitOfWork() as s:
        types = [str(t.id) for t in await str_service.list_table_types(s)]
        v = await pricing.create_version(
            s, PricingVersionIn(name="新价格", config=config_for(types)), actor=MANAGER
        )
        await pricing.publish_version(
            s, v.id, PublishIn(effective_from=clock.now() + after, version=v.version), actor=MANAGER
        )


async def change(table_id: uuid.UUID, type_id: uuid.UUID | None = None, **kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        t = await str_service.get_table(s, table_id)
        data = {k: getattr(t, k) for k in TableUpdate.model_fields} | kw
        if type_id:
            data["table_type_id"] = type_id
        return await str_service.update_table(s, table_id, TableUpdate(**data), actor=MANAGER)


async def pay_all(co) -> None:  # type: ignore[no-untyped-def]
    await _cash(co.order.id, co.order.due_fen)
    await drain()


async def type_of(table_id: uuid.UUID) -> uuid.UUID:
    async with UnitOfWork() as s:
        return (await str_service.get_table(s, table_id)).table_type_id


async def test_blocked_while_playing_or_quoted():
    """AC-01"""
    t = await setup_pricing()
    vip = await new_type()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    await publish()
    old = await type_of(t.ids["T001"])
    out = await register(t.ids["T001"], 2)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    assert (await error(change(t.ids["T001"], vip))).code == "STR_TABLE_TYPE_IN_USE"
    assert await type_of(t.ids["T001"]) == old
    assert (await change(t.ids["T001"], name="靠窗", capacity=9)).capacity == 9
    co = await _start([out.seats[0].id])
    async with UnitOfWork() as s:
        await service.remove_seats(
            s, RemoveIn(seat_ids=[out.seats[1].id], reason="错"), actor=CLERK
        )
    assert (await error(change(t.ids["T001"], vip))).code == "STR_TABLE_TYPE_IN_USE"
    await pay_all(co)
    assert (await change(t.ids["T001"], vip)).table_type_id == vip


async def test_blocked_by_moved_player():
    """AC-02：换走的玩家没结账，原桌不能改。"""
    t = await setup_pricing()
    vip = await new_type()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    await publish()
    out = await register(t.ids["T001"], 1)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    await _move(t.ids["T002"], out.seats[0].id)
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(hours=1)))
    for code in ("T001", "T002"):
        assert (await error(change(t.ids[code], vip))).code == "STR_TABLE_TYPE_IN_USE"
    await pay_all(await _start([out.seats[0].id]))
    for code in ("T001", "T002"):
        await change(t.ids[code], vip)


async def test_type_needs_price():
    """AC-03"""
    t = await setup_pricing()
    vip = await new_type()
    fresh = TableIn(code="T099", name=None, short_name=None, capacity=4, table_type_id=vip)

    async def create() -> None:
        async with UnitOfWork() as s:
            await str_service.create_table(s, fresh, actor=MANAGER)

    assert (await error(change(t.ids["T001"], vip))).code == "STR_TABLE_TYPE_NOT_PRICED"
    assert (await error(create())).code == "STR_TABLE_TYPE_NOT_PRICED"
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    await publish(after=timedelta(days=2))  # 以后才生效的价格有，现行的还没有
    assert (await error(change(t.ids["T001"], vip))).code == "STR_TABLE_TYPE_NOT_PRICED"
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(days=3)))
    await change(t.ids["T001"], vip)
    await create()
    # 现行价格有，以后生效的缺
    await publish(after=timedelta(days=1))
    late = await new_type("LATE")
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    assert (await error(change(t.ids["T002"], late))).code == "STR_TABLE_TYPE_NOT_PRICED"


async def test_change_and_register_race():
    """AC-04：两边排队，结果一致。"""
    t = await setup_pricing()
    vip = await new_type()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    await publish()
    # 入桌先拿到锁、还没提交时，改桌型要等它
    entered, go = asyncio.Event(), asyncio.Event()

    async def seat() -> None:
        async with UnitOfWork() as s:
            await service.register_players(
                s, t.ids["T001"], RegisterIn(count=1, identity_codes=[]), actor=CLERK
            )
            entered.set()
            await go.wait()

    a = asyncio.create_task(seat())
    await entered.wait()
    b = asyncio.create_task(change(t.ids["T001"], vip))
    await asyncio.sleep(0.5)
    assert not b.done()
    go.set()
    await a
    with pytest.raises(AppError) as e:
        await b
    assert e.value.code == "STR_TABLE_TYPE_IN_USE"
