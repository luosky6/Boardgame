"""S1-AC-05：幂等键。"""

import asyncio

from app.plt.models import AuditLog, Outbox
from tests.plt.helpers import client, count


async def test_same_key_same_body_returns_first_result():
    async with client() as c:
        r1 = await c.post("/_test/echo", json={"value": "a"}, headers={"Idempotency-Key": "k1"})
        r2 = await c.post("/_test/echo", json={"value": "a"}, headers={"Idempotency-Key": "k1"})
    assert r1.status_code == r2.status_code == 201
    assert r1.json() == r2.json()
    assert await count(AuditLog) == 1
    assert await count(Outbox) == 1


async def test_same_key_different_body_conflicts():
    async with client() as c:
        await c.post("/_test/echo", json={"value": "a"}, headers={"Idempotency-Key": "k2"})
        r = await c.post("/_test/echo", json={"value": "b"}, headers={"Idempotency-Key": "k2"})
    assert r.status_code == 409
    assert r.json()["code"] == "PLT_IDEMPOTENCY_CONFLICT"


async def test_concurrent_same_key_executes_once():
    body = {"value": "c", "delay_ms": 200}
    async with client() as c:
        r1, r2 = await asyncio.gather(
            c.post("/_test/echo", json=body, headers={"Idempotency-Key": "k3"}),
            c.post("/_test/echo", json=body, headers={"Idempotency-Key": "k3"}),
        )
    assert r1.status_code == r2.status_code == 201
    assert r1.json() == r2.json()
    assert await count(AuditLog) == 1


async def test_failed_request_rolls_back_and_key_can_be_retried():
    async with client() as c:
        r1 = await c.post(
            "/_test/echo", json={"value": "d", "fail": True}, headers={"Idempotency-Key": "k4"}
        )
        assert r1.status_code == 400
        # 失败的请求整体回滚：没有审计、没有事件、幂等记录也不存在
        assert await count(AuditLog) == 0
        assert await count(Outbox) == 0
        r2 = await c.post(
            "/_test/echo", json={"value": "d", "fail": True}, headers={"Idempotency-Key": "k4"}
        )
        assert r2.status_code == 400


async def test_missing_key_and_float_amount_rejected():
    async with client() as c:
        r = await c.post("/_test/echo", json={"value": "e"})
        assert r.status_code == 400
        assert r.json()["code"] == "PLT_IDEMPOTENCY_KEY_REQUIRED"
        r = await c.post(
            "/_test/echo",
            json={"value": "e", "amount_fen": 12.5},
            headers={"Idempotency-Key": "k5"},
        )
        assert r.status_code == 422
        assert r.json()["code"] == "CORE_VALIDATION_FAILED"
