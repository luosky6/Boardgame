"""S13b 自动化运营（S13b spec §7：S13b-AC-03~05）。"""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.mbr.models import AutomationRun
from app.mbr.schemas import AutomationRuleIn, AutomationRuleUpdate
from app.mbr.service import automation
from app.plt.service import notify
from app.ses.service import VisitSummary
from app.str import service as str_service
from app.txn.models import Coupon
from app.txn.schemas import CouponTemplateUpdate
from app.txn.service import promotions
from tests.mbr.helpers import buy, cfg, make_product
from tests.mbr.test_segments import fake_visits, refresh
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, customer, error
from tests.txn.helpers import MANAGER, setup_pricing
from tests.txn.test_coupons import _template


async def rule(**kw: Any):  # type: ignore[no-untyped-def]
    data = {"name": "规则", "stage": "NEW", **kw}
    async with UnitOfWork() as s:
        return await automation.create_rule(s, AutomationRuleIn(**data), actor=MANAGER)


async def runs(user_id: uuid.UUID) -> list[AutomationRun]:
    async with UnitOfWork() as s:
        return list(
            await s.scalars(
                select(AutomationRun)
                .where(AutomationRun.user_id == user_id)
                .order_by(AutomationRun.created_at)
            )
        )


async def coupons(user_id: uuid.UUID) -> list[Coupon]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(Coupon).where(Coupon.user_id == user_id)))


def messages(user_id: uuid.UUID) -> list[notify.Sent]:
    return [
        m for m in notify.mock_sent() if m.template == automation.TEMPLATE and user_id in m.user_ids
    ]


async def today():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await str_service.business_day(s, clock.now())


async def test_trigger_once_baseline_and_cooldown(monkeypatch: pytest.MonkeyPatch):
    """S13b-AC-03：第一次刷新不触发；进入阶段触发一次；同一天不重复；冷却期内跳过。"""
    await setup_pricing()
    old = await customer("old")
    visits: dict[uuid.UUID, VisitSummary] = {}
    fake_visits(monkeypatch, visits)
    r = await rule(name="欢迎", stage="NEW", message="欢迎来玩！")
    d = await rule(name="唤醒", stage="DORMANT", message="好久不见", cooldown_days=30)

    base = await refresh()  # 基线：old 是 NEVER，不触发
    assert base.baseline and base.triggered == 0
    alice = await customer("alice")  # 基线之后注册
    day = await today()
    visits[alice.user_id] = VisitSummary(day, day, 1)  # type: ignore[index]
    out = await refresh()
    assert not out.baseline and out.triggered == 1
    (run,) = await runs(alice.user_id)  # type: ignore[arg-type]
    assert (run.rule_id, run.status, run.notified, run.stage) == (r.id, "DONE", True, "NEW")
    assert messages(alice.user_id)[-1].data["message"] == "欢迎来玩！"  # type: ignore[arg-type]
    assert await runs(old.user_id) == []  # type: ignore[arg-type]
    assert (await refresh()).triggered == 0  # 阶段没变

    # old：直接以"沉睡"出现 → 触发唤醒；变活跃再沉睡（30 天内）→ 冷却跳过
    visits[old.user_id] = VisitSummary(day - timedelta(days=300), day - timedelta(days=40), 1)  # type: ignore[index]
    assert (await refresh()).triggered == 1
    visits[old.user_id] = VisitSummary(day - timedelta(days=300), day - timedelta(days=1), 2)  # type: ignore[index]
    await refresh()
    clock.set_clock(clock.FrozenClock(T0 + timedelta(days=10)))
    later = await today()
    visits[old.user_id] = VisitSummary(day - timedelta(days=300), later - timedelta(days=40), 2)  # type: ignore[index]
    out = await refresh()
    assert out.triggered == 0
    assert [x.rule_id for x in await runs(old.user_id)] == [d.id]  # type: ignore[arg-type]
    # 冷却期过后再次进入：再执行
    visits[old.user_id] = VisitSummary(day - timedelta(days=300), later - timedelta(days=1), 3)  # type: ignore[index]
    await refresh()
    clock.set_clock(clock.FrozenClock(T0 + timedelta(days=45)))
    last = await today()
    visits[old.user_id] = VisitSummary(day - timedelta(days=300), last - timedelta(days=40), 3)  # type: ignore[index]
    assert (await refresh()).triggered == 2  # alice 这时也进入沉睡
    assert len(await runs(old.user_id)) == 2  # type: ignore[arg-type]


async def test_coupon_filters_and_inactive_template(monkeypatch: pytest.MonkeyPatch):
    """S13b-AC-04：发券 + 消息；会员条件、最低 M 分；券模板停用记 SKIPPED。"""
    await setup_pricing()
    visits: dict[uuid.UUID, VisitSummary] = {}
    fake_visits(monkeypatch, visits)
    tpl = await _template("AMOUNT_OFF", "满减券", threshold_fen=2000, off_fen=300)
    await rule(name="新客券", stage="NEW", coupon_template_id=tpl.id, message="送你一张券")
    await rule(name="会员专享", stage="NEW", member_filter="MEMBER", message="会员你好")
    await rule(name="高消费", stage="NEW", min_m=2, message="谢谢支持")
    await refresh()  # 基线

    alice = await customer("alice")
    bob = await customer("bob")
    await buy(bob, (await make_product("M1", cfg())).id)  # bob 是会员
    day = await today()
    visits[alice.user_id] = VisitSummary(day, day, 1)  # type: ignore[index]
    visits[bob.user_id] = VisitSummary(day, day, 1)  # type: ignore[index]
    assert (await refresh()).triggered == 3  # alice 1 条，bob 2 条；"高消费"都不符合
    (a,) = await runs(alice.user_id)  # type: ignore[arg-type]
    (c,) = await coupons(alice.user_id)  # type: ignore[arg-type]
    assert a.coupon_id == c.id and c.reason == "自动化：新客券" and c.issued_by is None
    assert c.source_code == "AUTOMATION" and c.source_params == {"name": "新客券"}
    assert len(await runs(bob.user_id)) == 2  # type: ignore[arg-type]
    assert [m.data["message"] for m in messages(bob.user_id)] == ["送你一张券", "会员你好"]  # type: ignore[arg-type]
    async with client(MANAGER) as cl:
        audit = (
            await cl.get("/api/v1/plt/audit", params={"action_prefix": "txn.coupon.issue"})
        ).json()
        assert any(x["actor_type"] == "SYSTEM" for x in audit)
        listed = (await cl.get("/api/v1/mbr/automation-runs")).json()
        assert {x["rule_name"] for x in listed} == {"新客券", "会员专享"}

    # 模板停用：新顾客的这条规则记 SKIPPED，不发消息
    async with UnitOfWork() as s:
        await promotions.update_template(
            s,
            tpl.id,
            CouponTemplateUpdate(
                kind="AMOUNT_OFF",
                name=tpl.name,
                config=tpl.config,
                valid_days=30,
                stackable=tpl.stackable,
                active=False,
                version=tpl.version,
            ),
            actor=MANAGER,
        )
    carol = await customer("carol")
    visits[carol.user_id] = VisitSummary(day, day, 1)  # type: ignore[index]
    await refresh()
    (cr,) = await runs(carol.user_id)  # type: ignore[arg-type]
    assert cr.status == "SKIPPED" and "停用" in (cr.reason or "") and not cr.notified
    assert cr.reason_code == "TXN_COUPON_TEMPLATE_INACTIVE"
    assert messages(carol.user_id) == []  # type: ignore[arg-type]


def idem(key: str) -> dict[str, str]:
    return {"Idempotency-Key": key}


async def test_permissions_and_validation():
    """S13b-AC-05：店员 403；没有动作 422；版本冲突 409；券模板不存在 404。"""
    await setup_pricing()
    body = {"name": "x", "stage": "LOST", "message": "回来看看"}
    async with client(CLERK) as c:
        r = await c.post(
            "/api/v1/mbr/automation-rules", json=body, headers={"Idempotency-Key": "k1"}
        )
        assert r.status_code == 403
        assert (await c.get("/api/v1/mbr/automation-rules")).status_code == 403
    async with client(MANAGER) as c:
        r = await c.post(
            "/api/v1/mbr/automation-rules",
            json={"name": "x", "stage": "LOST"},
            headers={"Idempotency-Key": "k2"},
        )
        assert r.status_code == 422
        r = await c.post(
            "/api/v1/mbr/automation-rules",
            json={**body, "coupon_template_id": str(uuid.uuid4())},
            headers={"Idempotency-Key": "k3"},
        )
        assert r.status_code == 404
        r = await c.post(
            "/api/v1/mbr/automation-rules", json=body, headers={"Idempotency-Key": "k4"}
        )
        assert r.status_code == 201
        rid, ver = r.json()["id"], r.json()["version"]
        upd = {**body, "active": False, "version": ver}
        r = await c.put(
            f"/api/v1/mbr/automation-rules/{rid}", json=upd, headers={"Idempotency-Key": "k5"}
        )
        assert r.status_code == 200 and r.json()["active"] is False
        r = await c.put(
            f"/api/v1/mbr/automation-rules/{rid}", json=upd, headers={"Idempotency-Key": "k6"}
        )
        assert r.status_code == 409 and r.json()["code"] == "MBR_VERSION_CONFLICT"
        r = await c.post("/api/v1/mbr/segments/refresh", headers={"Idempotency-Key": "k7"})
        assert r.status_code == 200 and r.json()["baseline"] is True
    async with UnitOfWork() as s:
        e = await error(
            automation.update_rule(
                s,
                uuid.UUID(rid),
                AutomationRuleUpdate(name="y", stage="LOST", message="m", active=True, version=99),
                actor=MANAGER,
            )
        )
    assert e.code == "MBR_VERSION_CONFLICT"
