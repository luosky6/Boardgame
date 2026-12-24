"""S9c 数据质量、导出与备份：S9c-AC-01~05。"""

import os
import uuid
from datetime import date, timedelta

from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.dat.models import QualityIssue
from app.dat.schemas import TrackIn
from app.dat.service import backups, exports, quality, tracking
from app.gam import service as gam
from app.gam.schemas import PlaceIn
from app.plt.models import AuditLog, JobState, Outbox
from app.ses import service as ses
from app.ses.schemas import CorrectStartIn
from tests.gam.helpers import make_copy, make_world
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, T0, advance, customer, error, identity_code, register
from tests.ses.test_checkout import _cash, _start, drain
from tests.txn.helpers import MANAGER, setup_pricing

DAY = date(2026, 12, 5)


def _ev(at, n: int) -> list[dict[str, object]]:  # type: ignore[no-untyped-def]
    return [
        {
            "id": str(uuid.uuid4()),
            "event_name": "page_view",
            "occurred_at": at.isoformat(),
            "client_id": "c1",
            "app": "miniapp-customer",
            "page_id": "C-01",
        }
        for _ in range(n)
    ]


async def _track(at, n: int) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await tracking.track(s, TrackIn(events=_ev(at, n)), principal=None)


async def _scan():  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await quality.scan(s)


async def _issues(**kw):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await quality.list_issues(s, **kw)


async def test_daily_coverage():
    """S9c-AC-01：绑定率、修正率、未结束、在桌覆盖率、时钟偏差；没有玩家的日子是缺失。"""
    t = await setup_pricing()
    w = await make_world()
    _, _, copy = await make_copy(w)
    u = await customer("u1")
    s1 = await register(t.ids["T001"], 2, [await identity_code(u)])
    await register(t.ids["T002"], 2)
    guest = next(x.id for x in s1.seats if x.user_id is None)
    async with UnitOfWork() as s:
        await ses.correct_start(
            s,
            CorrectStartIn(
                seat_ids=[guest], started_at=T0 - timedelta(minutes=10), reason="晚登记"
            ),
            actor=CLERK,
        )
        await gam.place(s, copy.id, PlaceIn(table_id=t.ids["T001"]), actor=CLERK)
    await _track(T0, 3)
    await _track(T0 - timedelta(days=10), 1)  # 时钟偏差，改用服务器时间

    async with UnitOfWork() as s:
        q = await quality.daily(s, DAY - timedelta(days=1), DAY)
    before, today = q.days
    assert before.seats == 0 and before.bind_rate is None and before.placement_coverage is None
    assert before.skew_rate is None
    assert (today.seats, today.open_seats, today.table_sessions) == (4, 4, 2)
    assert today.bind_rate == 0.25 and today.correction_rate == 0.25
    assert today.placement_coverage == 0.5
    assert today.track_events == 4 and today.skew_rate == 0.25
    async with UnitOfWork() as s:
        e = await error(quality.daily(s, DAY - timedelta(days=31), DAY))
    assert e.code == "DAT_RANGE"


async def test_scan_issues_idempotent_resolve_and_ignore(monkeypatch):
    """S9c-AC-02、03、05（扫描部分）。"""
    t = await setup_pricing()
    # 前一营业日（12-04 18:00 上海）开始、一直没结束 → 未结束 + 超长
    clock.set_clock(clock.FrozenClock(T0 - timedelta(hours=24)))
    old = await register(t.ids["T001"], 1)
    clock.set_clock(clock.FrozenClock(T0))
    advance(60)
    # 今天一个正常结账的
    ok = await register(t.ids["T002"], 1)
    advance(30)
    co = await _start([ok.seats[0].id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    async with UnitOfWork() as s:
        s.add(
            Outbox(
                id=uuid.uuid4(),
                event_type="TEST_EVENT",
                schema_version=1,
                occurred_at=clock.now(),
                payload={},
                envelope={},
                status="FAILED",
                attempts=8,
            )
        )
        s.add(JobState(name="test.job", last_started_at=clock.now(), last_error="boom"))
    await _track(clock.now(), 18)
    await _track(T0 - timedelta(days=30), 2)  # 20 条里 2 条偏差 = 10%
    # 备份目录为空 → 过期
    monkeypatch.setattr(backups, "get_settings", lambda: Settings(backup_dir="/nonexistent-dir"))

    first = await _scan()
    kinds = sorted(i.kind for i in await _issues(status="OPEN"))
    assert kinds == [
        "BACKUP_STALE",
        "EVENT_FAILED",
        "JOB_FAILING",
        "LONG_SEAT",
        "OPEN_PAST_DAY",
        "TRACK_SKEW",
    ]
    assert first.opened == 6
    long = next(i for i in await _issues(kind="LONG_SEAT"))
    assert long.ref_id == str(old.seats[0].id) and long.detail["minutes"] > 12 * 60
    assert "boom" not in str([i.detail for i in await _issues()])  # 错误原文不外传
    # 重复扫描不重复生成
    again = await _scan()
    assert again.opened == 0 and len(await _issues()) == 6

    # 忽略：必须有原因、写审计；只有未处理的能忽略
    stale = next(i for i in await _issues(kind="BACKUP_STALE"))
    async with UnitOfWork() as s:
        await quality.ignore(s, stale.id, "备份在外部做", actor=MANAGER)
    async with UnitOfWork() as s:
        e = await error(quality.ignore(s, stale.id, "再来", actor=MANAGER))
        assert e.code == "DAT_ISSUE_NOT_OPEN"
        audit = await s.scalar(select(AuditLog).where(AuditLog.action == "dat.quality.ignore"))
        assert audit is not None and audit.reason == "备份在外部做"
    async with client(MANAGER) as c:
        r = await c.post(f"/api/v1/dat/quality/issues/{stale.id}/ignore", json={"reason": " "})
        assert r.status_code == 422

    # 条件消失：结掉旧玩家、事件和任务恢复 → 自动恢复；忽略的保持忽略
    co = await _start([old.seats[0].id])
    await _cash(co.order.id, co.order.total_fen)
    await drain()
    async with UnitOfWork() as s:
        for o in await s.scalars(select(Outbox).where(Outbox.event_type == "TEST_EVENT")):
            o.status = "DONE"
        job = await s.get(JobState, "test.job")
        assert job is not None
        job.last_error = None
    res = await _scan()
    status = {i.kind: i.status for i in await _issues()}
    assert status["OPEN_PAST_DAY"] == "RESOLVED" and status["EVENT_FAILED"] == "RESOLVED"
    assert status["JOB_FAILING"] == "RESOLVED"
    assert status["LONG_SEAT"] == "OPEN"  # 结账了但确实计时超过 12 小时
    assert status["BACKUP_STALE"] == "IGNORED"
    assert res.resolved == 3

    # 再次出现时重新打开
    async with UnitOfWork() as s:
        job = await s.get(JobState, "test.job")
        assert job is not None
        job.last_error = "again"
    assert (await _scan()).opened == 1
    async with UnitOfWork() as s:
        rows = list(await s.scalars(select(QualityIssue).where(QualityIssue.kind == "JOB_FAILING")))
    assert len(rows) == 1 and rows[0].status == "OPEN" and rows[0].resolved_at is None


async def test_backup_list_and_stale(tmp_path, monkeypatch):
    """S9c-AC-05：列表按时间倒序；有新备份时不报过期。"""
    await setup_pricing()
    monkeypatch.setattr(backups, "get_settings", lambda: Settings(backup_dir=str(tmp_path)))
    now = clock.now().timestamp()
    for name, age_h in (("old.dump", 72), ("new.dump", 2)):
        p = tmp_path / name
        p.write_bytes(b"x" * 10)
        os.utime(p, (now - age_h * 3600, now - age_h * 3600))
    (tmp_path / "half.dump.partial").write_bytes(b"x")
    assert [f.name for f in backups.list_backups()] == ["new.dump", "old.dump"]
    # S32-AC-09：只有数据库、没有同名 .files 的不算完整备份
    (tmp_path / "old.files").mkdir()
    await _scan()
    stale = [i for i in await _issues() if i.kind == "BACKUP_STALE"]
    assert len(stale) == 1 and stale[0].status == "OPEN"
    (tmp_path / "new.files").mkdir()
    await _scan()
    assert [i.status for i in await _issues() if i.kind == "BACKUP_STALE"] == ["RESOLVED"]
    _, mgr = await make_staff("m", role="manager")
    async with client(mgr) as c:
        r = await c.get("/api/v1/dat/backups")
    assert r.status_code == 200 and r.json()["configured"] and len(r.json()["files"]) == 2


async def test_exports(monkeypatch):
    """S9c-AC-04：四种 CSV；不含个人资料；写审计；无权限 403；超限 400。"""
    t = await setup_pricing()
    w = await make_world()
    _, _, copy = await make_copy(w, "卡坦")
    u = await customer("小明")
    s1 = await register(t.ids["T001"], 2, [await identity_code(u)])
    async with UnitOfWork() as s:
        await gam.place(s, copy.id, PlaceIn(table_id=t.ids["T001"]), actor=CLERK)
    advance(90)
    co = await _start([x.id for x in s1.seats])
    await _cash(co.order.id, co.order.total_fen)
    await drain()

    _, mgr = await make_staff("m", role="manager")
    _, staff = await make_staff("x")
    out = {}
    async with client(mgr) as c:
        for kind in ("seats", "orders", "placements", "events"):
            r = await c.get(
                f"/api/v1/dat/exports/{kind}", params={"start": "2026-12-05", "end": "2026-12-05"}
            )
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
            assert "attachment" in r.headers["content-disposition"]
            out[kind] = r.content.decode("utf-8")
        r = await c.get(
            "/api/v1/dat/exports/seats", params={"start": "2026-11-01", "end": "2026-12-05"}
        )
        assert r.status_code == 400
    async with client(staff) as c:
        r = await c.get(
            "/api/v1/dat/exports/seats", params={"start": "2026-12-05", "end": "2026-12-05"}
        )
        assert r.status_code == 403

    seats = out["seats"].splitlines()
    assert seats[0].startswith("﻿营业日,桌号,玩家ID")
    assert len(seats) == 3 and all(",T001," in line for line in seats[1:])
    assert sorted(line.split(",")[7] for line in seats[1:]) == ["否", "是"]
    assert ",90," in seats[1]
    orders = out["orders"].splitlines()
    assert len(orders) == 2 and orders[1].endswith(
        f",{exports.yuan(co.order.total_fen)},{exports.yuan(co.order.total_fen)},0.00"
    )
    assert "卡坦" in out["placements"]
    assert "PLAYER_BOUND" in out["events"] or "SEAT" in out["events"]
    # 不含个人资料：昵称、用户 ID 都不出现在表格类导出里
    assert u.user_id is not None
    for kind in ("seats", "orders", "placements"):
        assert "小明" not in out[kind] and str(u.user_id) not in out[kind]
    async with UnitOfWork() as s:
        n = len(list(await s.scalars(select(AuditLog).where(AuditLog.action == "dat.export"))))
    assert n == 4
    assert exports.yuan(5) == "0.05" and exports.yuan(-1234) == "-12.34"
