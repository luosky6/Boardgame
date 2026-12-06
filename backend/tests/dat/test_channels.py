"""S13a 获客渠道与营销活动（S13a spec §7：S13a-AC-06~08）。"""

import uuid
from datetime import date

from sqlalchemy import select

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.dat import hooks as _dat_hooks  # noqa: F401 — 订阅 USER_REGISTERED / USER_DELETED
from app.dat.models import Acquisition
from app.dat.schemas import CampaignIn, ChannelIn, ChannelUpdate, TrackIn
from app.dat.service import channels, tracking
from app.iam import service as iam
from app.plt.dispatcher import Dispatcher
from tests.iam.helpers import principal
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, error, identity_code, register
from tests.txn.helpers import MANAGER, setup_pricing

DAY = date(2026, 12, 5)


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def login(name: str, channel: str | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        out = await iam.login_wechat(s, f"mock:{name}", channel)
    await drain()
    return out


async def new_channel(code: str, campaign_id: uuid.UUID | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await channels.create_channel(
            s, ChannelIn(code=code, name=code.upper(), campaign_id=campaign_id), actor=MANAGER
        )


async def source(user_id: uuid.UUID) -> Acquisition | None:
    async with UnitOfWork() as s:
        return await s.scalar(select(Acquisition).where(Acquisition.user_id == user_id))


async def report(campaign_id: uuid.UUID | None = None):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await channels.report(s, DAY, DAY, campaign_id)


def opened(code: str, n: int = 1) -> TrackIn:
    return TrackIn(
        events=[
            {
                "id": str(uuid.uuid4()),
                "event_name": "channel_open",
                "occurred_at": clock.now().isoformat(),
                "client_id": f"c{i}",
                "app": "miniapp-customer",
                "props": {"channel": code},
            }
            for i in range(n)
        ]
    )


async def test_manage_campaigns_and_channels():
    """S13a-AC-06：建活动和渠道；编号重复、格式不对；店员不能改。"""
    await setup_pricing()
    async with UnitOfWork() as s:
        camp = await channels.create_campaign(
            s, CampaignIn(name="开学季", starts_on=DAY, note="地推"), actor=MANAGER
        )
    ch = await new_channel("flyer-1", camp.id)
    assert ch.url.endswith("/c/flyer-1") and ch.campaign_name == "开学季" and ch.active
    assert (await error(new_channel("flyer-1"))).code == "DAT_CHANNEL_CODE_TAKEN"
    async with client(MANAGER) as c:
        bad = await c.post(
            "/api/v1/dat/channels",
            json={"code": "Bad Code", "name": "x"},
            headers={"Idempotency-Key": "k1"},
        )
        assert bad.status_code in (400, 422)
        listed = (await c.get("/api/v1/dat/channels")).json()
        assert [x["code"] for x in listed] == ["flyer-1"]
    async with client(CLERK) as c:
        r = await c.put(
            f"/api/v1/dat/channels/{ch.id}",
            json={"name": "改名", "campaign_id": None, "active": False, "version": ch.version},
            headers={"Idempotency-Key": "k2"},
        )
        assert r.status_code == 403
    async with UnitOfWork() as s:
        out = await channels.update_channel(
            s, ch.id, ChannelUpdate(name="传单", active=False, version=ch.version), actor=MANAGER
        )
    assert out.name == "传单" and not out.active and out.campaign_id is None
    async with UnitOfWork() as s:
        e = await error(
            channels.update_channel(
                s, ch.id, ChannelUpdate(name="x", active=True, version=ch.version), actor=MANAGER
            )
        )
    assert e.code == "DAT_VERSION_CONFLICT"


async def test_attribution_first_touch_only():
    """S13a-AC-07：只有新用户带有效渠道编号时记来源；其余不记、登录照常。"""
    await setup_pricing()
    await new_channel("poster")
    off = await new_channel("old")
    async with UnitOfWork() as s:
        await channels.update_channel(
            s, off.id, ChannelUpdate(name="停用", active=False, version=off.version), actor=MANAGER
        )
    a = await login("alice", "poster")
    src = await source(a.user.id)
    assert src is not None and src.channel_id is not None

    b = await login("bob")  # 没带编号
    c = await login("carol", "old")  # 停用的渠道
    d = await login("dave", "nope")  # 不存在
    e = await login("erin", "BAD CODE!")  # 格式不对：IAM 直接忽略
    for u in (b, c, d, e):
        got = await source(u.user.id)
        assert got is not None and got.channel_id is None

    # 老用户再带编号登录：不改来源
    again = await login("bob", "poster")
    assert again.user.id == b.user.id
    assert (await source(b.user.id)).channel_id is None  # type: ignore[union-attr]


async def test_channel_report_and_deletion():
    """S13a-AC-08：打开次数、新用户、到过店；按活动筛选；注销后来源删除。"""
    tables = await setup_pricing("T001")
    async with UnitOfWork() as s:
        camp = await channels.create_campaign(
            s, CampaignIn(name="开学季", starts_on=DAY), actor=MANAGER
        )
    await new_channel("flyer", camp.id)
    await new_channel("poster")
    async with UnitOfWork() as s:
        await tracking.track(s, opened("flyer", 3), principal=None)
        await tracking.track(s, opened("poster"), principal=None)
    a = await login("alice", "flyer")
    b = await login("bob", "flyer")
    await login("carol")
    # alice 到店（被绑定到玩家）
    pa = await principal(a.token)
    assert pa is not None
    await register(tables.ids["T001"], count=1, codes=[await identity_code(pa)])

    rep = await report()
    rows = {r.code: r for r in rep.rows}
    assert (rows["flyer"].opens, rows["flyer"].new_users, rows["flyer"].arrived) == (3, 2, 1)
    assert rows["flyer"].arrival_rate.value == 0.5
    assert (rows["poster"].opens, rows["poster"].new_users) == (1, 0)
    assert rows["poster"].arrival_rate.value is None
    assert (rep.total_new_users, rep.unattributed_new_users) == (3, 1)
    only = await report(camp.id)
    assert [r.code for r in only.rows] == ["flyer"]

    async with client(MANAGER) as c:
        r = await c.get("/api/v1/dat/channel-report", params={"start": str(DAY), "end": str(DAY)})
        assert r.status_code == 200 and len(r.json()["rows"]) == 2

    # 注销（bob 没在桌上）：来源删除，报表随之减少
    pb = await principal(b.token)
    assert pb is not None
    async with UnitOfWork() as s:
        assert await iam.delete_account(s, principal=pb) == []
    await drain()
    assert await source(b.user.id) is None
    assert (await report()).rows[0].new_users == 1
