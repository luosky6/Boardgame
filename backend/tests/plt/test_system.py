"""审计导出与系统状态（S10b-AC-05、06）。"""

from datetime import UTC, datetime

from sqlalchemy import select, update

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.models import AuditLog, JobState, Outbox
from app.plt.service import audit
from tests.iam.helpers import make_staff
from tests.plt.helpers import client

T0 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)
OTHER = Principal(actor_type="USER", actor_id="u2")


async def _seed_audit() -> None:
    async with UnitOfWork() as s:
        await audit.record(
            s,
            actor=OTHER,
            action="txn.refund",
            target_type="order",
            target_id="o1",
            reason="多收了",
            before={"phone": "13812345678"},
            after={"amount_fen": 100},
        )
        await audit.record(
            s, actor=OTHER, action="str.table.service", target_type="table", target_id="t1"
        )


async def test_audit_export():
    """AC-05：筛选生效；不含变更内容；无权限 403；导出写审计。"""
    await _seed_audit()
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    async with client(staff) as c:
        assert (await c.get("/api/v1/plt/audit/export")).status_code == 403
    async with client(mgr) as c:
        r = await c.get("/api/v1/plt/audit/export", params={"action_prefix": "txn."})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert r.text.startswith("﻿时间,动作")
    lines = r.text.strip().splitlines()
    assert len(lines) == 2 and "txn.refund" in lines[1] and "多收了" in lines[1]
    assert "amount_fen" not in r.text and "138" not in r.text
    async with UnitOfWork() as s:
        log = (
            await s.execute(select(AuditLog).where(AuditLog.action == "plt.audit.export"))
        ).scalar_one()
    assert log.after == {"action_prefix": "txn.", "rows": 1}
    assert log.actor_id == mgr.actor_id


async def test_system_status_and_retry():
    """AC-06：任务和投递积压；重新投递 FAILED → PENDING 并审计；无权限 403。"""
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    async with UnitOfWork() as s:  # 登录、加员工产生的事件不算
        await s.execute(update(Outbox).values(status="DONE"))
    async with UnitOfWork() as s:
        s.add(JobState(name="rsv.sweep", last_started_at=T0, last_error="boom: secret"))
        for status in ("PENDING", "FAILED", "FAILED", "DONE"):
            s.add(
                Outbox(
                    id=new_id(),
                    event_type="X",
                    schema_version=1,
                    store_id=current_store_id(),
                    occurred_at=T0,
                    payload={},
                    envelope={},
                    status=status,
                    attempts=5 if status == "FAILED" else 0,
                )
            )
    async with client(staff) as c:
        assert (await c.get("/api/v1/plt/system")).status_code == 403
        r = await c.post("/api/v1/plt/system/events/retry", json={"reason": "修好了"})
        assert r.status_code == 403
    async with client(mgr) as c:
        r = await c.get("/api/v1/plt/system")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["outbox"]["pending"] == 1 and body["outbox"]["failed"] == 2
        assert body["migration"]
        assert {a["name"] for a in body["adapters"]} >= {"pay", "notify"}
        job = next(j for j in body["jobs"] if j["name"] == "rsv.sweep")
        assert job["failed"] is True and "secret" not in r.text
        r = await c.post("/api/v1/plt/system/events/retry", json={"reason": ""})
        assert r.status_code == 422
        r = await c.post("/api/v1/plt/system/events/retry", json={"reason": "修好了"})
        assert r.json() == {"events": 2}
        body = (await c.get("/api/v1/plt/system")).json()
        assert body["outbox"] == {**body["outbox"], "pending": 3, "failed": 0}
    async with UnitOfWork() as s:
        log = (
            await s.execute(select(AuditLog).where(AuditLog.action == "plt.outbox.retry"))
        ).scalar_one()
    assert log.reason == "修好了" and log.after == {"events": 2}


async def test_audit_list_before_after():
    """S21：整组替换（如设备天线端口）的审计记录前后是列表，查询接口照常返回（原来 500）。"""
    async with UnitOfWork() as s:
        await audit.record(
            s,
            actor=Principal(actor_type="USER", actor_id="u-list"),
            action="iot.device.ports",
            target_type="iot_device",
            target_id="d-1",
            before=[],
            after=[{"port": 1, "zone_id": "z-1"}],
        )
    _, mgr = await make_staff("m2", role="manager")
    async with client(mgr) as c:
        r = await c.get("/api/v1/plt/audit", params={"action_prefix": "iot.device.ports"})
    assert r.status_code == 200, r.text
    assert r.json()[0]["after"] == [{"port": 1, "zone_id": "z-1"}]
