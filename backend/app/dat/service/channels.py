"""获客渠道与营销活动（DAT-03，S13a spec §4）：管理、新用户来源记录、渠道报表。

- 来源只记新用户的第一次（first-touch），由 IAM 的 USER_REGISTERED 带来渠道编号；
  每个新用户都记一条（没有来源时渠道为空），用来算"没有来源"的新用户数。
- 打开次数来自埋点 channel_open（前端行为，按设备不去重）。
"""

import uuid
from collections import Counter
from datetime import date, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat.models import Acquisition, AnalyticsEvent, Campaign, Channel
from app.dat.schemas import (
    CampaignIn,
    CampaignOut,
    CampaignUpdate,
    ChannelIn,
    ChannelOut,
    ChannelReport,
    ChannelRow,
    ChannelUpdate,
)
from app.dat.service.ops_report import check_range, ratio
from app.plt.service import audit
from app.ses import service as ses
from app.str import service as str_service


def channel_url(code: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/c/{code}"


# ---------- 营销活动 ----------


def _campaign_out(c: Campaign) -> CampaignOut:
    return CampaignOut(
        id=c.id,
        name=c.name,
        starts_on=c.starts_on,
        ends_on=c.ends_on,
        note=c.note,
        created_at=c.created_at,
        version=c.version,
    )


async def _campaign(session: AsyncSession, cid: uuid.UUID, *, lock: bool = False) -> Campaign:
    stmt = select(Campaign).where(Campaign.id == cid, Campaign.store_id == current_store_id())
    if lock:
        stmt = stmt.with_for_update()
    c = await session.scalar(stmt)
    if c is None:
        raise NotFound("DAT_CAMPAIGN_NOT_FOUND", "营销活动不存在")
    return c


async def list_campaigns(session: AsyncSession) -> list[CampaignOut]:
    rows = await session.scalars(
        select(Campaign)
        .where(Campaign.store_id == current_store_id())
        .order_by(Campaign.starts_on.desc(), Campaign.created_at.desc())
    )
    return [_campaign_out(c) for c in rows]


async def create_campaign(
    session: AsyncSession, data: CampaignIn, *, actor: Principal
) -> CampaignOut:
    c = Campaign(
        id=new_id(),
        store_id=current_store_id(),
        name=data.name,
        starts_on=data.starts_on,
        ends_on=data.ends_on,
        note=data.note or None,
        created_at=clock.now(),
        version=1,
    )
    session.add(c)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.campaign.create",
        target_type="campaign",
        target_id=c.id,
        after=data.model_dump(mode="json"),
    )
    return _campaign_out(c)


async def update_campaign(
    session: AsyncSession, cid: uuid.UUID, data: CampaignUpdate, *, actor: Principal
) -> CampaignOut:
    c = await _campaign(session, cid, lock=True)
    if c.version != data.version:
        raise Conflict("DAT_VERSION_CONFLICT", "活动已在别处修改，请刷新后重试")
    before = _campaign_out(c).model_dump(mode="json")
    c.name, c.starts_on, c.ends_on, c.note = data.name, data.starts_on, data.ends_on, data.note
    c.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.campaign.update",
        target_type="campaign",
        target_id=c.id,
        before=before,
        after=data.model_dump(mode="json", exclude={"version"}),
    )
    return _campaign_out(c)


# ---------- 渠道 ----------


async def _channel_outs(session: AsyncSession, rows: list[Channel]) -> list[ChannelOut]:
    names = {
        c.id: c.name
        for c in await session.scalars(
            select(Campaign).where(Campaign.store_id == current_store_id())
        )
    }
    return [
        ChannelOut(
            id=ch.id,
            code=ch.code,
            name=ch.name,
            campaign_id=ch.campaign_id,
            campaign_name=names.get(ch.campaign_id) if ch.campaign_id else None,
            active=ch.active,
            url=channel_url(ch.code),
            created_at=ch.created_at,
            version=ch.version,
        )
        for ch in rows
    ]


async def list_channels(session: AsyncSession) -> list[ChannelOut]:
    rows = await session.scalars(
        select(Channel).where(Channel.store_id == current_store_id()).order_by(Channel.code)
    )
    return await _channel_outs(session, list(rows.all()))


async def create_channel(session: AsyncSession, data: ChannelIn, *, actor: Principal) -> ChannelOut:
    if data.campaign_id:
        await _campaign(session, data.campaign_id)
    ch = Channel(
        id=new_id(),
        store_id=current_store_id(),
        code=data.code,
        name=data.name,
        campaign_id=data.campaign_id,
        active=True,
        created_at=clock.now(),
        version=1,
    )
    try:
        async with session.begin_nested():
            session.add(ch)
            await session.flush()
    except IntegrityError as e:
        raise Conflict("DAT_CHANNEL_CODE_TAKEN", f"渠道编号 {data.code} 已被使用") from e
    await audit.record(
        session,
        actor=actor,
        action="dat.channel.create",
        target_type="channel",
        target_id=ch.id,
        after=data.model_dump(mode="json"),
    )
    (out,) = await _channel_outs(session, [ch])
    return out


async def update_channel(
    session: AsyncSession, cid: uuid.UUID, data: ChannelUpdate, *, actor: Principal
) -> ChannelOut:
    ch = await session.scalar(
        select(Channel)
        .where(Channel.id == cid, Channel.store_id == current_store_id())
        .with_for_update()
    )
    if ch is None:
        raise NotFound("DAT_CHANNEL_NOT_FOUND", "渠道不存在")
    if ch.version != data.version:
        raise Conflict("DAT_VERSION_CONFLICT", "渠道已在别处修改，请刷新后重试")
    if data.campaign_id:
        await _campaign(session, data.campaign_id)
    before = {
        "name": ch.name,
        "campaign_id": str(ch.campaign_id) if ch.campaign_id else None,
        "active": ch.active,
    }
    ch.name, ch.campaign_id, ch.active = data.name, data.campaign_id, data.active
    ch.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="dat.channel.update",
        target_type="channel",
        target_id=ch.id,
        before=before,
        after=data.model_dump(mode="json", exclude={"version"}),
    )
    (out,) = await _channel_outs(session, [ch])
    return out


# ---------- 来源记录（订阅 USER_REGISTERED / USER_DELETED） ----------


async def on_user_registered(
    session: AsyncSession, user_id: uuid.UUID, code: str | None, at: datetime
) -> None:
    """新用户记一条来源；渠道不存在或已停用时记为没有来源。重复投递只记一条。"""
    channel_id = None
    if code:
        channel_id = await session.scalar(
            select(Channel.id).where(
                Channel.store_id == current_store_id(), Channel.code == code, Channel.active
            )
        )
    await session.execute(
        insert(Acquisition)
        .values(
            user_id=user_id, store_id=current_store_id(), channel_id=channel_id, attributed_at=at
        )
        .on_conflict_do_nothing()
    )


async def on_user_deleted(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(Acquisition).where(Acquisition.user_id == user_id))


# ---------- 渠道报表 ----------


async def report(
    session: AsyncSession, first: date, last: date, campaign_id: uuid.UUID | None = None
) -> ChannelReport:
    await check_range(session, first, last)
    t0, t1 = await str_service.day_bounds(session, first, last)
    store = current_store_id()
    stmt = select(Channel).where(Channel.store_id == store).order_by(Channel.code)
    if campaign_id is not None:
        stmt = stmt.where(Channel.campaign_id == campaign_id)
    channels = list((await session.scalars(stmt)).all())

    code_key = AnalyticsEvent.props["channel"].astext
    opens = Counter(
        {
            code: n
            for code, n in (
                await session.execute(
                    select(code_key, func.count())
                    .where(
                        AnalyticsEvent.store_id == store,
                        AnalyticsEvent.event_name == "channel_open",
                        AnalyticsEvent.business_day >= first,
                        AnalyticsEvent.business_day <= last,
                    )
                    .group_by(code_key)
                )
            ).all()
        }
    )
    acq = list(
        (
            await session.execute(
                select(Acquisition.user_id, Acquisition.channel_id).where(
                    Acquisition.store_id == store,
                    Acquisition.attributed_at >= t0,
                    Acquisition.attributed_at < t1,
                )
            )
        ).all()
    )
    users_by_channel: dict[uuid.UUID, list[uuid.UUID]] = {}
    for uid, cid in acq:
        if cid is not None:
            users_by_channel.setdefault(cid, []).append(uid)
    bound = await ses.first_bound_days(session, [u for u, c in acq if c is not None])

    rows = []
    for ch in channels:
        users = users_by_channel.get(ch.id, [])
        arrived = sum(1 for u in users if u in bound)
        rows.append(
            ChannelRow(
                channel_id=ch.id,
                code=ch.code,
                name=ch.name,
                campaign_id=ch.campaign_id,
                active=ch.active,
                opens=opens.get(ch.code, 0),
                new_users=len(users),
                arrived=arrived,
                arrival_rate=ratio(arrived, len(users)),
            )
        )
    return ChannelReport(
        start=first,
        end=last,
        rows=rows,
        total_new_users=len(acq),
        unattributed_new_users=sum(1 for _, c in acq if c is None),
    )
