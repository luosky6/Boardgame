"""S49：幂等记录里的个人资料会清掉，防重复的作用不变。"""

import re
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text, update

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.main import create_app
from app.plt.dispatcher import Dispatcher
from app.plt.models import AuditLog, IdempotencyRecord, JobState, Outbox
from app.plt.service import events, idempotency, scheduler
from app.registry import metadata
from app.txn.models import Payment, SalesOrder
from tests.gam.helpers import make_copy, make_world
from tests.gam.test_placements import place, release
from tests.iam.helpers import login, principal
from tests.mbr.helpers import pay_offline, quote
from tests.plt.helpers import client
from tests.rsv.test_parties import create as new_party
from tests.ses.helpers import customer, identity_code, make_tables, register
from tests.txn.helpers import item, setup_pricing

NICK, AVATAR, PHONE = "标记昵称S49", "https://example.test/s49-avatar.png", "13900000049"
MASKED = "139****0049"


async def _where(mark: str) -> list[str]:
    """哪些表的任何一列里有这段文字。"""
    out = []
    async with UnitOfWork() as s:
        for t in metadata.sorted_tables:
            sql = f'SELECT 1 FROM "{t.schema}"."{t.name}" x WHERE x::text LIKE :m LIMIT 1'
            if await s.scalar(text(sql), {"m": f"%{mark}%"}):
                out.append(f"{t.schema}.{t.name}")
    return out


async def _age(hours: int) -> None:
    async with UnitOfWork() as s:
        await s.execute(
            update(IdempotencyRecord).values(created_at=clock.now() - timedelta(hours=hours))
        )


async def _clean() -> int:
    async with UnitOfWork() as s:
        return await idempotency.clean_personal(s)


async def _me(p, version: int, key: str):
    body = {"nickname": NICK, "avatar_url": AVATAR, "show_in_companions": True, "version": version}
    async with client(p) as c:
        return await c.patch("/api/v1/iam/me", json=body, headers={"Idempotency-Key": key})


async def test_nothing_left_after_deletion():
    t = await setup_pricing()
    who, other = await login("s49-a"), await login("s49-b")
    p, q = await principal(who.token), await principal(other.token)
    assert p and q
    first = await _me(p, 1, "k1")
    assert first.status_code == 200, first.text
    assert (await _me(p, 1, "k1")).json() == first.json()  # 重试拿到第一次的结果
    async with client(p) as c:
        r = await c.post(
            "/api/v1/iam/me/phone",
            json={"code": f"mock-phone:{PHONE}"},
            headers={"Idempotency-Key": "k2"},
        )
        assert r.json()["phone_masked"] == MASKED
    order = await quote(item(t.ids["T001"], 60, p.user_id), payer=p.user_id)
    await pay_offline(order.id, order.due_fen)
    party = await new_party(p)
    async with client(q) as c:  # 别人的记录里带出了我的昵称
        r = await c.post(
            f"/api/v1/rsv/parties/{party.id}/join", json={}, headers={"Idempotency-Key": "k3"}
        )
        assert r.status_code == 200 and NICK in r.text, r.text
    async with client(p) as c:
        r = await c.post(
            f"/api/v1/rsv/parties/{party.id}/cancel", json={}, headers={"Idempotency-Key": "k4"}
        )
        assert r.status_code == 200, r.text
        r = await c.post("/api/v1/iam/me/deletion", headers={"Idempotency-Key": "k5"})
        assert r.status_code == 204, r.text
    await Dispatcher(Settings()).drain()

    # 本人的记录立即清空；别人的记录满 24 小时后清
    async with UnitOfWork() as s:
        mine = (
            await s.scalars(
                select(IdempotencyRecord).where(IdempotencyRecord.scope.endswith(p.actor_id))
            )
        ).all()
        assert len(mine) >= 4
        assert all(r.response_body == {} and r.request_hash == "" for r in mine)
    await _age(23)
    await _clean()
    assert await _where(NICK) == ["plt.idempotency_record"]
    await _age(25)
    await _clean()
    for mark in (NICK, AVATAR, MASKED, PHONE):
        assert await _where(mark) == [], mark
    async with UnitOfWork() as s:
        actions = set(await s.scalars(select(AuditLog.action)))
        kept = await s.get(SalesOrder, order.id)
        paid = await s.scalar(select(Payment.amount_fen).where(Payment.order_id == order.id))
    assert "iam.user.delete" in actions
    assert kept and kept.status == "PAID"
    assert kept.paid_fen == paid == order.total_fen > 0


async def test_companion_name_in_match_record_is_cleaned():
    """别人记的对局响应里有我的昵称（mates 是名字列表）：满 24 小时换成通用称呼，人数不变。"""
    tables = await make_tables("T001")
    title, _, copy = await make_copy(await make_world())
    alice, bob = await customer("alice"), await customer("bob")
    assert (await _me(alice, 1, "k1")).status_code == 200  # 同意出现在别人的同伴列表里
    codes = [await identity_code(alice), await identity_code(bob)]
    seats = await register(tables.ids["T001"], count=2, codes=codes)
    await place(copy.id, tables.ids["T001"])
    body = {"title_id": str(title.id), "players": 2, "mates": [str(alice.user_id)]}
    async with client(bob) as c:
        r = await c.post("/api/v1/gam/me/matches", json=body, headers={"Idempotency-Key": "m"})
        assert r.json()["mates"] == [NICK], r.text
        await release(seats)
        async with client(alice) as a:
            d = await a.post("/api/v1/iam/me/deletion", headers={"Idempotency-Key": "d"})
            assert d.status_code == 204, d.text
        await Dispatcher(Settings()).drain()
        await _age(25)
        await _clean()
        assert await _where(NICK) == []
        again = await c.post("/api/v1/gam/me/matches", json=body, headers={"Idempotency-Key": "m"})
    assert again.status_code == r.status_code
    assert again.json() == {**r.json(), "mates": ["同桌顾客"]}


async def test_replay_after_cleaning_does_not_run_again():
    calls = 0
    body = {"order": {"id": "o1", "total_fen": 1200}, "rows": [{"user_nickname": NICK, "n": 1}]}

    async def fn() -> idempotency.Result:
        nonlocal calls
        calls += 1
        return 201, body

    async def send(content: int):
        async with UnitOfWork() as s:
            return await idempotency.run(s, scope="t:x", key="k", body={"a": content}, fn=fn)

    await send(1)
    await _age(25)
    assert await _clean() == 1
    assert await _clean() == 0  # 清过的不再处理
    status, out = await send(1)
    assert (status, calls) == (201, 1)
    assert out["order"] == body["order"]
    assert out["rows"] == [{"user_nickname": None, "n": 1}]
    with pytest.raises(Exception) as e:
        await send(2)
    assert e.value.code == "PLT_IDEMPOTENCY_CONFLICT"  # type: ignore[attr-defined]


async def test_forget_user_only_touches_that_user():
    a, b = uuid.uuid4(), uuid.uuid4()
    async with UnitOfWork() as s:
        for u in (a, b):
            s.add(
                IdempotencyRecord(
                    id=new_id(),
                    scope=f"iam.me.update:{u}",
                    key="k",
                    request_hash="h",
                    response_status=200,
                    response_body={"nickname": NICK},
                )
            )
    async with UnitOfWork() as s:
        await idempotency.forget_user(s, a)
    async with UnitOfWork() as s:
        rows = {r.scope: r.response_body for r in await s.scalars(select(IdempotencyRecord))}
    assert rows == {f"iam.me.update:{a}": {}, f"iam.me.update:{b}": {"nickname": NICK}}


async def test_saved_job_error_is_masked():
    async def boom(session) -> None:
        raise RuntimeError(f"顾客 {PHONE}\nDETAIL:  Failing row contains ({NICK}).")

    j = scheduler.Job("s49.boom", timedelta(hours=1), boom)
    await scheduler.run_job_once(j)
    async with UnitOfWork() as s:
        state = await s.get(JobState, "s49.boom")
        assert state and state.last_error and "RuntimeError" in state.last_error
        assert NICK not in state.last_error and PHONE not in state.last_error


async def test_saved_event_error_is_masked(monkeypatch):
    async def boom(session, event) -> None:
        raise RuntimeError(f"顾客 {PHONE}\nDETAIL:  Failing row contains ({NICK}).")

    sub = events.Subscriber("s49.boom", frozenset({"S49_EVT"}), boom)
    monkeypatch.setattr(events, "subscribers_for", lambda _: [sub])
    async with UnitOfWork() as s:
        await events.publish(s, "S49_EVT", {}, entity_refs={}, entity_key="s49")
    await Dispatcher(Settings()).run_once()
    async with UnitOfWork() as s:
        saved = await s.scalar(select(Outbox.last_error).where(Outbox.event_type == "S49_EVT"))
    assert saved and "s49.boom" in saved and "RuntimeError" in saved
    assert NICK not in saved and PHONE not in saved


def test_job_registered():
    assert "plt.idempotency_clean" in {j.name for j in scheduler.registered_jobs()}


def test_every_personal_field_is_listed():
    """接口响应里新增这类字段时，要列进 PERSONAL_FIELDS（或确认不是顾客资料后加到这里）。"""
    not_customer = {
        "contact_phone",  # 门店电话
        "display",  # 同桌可选的人：只在查询接口返回，不进幂等记录
    }
    found = set()
    for schema in create_app().openapi()["components"]["schemas"].values():
        for name in schema.get("properties", {}):
            if re.search(r"nick|avatar|phone|openid|unionid|^display$|mates", name, re.I):
                found.add(name)
    listed = set(idempotency.PERSONAL_FIELDS) | set(idempotency.PERSONAL_LISTS)
    assert found - not_customer == listed
