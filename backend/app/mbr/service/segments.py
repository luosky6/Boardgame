"""顾客生命周期与 RFM 分群（MBR-10，S13b spec §3）。

- 数据只来自其他模块的 service：SES 到店、TXN 消费、IAM 用户列表；会员卡是本模块的表。
- 画像是快照：每个营业日整店刷新一次（定时任务或手动），阶段变化时触发自动化运营（§4）。
- 门店第一次刷新只建基线，不触发。
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr.models import (
    ACTIVE,
    SEGMENTS,
    STAGES,
    CustomerProfile,
    Membership,
    SegmentRefresh,
)
from app.mbr.schemas import (
    ProfileRow,
    RefreshOut,
    RfCell,
    SegmentCount,
    SegmentSettings,
    SegmentSummary,
    StageCount,
)
from app.plt.service import audit, config
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn

SETTINGS_KEY = "mbr.segments"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="mbr.segments")
LIST_MAX = 500


# ---------- 设置 ----------


async def get_settings(session: AsyncSession) -> SegmentSettings:
    value = await config.get(session, SETTINGS_KEY)
    return SegmentSettings.model_validate(value) if value else SegmentSettings()


async def put_settings(
    session: AsyncSession, data: SegmentSettings, *, actor: Principal
) -> SegmentSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="mbr.segment.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        SegmentSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


# ---------- 计算（纯函数） ----------


def stage_of(s: SegmentSettings, today: date, first: date | None, last: date | None) -> str:
    if first is None or last is None:
        return "NEVER"
    if (today - first).days < s.new_days:
        return "NEW"
    idle = (today - last).days
    if idle < s.active_days:
        return "ACTIVE"
    if idle < s.lost_days:
        return "DORMANT"
    return "LOST"


def scores(
    s: SegmentSettings, today: date, last: date | None, visit_days: int, spend_fen: int
) -> tuple[int, int, int]:
    if last is None:
        r = 0
    else:
        idle = (today - last).days
        r = 3 if idle <= s.r_days[0] else 2 if idle <= s.r_days[1] else 1
    f = 3 if visit_days >= s.f_days[0] else 2 if visit_days >= s.f_days[1] else min(visit_days, 1)
    m = 3 if spend_fen >= s.m_fen[0] else 2 if spend_fen >= s.m_fen[1] else 1 if spend_fen else 0
    return r, f, m


def segment_of(r: int, f: int, m: int) -> str:
    if r == 0:
        return "NONE"
    if r == 3 and f >= 2 and m == 3:
        return "VALUE"
    if r == 1 and f >= 2 and m >= 2:
        return "RETAIN"
    if r == 3 and f <= 1:
        return "POTENTIAL"
    return "GENERAL"


# ---------- 刷新 ----------


async def _member_ids(session: AsyncSession, today: date) -> set[uuid.UUID]:
    rows = await session.scalars(
        select(Membership.user_id).where(
            Membership.store_id == current_store_id(),
            Membership.status == ACTIVE,
            Membership.valid_from_day <= today,
            Membership.valid_to_day >= today,
        )
    )
    return set(rows)


async def refresh(session: AsyncSession, *, actor: Principal = SYSTEM) -> RefreshOut:
    """整店刷新画像；阶段变化的顾客交给自动化运营。同一时刻只有一个刷新（行锁）。"""
    from app.mbr.service import automation  # 避免循环导入

    store = current_store_id()
    now = clock.now()
    today = await str_service.business_day(session, now)
    prev = await session.scalar(
        select(SegmentRefresh).where(SegmentRefresh.store_id == store).with_for_update()
    )
    baseline = prev is None
    s = await get_settings(session)
    window_start = today - timedelta(days=s.window_days - 1)
    t0, _ = await str_service.day_bounds(session, window_start, window_start)

    users = await iam.active_user_ids(session)
    visits = await ses.visit_summary(session, window_start)
    spend = await txn.spend_by_user(session, t0)
    members = await _member_ids(session, today)
    old = {
        p.user_id: p
        for p in await session.scalars(
            select(CustomerProfile).where(CustomerProfile.store_id == store).with_for_update()
        )
    }

    entered: list[CustomerProfile] = []
    for uid in users:
        v = visits.get(uid)
        first, last = (v.first_day, v.last_day) if v else (None, None)
        days = v.days_in_window if v else 0
        fen = spend.get(uid, 0)
        stage = stage_of(s, today, first, last)
        r, f, m = scores(s, today, last, days, fen)
        p = old.pop(uid, None)
        changed = p is None or p.stage != stage
        if p is None:
            p = CustomerProfile(user_id=uid, store_id=store, stage=stage, stage_since=today)
            session.add(p)
        elif changed:
            p.stage, p.stage_since = stage, today
        p.first_visit_day, p.last_visit_day, p.visit_days, p.spend_fen = first, last, days, fen
        p.r, p.f, p.m, p.segment = r, f, m, segment_of(r, f, m)
        p.is_member = uid in members
        p.refreshed_at = now
        if changed and not baseline:
            entered.append(p)
    if old:  # 注销或不再存在的用户
        await session.execute(delete(CustomerProfile).where(CustomerProfile.user_id.in_(list(old))))
    await session.flush()

    triggered = await automation.run_for(session, entered, today) if entered else 0
    if prev is None:
        prev = SegmentRefresh(store_id=store)
        session.add(prev)
    prev.business_day, prev.refreshed_at = today, now
    prev.users, prev.triggered = len(users), triggered
    await session.flush()
    if actor.actor_type != "SYSTEM":
        await audit.record(
            session,
            actor=actor,
            action="mbr.segment.refresh",
            target_type="store",
            target_id=store,
            after={"users": len(users), "triggered": triggered, "baseline": baseline},
        )
    out = await summary(session)
    return RefreshOut(**out.model_dump(), triggered=triggered, baseline=baseline)


async def refresh_if_due(session: AsyncSession) -> bool:
    """定时任务：当前营业日还没刷新过才刷新。"""
    today = await str_service.business_day(session, clock.now())
    done = await session.scalar(
        select(SegmentRefresh.business_day).where(SegmentRefresh.store_id == current_store_id())
    )
    if done == today:
        return False
    await refresh(session)
    return True


# ---------- 查询 ----------


async def summary(session: AsyncSession) -> SegmentSummary:
    store = current_store_id()
    ref = await session.scalar(select(SegmentRefresh).where(SegmentRefresh.store_id == store))
    rows = list(
        (
            await session.execute(
                select(
                    CustomerProfile.stage,
                    CustomerProfile.segment,
                    CustomerProfile.r,
                    CustomerProfile.f,
                    CustomerProfile.is_member,
                ).where(CustomerProfile.store_id == store)
            )
        ).all()
    )
    stage_n = Counter(st for st, *_ in rows)
    stage_m = Counter(st for st, _, _, _, mem in rows if mem)
    seg_n = Counter(seg for _, seg, *_ in rows)
    rf = Counter((r, f) for _, _, r, f, _ in rows if r > 0)
    return SegmentSummary(
        refreshed_at=ref.refreshed_at if ref else None,
        business_day=ref.business_day if ref else None,
        total=len(rows),
        stages=[StageCount(stage=st, users=stage_n[st], members=stage_m[st]) for st in STAGES],  # type: ignore[arg-type]
        segments=[SegmentCount(segment=sg, users=seg_n[sg]) for sg in SEGMENTS],  # type: ignore[arg-type]
        rf=[RfCell(r=r, f=f, users=rf[(r, f)]) for r in (3, 2, 1) for f in (1, 2, 3)],
    )


async def list_profiles(
    session: AsyncSession,
    *,
    stage: str | None = None,
    segment: str | None = None,
    member: bool | None = None,
    limit: int = 200,
) -> list[ProfileRow]:
    stmt = select(CustomerProfile).where(CustomerProfile.store_id == current_store_id())
    if stage:
        stmt = stmt.where(CustomerProfile.stage == stage)
    if segment:
        stmt = stmt.where(CustomerProfile.segment == segment)
    if member is not None:
        stmt = stmt.where(CustomerProfile.is_member.is_(member))
    stmt = stmt.order_by(
        CustomerProfile.spend_fen.desc(), CustomerProfile.last_visit_day.desc().nulls_last()
    ).limit(min(limit, LIST_MAX))
    profiles = list(await session.scalars(stmt))
    labels = await iam.user_labels(session, [p.user_id for p in profiles])
    out = []
    for p in profiles:
        lab = labels.get(p.user_id)
        out.append(
            ProfileRow(
                user_id=p.user_id,
                user_code=lab.code if lab else "—",
                nickname=lab.nickname if lab else None,
                stage=p.stage,  # type: ignore[arg-type]
                stage_since=p.stage_since,
                first_visit_day=p.first_visit_day,
                last_visit_day=p.last_visit_day,
                visit_days=p.visit_days,
                spend_fen=p.spend_fen,
                r=p.r,
                f=p.f,
                m=p.m,
                segment=p.segment,  # type: ignore[arg-type]
                is_member=p.is_member,
            )
        )
    return out


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销：删除画像（执行记录由 automation.delete_user 删除）。"""
    await session.execute(delete(CustomerProfile).where(CustomerProfile.user_id == user_id))
