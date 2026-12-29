"""S44：桌位有没结账的玩家时不能改桌型；桌型没有价格时不能给桌位用。"""

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import update

import app.txn.hooks  # noqa: F401  登记桌型价格检查
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.ses import service
from app.ses.schemas import CorrectStartIn, RegisterIn, RemoveIn
from app.str import service as str_service
from app.str.models import StoreTable
from app.str.schemas import TableIn, TableTypeIn, TableUpdate
from app.txn.pricing import PricingConfig
from app.txn.schemas import PricingVersionIn, PublishIn
from app.txn.service import pricing
from tests.ses.helpers import CLERK, error, make_tables, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.ses.test_moves import _move
from tests.txn.helpers import HOURLY, MANAGER, config, setup_pricing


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


def later(**kw: int) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(**kw)))


async def quoted(seat_id: uuid.UUID) -> int:
    return (await _start([seat_id])).order.total_fen


async def test_start_version_without_type():
    """AC-06：玩家开始后才有价格的桌型，换过去、改开始时间都不行，原玩家仍能结账。"""
    t = await setup_pricing()
    a = await register(t.ids["T001"], 1)
    began = clock.now()
    vip = await new_type()
    later(minutes=1)
    await publish()
    await change(t.ids["T002"], vip)
    later(minutes=59)
    assert (await error(_move(t.ids["T002"], a.seats[0].id))).code == "TXN_START_NOT_PRICED"
    b = await register(t.ids["T002"], 1)

    async def correct(at: datetime) -> None:
        async with UnitOfWork() as s:
            await service.correct_start(
                s,
                CorrectStartIn(seat_ids=[b.seats[0].id], started_at=at, reason="早到"),
                actor=CLERK,
            )

    assert (await error(correct(began))).code == "TXN_START_NOT_PRICED"
    await correct(began + timedelta(minutes=1))
    assert await quoted(a.seats[0].id) == HOURLY
    assert await quoted(b.seats[0].id) > 0


async def test_register_needs_price():
    """AC-06：以前留下的、桌型没有价格的桌位不能入桌。"""
    t = await setup_pricing()
    vip = await new_type()
    async with UnitOfWork() as s:
        await s.execute(
            update(StoreTable).where(StoreTable.id == t.ids["T001"]).values(table_type_id=vip)
        )
    assert (await error(register(t.ids["T001"], 1))).code == "TXN_TABLE_NOT_PRICED"
    later(minutes=1)
    await publish()
    await register(t.ids["T001"], 1)


async def test_middle_table_and_cancel():
    """AC-01、AC-02：多次换桌时中间那桌也不能改；取消结账后仍不能改；付清后可以改。"""
    t = await setup_pricing("T001", "T002", "T003")
    vip = await new_type()
    later(minutes=1)
    await publish()
    seat = (await register(t.ids["T001"], 1)).seats[0].id
    for code in ("T002", "T003"):
        later(minutes=30)
        await _move(t.ids[code], seat)
    later(minutes=30)
    co = await _start([seat])
    assert co.order.total_fen == HOURLY * 3 // 2  # 全程按原桌型
    async with UnitOfWork() as s:
        await service.cancel_checkout(s, co.id, actor=CLERK)
    for code in ("T001", "T002", "T003"):
        assert (await error(change(t.ids[code], vip))).code == "STR_TABLE_TYPE_IN_USE"
    await pay_all(await _start([seat]))
    await change(t.ids["T002"], vip)


@pytest.mark.parametrize("moving", [False, True])
async def test_change_first_then_enter(moving: bool):
    """AC-04：改桌型先拿到锁时，入桌、换桌要等它。"""
    t = await setup_pricing()
    vip = await new_type()
    later(minutes=1)
    await publish()
    old = await type_of(t.ids["T001"])
    seat = (await register(t.ids["T002"], 1)).seats[0].id
    holding, go = asyncio.Event(), asyncio.Event()

    async def edit() -> None:
        async with UnitOfWork() as s:
            row = await str_service.get_table(s, t.ids["T001"])
            data = {k: getattr(row, k) for k in TableUpdate.model_fields} | {"table_type_id": vip}
            await str_service.update_table(s, row.id, TableUpdate(**data), actor=MANAGER)
            holding.set()
            await go.wait()

    a = asyncio.create_task(edit())
    await holding.wait()
    b = asyncio.create_task(
        _move(t.ids["T001"], seat) if moving else register(t.ids["T001"], 1)  # type: ignore[arg-type]
    )
    await asyncio.sleep(0.5)
    assert not b.done()
    go.set()
    await a
    await b
    assert await type_of(t.ids["T001"]) == vip
    assert (await error(change(t.ids["T001"], old))).code == "STR_TABLE_TYPE_IN_USE"


async def test_stuck_player_can_go_back():
    """AC-06：以前已经换到缺价桌的玩家，可以换回去，把开始时间改晚后能结账。"""
    t = await setup_pricing()
    out = await register(t.ids["T001"], 1)
    seat = out.seats[0].id
    later(minutes=10)
    await _move(t.ids["T002"], seat)
    vip = await new_type()
    async with UnitOfWork() as s:
        await s.execute(
            update(StoreTable).where(StoreTable.id == t.ids["T002"]).values(table_type_id=vip)
        )
    later(minutes=10)
    assert (await error(_start([seat]))).code == "TXN_NO_PRICING"
    await _move(t.ids["T001"], seat)
    back = clock.now()
    later(minutes=60)
    async with UnitOfWork() as s:
        data = CorrectStartIn(seat_ids=[seat], started_at=back, reason="重算")
        await service.correct_start(s, data, actor=CLERK)
    assert await quoted(seat) == HOURLY


async def test_store_without_pricing_unaffected():
    """AC-06：没发布过价格的门店照常入桌、换桌、改开始时间。"""
    t = await make_tables("T001", "T002")
    began = clock.now()
    later(minutes=10)
    seat = (await register(t.ids["T001"], 1)).seats[0].id
    await _move(t.ids["T002"], seat)
    async with UnitOfWork() as s:
        data = CorrectStartIn(seat_ids=[seat], started_at=began, reason="早到")
        await service.correct_start(s, data, actor=CLERK)
