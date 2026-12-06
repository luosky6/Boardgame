"""S13b 顾客分群（S13b spec §7：S13b-AC-01、02、06）。"""

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.iam import service as iam
from app.mbr import hooks as _mbr_hooks  # noqa: F401 — 订阅 USER_DELETED
from app.mbr.models import CustomerProfile
from app.mbr.schemas import SegmentSettings
from app.mbr.service import segments
from app.ses import service as ses_service
from app.ses.service import VisitSummary
from tests.mbr.helpers import buy, cfg, make_product, quote, set_wallet, topup
from tests.mbr.test_wallet import _wallet_pay
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, customer, identity_code, register
from tests.txn.helpers import MANAGER, item, setup_pricing

TODAY = date(2026, 12, 5)  # T0 的营业日
S = SegmentSettings()


def ago(days: int) -> date:
    return TODAY - timedelta(days=days)


async def refresh():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await segments.refresh(s, actor=MANAGER)


async def profile(user_id: uuid.UUID) -> CustomerProfile | None:
    async with UnitOfWork() as s:
        return await s.scalar(select(CustomerProfile).where(CustomerProfile.user_id == user_id))


def fake_visits(monkeypatch: pytest.MonkeyPatch, data: dict[uuid.UUID, VisitSummary]) -> None:
    async def fake(session, window_start):  # type: ignore[no-untyped-def]
        return data

    monkeypatch.setattr(ses_service, "visit_summary", fake)


def test_pure_rules():
    """阶段、R/F/M、分组的判断（默认阈值）。"""
    assert segments.stage_of(S, TODAY, None, None) == "NEVER"
    assert segments.stage_of(S, TODAY, ago(29), ago(29)) == "NEW"
    assert segments.stage_of(S, TODAY, ago(30), ago(29)) == "ACTIVE"
    assert segments.stage_of(S, TODAY, ago(300), ago(30)) == "DORMANT"
    assert segments.stage_of(S, TODAY, ago(300), ago(89)) == "DORMANT"
    assert segments.stage_of(S, TODAY, ago(300), ago(90)) == "LOST"
    assert segments.scores(S, TODAY, None, 0, 0) == (0, 0, 0)
    assert segments.scores(S, TODAY, ago(14), 6, 50000) == (3, 3, 3)
    assert segments.scores(S, TODAY, ago(15), 2, 10000) == (2, 2, 2)
    assert segments.scores(S, TODAY, ago(46), 1, 1) == (1, 1, 1)
    assert segments.segment_of(3, 2, 3) == "VALUE"
    assert segments.segment_of(1, 2, 2) == "RETAIN"
    assert segments.segment_of(3, 1, 0) == "POTENTIAL"
    assert segments.segment_of(2, 3, 3) == "GENERAL"
    assert segments.segment_of(0, 0, 0) == "NONE"


async def test_stages_follow_visits_and_settings(monkeypatch: pytest.MonkeyPatch):
    """S13b-AC-01：五类顾客的阶段；改阈值后再刷新阶段随之变化。"""
    await setup_pricing()
    names = ["never", "new", "active", "dormant", "lost"]
    users = {n: (await customer(n)).user_id for n in names}
    assert all(u is not None for u in users.values())
    fake_visits(
        monkeypatch,
        {
            users["new"]: VisitSummary(ago(3), ago(3), 1),  # type: ignore[index]
            users["active"]: VisitSummary(ago(200), ago(10), 4),  # type: ignore[index]
            users["dormant"]: VisitSummary(ago(200), ago(60), 2),  # type: ignore[index]
            users["lost"]: VisitSummary(ago(400), ago(120), 0),  # type: ignore[index]
        },
    )
    out = await refresh()
    assert out.baseline and out.triggered == 0
    stages = {n: (await profile(u)).stage for n, u in users.items()}  # type: ignore[arg-type, union-attr]
    assert stages == {
        "never": "NEVER",
        "new": "NEW",
        "active": "ACTIVE",
        "dormant": "DORMANT",
        "lost": "LOST",
    }
    counts = {c.stage: c.users for c in out.stages}
    assert counts["NEW"] == 1 and counts["LOST"] == 1 and out.total >= 5

    async with UnitOfWork() as s:
        await segments.put_settings(
            s, SegmentSettings(active_days=90, lost_days=150), actor=MANAGER
        )
    await refresh()
    assert (await profile(users["dormant"])).stage == "ACTIVE"  # type: ignore[arg-type, union-attr]
    assert (await profile(users["lost"])).stage == "DORMANT"  # type: ignore[arg-type, union-attr]
    p = await profile(users["dormant"])  # type: ignore[arg-type]
    assert p is not None and p.stage_since == TODAY


async def test_real_sources_scores_and_members():
    """S13b-AC-02：真实到店、消费、会员卡；充值和押金不算消费；名单筛选。"""
    t = await setup_pricing("T001")
    alice = await customer("alice")
    bob = await customer("bob")
    assert alice.user_id and bob.user_id
    await register(t.ids["T001"], count=1, codes=[await identity_code(alice)])
    await set_wallet(tiers=[{"amount_fen": 30000, "bonus_fen": 0}])
    await topup(alice, 30000)
    await topup(bob, 30000)  # bob 只充值：不算消费
    out = await quote(item(t.ids["T001"], 250), item(t.ids["T001"], 250))  # 两人 × 50 元
    await _wallet_pay(out.id, alice)
    prod = await make_product("M1", cfg())
    await buy(alice, prod.id)

    await refresh()
    a = await profile(alice.user_id)
    assert a is not None
    assert (a.stage, a.first_visit_day, a.visit_days, a.spend_fen) == ("NEW", TODAY, 1, 10000)
    assert (a.r, a.f, a.m, a.segment, a.is_member) == (3, 1, 2, "POTENTIAL", True)
    b = await profile(bob.user_id)
    assert b is not None and (b.stage, b.spend_fen, b.m, b.segment) == ("NEVER", 0, 0, "NONE")

    async with UnitOfWork() as s:
        rows = await segments.list_profiles(s, stage="NEW", member=True)
    assert [r.user_id for r in rows] == [alice.user_id] and rows[0].user_code.startswith("U")
    async with client(MANAGER) as c:
        r = await c.get("/api/v1/mbr/segments/users", params={"segment": "POTENTIAL"})
        assert r.status_code == 200 and r.json()[0]["spend_fen"] == 10000
        assert (await c.get("/api/v1/mbr/segments/summary")).json()["total"] >= 2
    async with client(CLERK) as c:
        assert (await c.get("/api/v1/mbr/segments/users")).status_code == 403


async def test_user_deleted_removes_profile():
    """S13b-AC-06：注销后画像删除，名单里不再出现；下次刷新也不会再建。"""
    await setup_pricing()
    bob = await customer("bob")
    await refresh()
    assert await profile(bob.user_id) is not None  # type: ignore[arg-type]
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=bob) == []
    from tests.dat.test_channels import drain

    await drain()
    assert await profile(bob.user_id) is None  # type: ignore[arg-type]
    await refresh()
    assert await profile(bob.user_id) is None  # type: ignore[arg-type]
