"""S4-AC-12~14：SES 接口层——幂等、权限、顾客只看到自己的计时、时间流逝不改变状态。"""

import json

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog, IdempotencyRecord
from tests.plt.helpers import client, count
from tests.ses.helpers import (
    CLERK,
    T0,
    advance,
    counts,
    customer,
    identity_code,
    make_tables,
)

API = "/api/v1/ses"


def _k(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key}


async def test_ac13_every_write_is_idempotent():
    t = await make_tables("T001", "T002")
    a, b = await customer("a"), await customer("b")
    async with client(CLERK) as c:

        async def twice(method: str, url: str, body: dict, key: str) -> dict:  # type: ignore[type-arg]
            first = await c.request(method, url, json=body, headers=_k(key))
            assert first.status_code in (200, 201), first.text
            before = await counts()
            again = await c.request(method, url, json=body, headers=_k(key))
            assert again.status_code == first.status_code
            assert again.json() == first.json()
            assert await counts() == before
            return first.json()

        out = await twice("POST", f"{API}/tables/{t.ids['T001']}/players", {"count": 3}, "r1")
        s1, s2, s3 = (x["id"] for x in out["seats"])
        code = await identity_code(a)
        await twice("POST", f"{API}/seats/{s1}/bind", {"identity_code": code}, "b1")
        await twice("PUT", f"{API}/seats/{s2}/note", {"note": "红帽子"}, "n1")
        await twice("POST", f"{API}/seats/{s1}/unbind", {"reason": "绑错"}, "u1")
        code = await identity_code(b)
        await twice("POST", f"{API}/seats/{s1}/bind", {"identity_code": code}, "b2")
        await twice(
            "POST",
            f"{API}/seats/swap-binding",
            {"seat_a": s1, "seat_b": s2, "reason": "反了"},
            "w1",
        )
        await twice(
            "POST",
            f"{API}/seats/correct-start",
            {"seat_ids": [s1], "started_at": T0.isoformat(), "reason": "晚登记"},
            "c1",
        )
        moved = await twice(
            "POST",
            f"{API}/seats/move",
            {"seat_ids": [s3], "target_table_id": str(t.ids["T002"])},
            "m1",
        )
        assert moved["target"]["table_id"] == str(t.ids["T002"])
        await twice("POST", f"{API}/seats/remove", {"seat_ids": [s3], "reason": "多登记"}, "d1")

        detail = (await c.get(f"{API}/sessions/{out['id']}")).json()
        assert {e["type"] for e in detail["timeline"]} >= {
            "ADDED",
            "BOUND",
            "UNBOUND",
            "NOTE_CHANGED",
        }

        # 缺少幂等键
        r = await c.post(f"{API}/tables/{t.ids['T001']}/players", json={"count": 1})
        assert r.status_code == 400


async def test_ac14_customer_sees_only_own_timer():
    t = await make_tables()
    a, b = await customer("a"), await customer("b")
    async with client(CLERK) as c:
        out = (
            await c.post(
                f"{API}/tables/{t.ids['T001']}/players", json={"count": 3}, headers=_k("r")
            )
        ).json()

    async with client(None) as c:  # 未登录：只有公开信息
        entry = (await c.get(f"{API}/tables/{t.tokens['T001']}")).json()
        assert entry["occupied"] and not entry["logged_in"] and entry["visitors"] == []
        free = (await c.get(f"{API}/tables/{t.tokens['T002']}")).json()
        assert not free["occupied"]

    async with client(a) as c:
        entry = (await c.get(f"{API}/tables/{t.tokens['T001']}")).json()
        assert [v["label"] for v in entry["visitors"]] == ["T1-01", "T1-02", "T1-03"]
        assert set(entry["visitors"][0]) == {"seat_id", "label", "started_at"}
        r = await c.post(
            f"{API}/tables/{t.tokens['T001']}/bind",
            json={"seat_id": out["seats"][0]["id"]},
            headers=_k("a1"),
        )
        assert r.status_code == 200 and r.json()["label"] == "T1-01"
        assert (await c.get(f"{API}/board")).status_code == 403
        assert (await c.get(f"{API}/sessions/{out['id']}")).status_code == 403
        r = await c.post(
            f"{API}/tables/{t.ids['T001']}/players", json={"count": 1}, headers=_k("x")
        )
        assert r.status_code == 403

    async with client(b) as c:
        await c.post(
            f"{API}/tables/{t.tokens['T001']}/bind",
            json={"seat_id": out["seats"][1]["id"]},
            headers=_k("b1"),
        )
        mine = (await c.get(f"{API}/me/current")).json()
        entry = (await c.get(f"{API}/tables/{t.tokens['T001']}")).json()
    text = json.dumps(mine) + json.dumps(entry)
    assert mine["label"] == "T1-02"
    assert out["seats"][0]["id"] not in text and "T1-01" not in text  # 看不到 A
    assert str(a.user_id) not in text
    assert [v["label"] for v in entry["visitors"]] == ["T1-03"]
    assert entry["my_seat"]["label"] == "T1-02"


async def test_ac12_time_passing_changes_nothing():
    t = await make_tables()
    async with client(CLERK) as c:
        await c.post(f"{API}/tables/{t.ids['T001']}/players", json={"count": 2}, headers=_k("r"))
        before = (await c.get(f"{API}/board")).json()
        advance(180)
        after = (await c.get(f"{API}/board")).json()
    strip = lambda b: [{k: v for k, v in x.items()} for x in b["tables"]]  # noqa: E731
    assert strip(before) == strip(after)
    card = next(x for x in after["tables"] if x["code"] == "T001")
    assert len(card["seats"]) == 2 and card["seats"][0]["started_at"].startswith("2026-12-05T10:00")
    assert after["server_time"] != before["server_time"]


async def test_me_current_none_when_not_playing():
    await make_tables()
    a = await customer("a")
    async with client(a) as c:
        r = await c.get(f"{API}/me/current")
    assert r.status_code == 200 and r.json() is None


async def test_s37_register_replay_and_conflict():
    """S37-AC-07、08：重放不重复加人；同一个键换了内容要报冲突，不能返回旧结果。"""
    t = await make_tables("T001")
    a, b = await customer("a"), await customer("b")
    code_a, code_b = await identity_code(a), await identity_code(b)
    url = f"{API}/tables/{t.ids['T001']}/players"
    body = {"count": 4, "identity_codes": [code_a]}
    async with client(CLERK) as c:
        first = await c.post(url, json=body, headers=_k("s37"))
        assert first.status_code == 201, first.text
        before, audits = await counts(), await count(AuditLog)
        again = await c.post(url, json=body, headers=_k("s37"))
        assert again.status_code == 201 and again.json() == first.json()

        some_id = "00000000-0000-0000-0000-000000000001"
        for change in (
            {"count": 3},
            {"identity_codes": [code_b]},
            {"reservation_id": some_id},
            {"party_id": some_id},
            {"confirm_held": True},
        ):
            r = await c.post(url, json={**body, **change}, headers=_k("s37"))
            assert r.status_code == 409, change
            assert r.json()["code"] == "PLT_IDEMPOTENCY_CONFLICT", change
        assert await counts() == before and await count(AuditLog) == audits

        # 新的键就是新的一批人
        more = await c.post(url, json={"count": 4}, headers=_k("s37-2"))
        assert more.status_code == 201 and len(more.json()["seats"]) == 8

    async with UnitOfWork() as s:
        rows = (await s.execute(select(IdempotencyRecord))).scalars().all()
    stored = json.dumps([[r.scope, r.key, r.request_hash, r.response_body] for r in rows])
    assert code_a not in stored
