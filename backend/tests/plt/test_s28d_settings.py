"""S28d 剩余写死的参数改为可配置：S28d-AC-01~08、12。集石对照见 tests/gam/test_aliases.py。"""

import asyncio
import json
import uuid
from datetime import timedelta
from typing import Any

import pytest
from alembic import command
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.agt.schemas import AgtSettings
from app.agt.service import settings as agt_settings
from app.core import clock
from app.core.db import UnitOfWork
from app.core.store import current_store_id
from app.dat.schemas import PurchaseAdviceSettings
from app.dat.service import payback
from app.dbtools import grant_runtime
from app.gam.schemas import GamSettings, MatchIn, ShowcaseSettings
from app.gam.service import matches, ratings, showcase, wishlist
from app.gam.service import settings as gam_settings
from app.ops import hooks as _ops_hooks  # noqa: F401
from app.ops.schemas import CustomerTicketIn
from app.ops.service import exceptions, tickets
from app.plt import hooks as _plt_hooks  # noqa: F401
from app.plt.adapters import group_bot
from app.plt.service import config, llm_price, notify_rules
from app.plt.service.llm_price import LlmPrice
from app.plt.service.notify_rules import NotifyRules
from app.rul.schemas import RulSettings
from app.rul.service import settings as rul_settings
from app.txn.schemas import TxnSettings
from app.txn.service import orders, pay
from app.txn.service import settings as txn_settings
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.gam.helpers import make_copy, make_world
from tests.gam.test_wishlist import _set_status
from tests.iam.helpers import make_staff
from tests.ops.test_tickets import drain, seated
from tests.plt.helpers import client
from tests.ses.helpers import T0, advance, customer, error, make_tables, register
from tests.txn.helpers import CASHIER, MANAGER, item, setup_pricing


async def put(module_put: Any, data: BaseModel) -> None:
    async with UnitOfWork() as s:
        await module_put(s, data, actor=MANAGER)


# ---------- AC-01、07 ----------


async def test_ac01_defaults_equal_old_hardcoded_values():
    async with UnitOfWork() as s:
        g = await gam_settings.get_settings(s)
        assert g.model_dump() == {
            "wishlist_max": 50,
            "wish_remind_hours": 24,
            "match_daily_max": 30,
            "rating_min_count": 3,
            "rate_prompt_hours": 12,
        }
        assert (await showcase.get_settings(s)).wish_weight == 2
        assert (await payback.get_settings(s)).unmet_weight == 2
        assert (await txn_settings.get_settings(s)).pay_timeout_minutes == 5
        p = await llm_price.get_price(s)
        assert (p.price_in, p.price_cached, p.price_out) == (2000, 40, 8000)
        n = await notify_rules.get_rules(s)
        assert set(n.ticket_types) == {"CALL", "CHECKOUT_HELP", "TEACH", "RULES"}
        assert n.exception_types is None and n.exception_to_bot("ANY")


@pytest.mark.parametrize(
    ("model", "field", "low", "high"),
    [
        (GamSettings, "wishlist_max", 1, 200),
        (GamSettings, "wish_remind_hours", 1, 168),
        (GamSettings, "match_daily_max", 1, 100),
        (GamSettings, "rating_min_count", 1, 20),
        (GamSettings, "rate_prompt_hours", 0, 72),
        (ShowcaseSettings, "wish_weight", 0, 10),
        (PurchaseAdviceSettings, "unmet_weight", 0, 10),
        (TxnSettings, "pay_timeout_minutes", 2, 30),
        (LlmPrice, "price_in", 0, 1_000_000),
    ],
)
def test_ac07_ranges(model: type[BaseModel], field: str, low: int, high: int):
    for ok in (low, high):
        assert getattr(model(**{field: ok}), field) == ok
    for bad in (low - 1, high + 1):
        with pytest.raises(ValidationError):
            model(**{field: bad})


async def test_ac07_http_and_permission():
    _, clerk = await make_staff("clerk")
    _, boss = await make_staff("boss", "manager")
    head = {"Idempotency-Key": "k"}
    async with client(boss) as c:
        r = await c.put("/api/v1/gam/settings", json={"wishlist_max": 201}, headers=head)
        assert r.status_code == 422
        assert r.json()["details"]["errors"][0]["ctx"] == {"le": 200}
        r = await c.put("/api/v1/gam/settings", json={"wishlist_max": 60}, headers=head)
        assert r.status_code == 200
        assert (await c.get("/api/v1/gam/settings")).json()["wishlist_max"] == 60
        r = await c.put("/api/v1/plt/llm-price", json={"price_in": 3000}, headers=head)
        assert r.status_code == 200
        assert (await c.get("/api/v1/plt/llm-price")).json()["price_in"] == 3000
    async with client(clerk) as c:
        for path in ("/gam/settings", "/plt/llm-price", "/plt/notify-rules"):
            r = await c.put(f"/api/v1{path}", json={}, headers={"Idempotency-Key": path})
            assert r.status_code == 403, path


# ---------- AC-02~05 ----------


async def test_ac02_wishlist_and_match_limits():
    await setup_pricing()
    w = await make_world()
    titles = [(await make_copy(w, n))[0] for n in ("甲", "乙", "丙")]
    alice = await customer("alice")

    async def add(t: Any) -> None:
        async with UnitOfWork() as s:
            await wishlist.add(s, alice.user_id, t.id)  # type: ignore[arg-type]

    async def record() -> None:
        async with UnitOfWork() as s:
            await matches.record(s, alice.user_id, MatchIn(title_id=titles[0].id, players=2))  # type: ignore[arg-type]

    for t in titles[:2]:
        await add(t)
    await record()
    await put(gam_settings.put_settings, GamSettings(wishlist_max=2, match_daily_max=1))
    e = await error(add(titles[2]))
    assert (e.code, e.details) == ("GAM_WISHLIST_FULL", {"limit": 2}) and "2 款" in e.message
    e = await error(record())
    assert (e.code, e.details) == ("GAM_MATCH_LIMIT", {"limit": 1}) and "1 局" in e.message
    # 上限改到比已有的还小：已有的保留
    await put(gam_settings.put_settings, GamSettings(wishlist_max=1))
    async with UnitOfWork() as s:
        assert len(await wishlist.my_wishlist(s, alice.user_id)) == 2  # type: ignore[arg-type]


async def test_ac03_remind_gap():
    clock.set_clock(clock.FrozenClock(T0))
    w = await make_world()
    title, _, copy = await make_copy(w)
    alice = await customer("alice")
    await put(gam_settings.put_settings, GamSettings(wish_remind_hours=1))

    async def remind() -> int:
        async with UnitOfWork() as s:
            return await wishlist.remind(s)

    await _set_status(copy.id, "INSPECTION")
    async with UnitOfWork() as s:
        await wishlist.add(s, alice.user_id, title.id)  # type: ignore[arg-type]
    await _set_status(copy.id, "ON_SHELF")
    assert await remind() == 1
    await _set_status(copy.id, "INSPECTION")
    assert await remind() == 0
    await _set_status(copy.id, "ON_SHELF")
    advance(59)
    assert await remind() == 0
    advance(1)
    assert await remind() == 1


async def test_ac04_rating_count_and_prompt():
    t = await setup_pricing()
    w = await make_world()
    title, _, _ = await make_copy(w)
    alice = await customer("alice")
    async with UnitOfWork() as s:
        await matches.record(s, alice.user_id, MatchIn(title_id=title.id, players=2))  # type: ignore[arg-type]
        await ratings.rate(s, alice.user_id, title.id, 4)  # type: ignore[arg-type]

    async def avg() -> float | None:
        async with client(None) as c:
            return (await c.get(f"/api/v1/gam/titles/{title.id}")).json()["rating"]["avg"]

    assert t.ids and await avg() is None
    await put(gam_settings.put_settings, GamSettings(rating_min_count=1, rate_prompt_hours=0))
    assert await avg() == 4.0


async def test_ac05_zero_weights(monkeypatch: pytest.MonkeyPatch):
    w = await make_world()
    a, _, _ = await make_copy(w, "甲")
    b, _, _ = await make_copy(w, "乙")

    async def plays(*_: Any) -> dict[uuid.UUID, int]:
        return {a.id: 1}

    async def adds(*_: Any) -> dict[uuid.UUID, int]:
        return {b.id: 5}

    monkeypatch.setattr(showcase, "play_counts", plays)
    monkeypatch.setattr(showcase, "wish_adds", adds)

    async def names(weight: int) -> list[str]:
        async with UnitOfWork() as s:
            out = await showcase.showcase(
                s, ShowcaseSettings(strategy="POPULAR", wish_weight=weight)
            )
        return [i.title.name for i in out.items]

    assert await names(2) == ["乙", "甲"]
    assert await names(0) == ["甲"]

    async def unmet(*_: Any) -> dict[uuid.UUID, int]:
        return {a.id: 5}

    monkeypatch.setattr(payback.ops, "unmet_by_title", unmet)
    for weight, score in ((2, 10), (0, 0)):
        await put(payback.put_settings, PurchaseAdviceSettings(unmet_weight=weight))
        async with UnitOfWork() as s:
            (row,) = (await payback.advice(s)).restock
        assert (row.name, row.score) == ("甲", score)


# ---------- AC-06 ----------


async def test_ac06_pay_timeout():
    t = await setup_pricing()

    async def start(name: str) -> tuple[Any, uuid.UUID]:
        user = await customer(name)
        async with UnitOfWork() as s:
            o = await orders.quote(
                s, checkout_id=uuid.uuid4(), items=[item(t.ids["T001"], 100)], actor=CASHIER
            )
        async with UnitOfWork() as s:
            return user, (await pay.initiate(s, o.pay_code, user=user)).payment_id

    async def status(user: Any, pid: uuid.UUID) -> Any:
        async with UnitOfWork() as s:
            return await pay.payment_status(s, pid, user=user)

    old = await start("alice")
    await put(txn_settings.put_settings, TxnSettings(pay_timeout_minutes=10))
    new = await start("bob")
    now = clock.now()
    a, b = await status(*old), await status(*new)
    assert a.expires_at - now <= timedelta(minutes=5)
    assert timedelta(minutes=9) < b.expires_at - now <= timedelta(minutes=10)
    assert b.server_time >= now
    advance(6)
    assert (await status(*old)).status == "CLOSED"
    assert (await status(*new)).status == "INITIATED"
    advance(5)
    assert (await status(*new)).status == "CLOSED"


# ---------- AC-08 ----------


async def _migrate(cmd: Any, rev: str) -> None:
    await asyncio.to_thread(cmd, alembic_config(), rev)


async def test_ac08_price_migration_takes_larger_and_old_fields_are_ignored():
    engine = create_async_engine(TEST_URL, poolclass=NullPool)
    insert = text(
        "INSERT INTO plt.config_version (id, store_id, key, version_no, value, effective_from, "
        "status) VALUES (gen_random_uuid(), :store, :key, :no, CAST(:v AS jsonb), "
        "TIMESTAMPTZ '2026-01-01' + make_interval(days => :no), 'PUBLISHED')"
    )
    store = current_store_id()
    old = {"price_in": 9999, "price_cached": 1, "price_out": 1}
    rul = RulSettings().model_dump(mode="json") | {
        "price_in": 3000,
        "price_cached": 10,
        "price_out": 7000,
    }
    agt = AgtSettings(turn_steps=7).model_dump(mode="json") | {
        "price_in": 1000,
        "price_cached": 50,
        "price_out": 9000,
    }
    rows = [
        (None, "rul.settings", 1, old),  # 全局默认；门店有自己的，不参与门店的计算
        (store, "rul.settings", 1, old),  # 历史版本不参与
        (store, "rul.settings", 2, rul),
        (store, "agt.settings", 1, agt),
    ]
    try:
        await _migrate(command.downgrade, "0061")
        async with engine.begin() as conn:
            for s, key, no, v in rows:
                await conn.execute(insert, {"store": s, "key": key, "no": no, "v": json.dumps(v)})
        await _migrate(command.upgrade, "head")
    finally:
        await _migrate(command.upgrade, "head")
        await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
        await engine.dispose()
    async with UnitOfWork() as s:
        p = await llm_price.get_price(s)
        assert (p.price_in, p.price_cached, p.price_out) == (3000, 50, 9000)
        # 带旧单价字段的历史配置照常读取，其他字段不丢；再保存时不再写入
        a = await agt_settings.get_settings(s)
        assert a.turn_steps == 7 and not hasattr(a, "price_in")
        await agt_settings.put_settings(s, a, actor=MANAGER)
        await rul_settings.put_settings(s, await rul_settings.get_settings(s), actor=MANAGER)
        for key in ("agt.settings", "rul.settings"):
            assert "price_in" not in (await config.get(s, key) or {})


def test_ac08_cost_rounds_up():
    p = LlmPrice(price_in=1000, price_cached=100, price_out=2000)
    assert p.cost_micro(10, 10, 5) == 21
    assert p.cost_micro(0, 1, 0) == 1


# ---------- AC-12 ----------


async def test_ac12_bot_rules():
    t = await make_tables()
    _, x = await make_staff("x")
    await put(
        notify_rules.put_rules,
        NotifyRules(ticket_types=["CALL"], exception_types=["DEVICE_OFFLINE"]),
    )
    before = len(group_bot.mock_sent())
    alice = await seated("alice", t.ids["T001"])

    async def call(kind: str) -> None:
        async with UnitOfWork() as s:
            await tickets.customer_call(s, CustomerTicketIn(type=kind), actor=alice)  # type: ignore[arg-type]
        await drain()

    async def titles() -> int:
        async with client(x) as c:
            return len((await c.get("/api/v1/plt/notifications")).json())

    await call("TEACH")
    assert len(group_bot.mock_sent()) == before and await titles() == 1
    await call("CALL")
    assert len(group_bot.mock_sent()) == before + 1 and await titles() == 2
    # 超时未结账没有选：群里不发，站内照常
    await register(t.ids["T002"], 1)
    advance(8 * 60 + 1)
    async with UnitOfWork() as s:
        await exceptions.check_overtime(s)
    await drain()
    assert len(group_bot.mock_sent()) == before + 1 and await titles() > 2


async def test_ac12_rejects_unknown_and_reshelve():
    for bad in (
        NotifyRules(ticket_types=["RESHELVE"]),
        NotifyRules(ticket_types=["NOPE"]),
        NotifyRules(exception_types=["NOPE"]),
    ):
        assert (await error(put(notify_rules.put_rules, bad))).code == "PLT_NOTIFY_TYPE"
