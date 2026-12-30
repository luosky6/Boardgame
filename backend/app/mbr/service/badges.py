"""徽章（S18，MBR-11）：店长配置徽章定义；达成后永久保留，改门槛或下架不收回（下架的不展示）。

每个徽章最多分三级（铜、银、金，展示见 packages/badge-art）：达到哪一级的门槛就升到哪一级，
级别只升不降。

进度口径：玩过的作品沿用 S16（GAM played_titles）；到店 = 有绑定玩家的营业日数；
机制 = 玩过的、带指定机制的不同作品数；打分 = 当前打过分的作品数。只有本人能看。
"""

import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.ids import new_id
from app.core.store import current_store_id
from app.mbr.models import UserBadge
from app.mbr.schemas import BadgeDef, BadgeOut, BadgeSettings
from app.mbr.service.ports import services
from app.plt.service import audit, config

SETTINGS_KEY = "mbr.badges"

DEFAULT_BADGES = [
    BadgeDef(
        code="FIRST_VISIT",
        icon="door",
        name="初来乍到",
        description="欢迎第一次来玩",
        kind="VISITS",
        threshold=1,
    ),
    BadgeDef(
        code="REGULAR",
        icon="stamp",
        name="常客",
        description="常来常往",
        kind="VISITS",
        threshold=10,
        threshold_2=20,
        threshold_3=40,
    ),
    BadgeDef(
        code="OLD_FRIEND",
        icon="home",
        name="老朋友",
        description="店里的老朋友",
        kind="VISITS",
        threshold=50,
        threshold_2=100,
        threshold_3=200,
    ),
    BadgeDef(
        code="EXPLORER",
        icon="meeple",
        name="见多识广",
        description="什么都想试一试",
        kind="TITLES_PLAYED",
        threshold=10,
        threshold_2=20,
        threshold_3=30,
    ),
    BadgeDef(
        code="ENCYCLOPEDIA",
        icon="boxes",
        name="桌游百科",
        description="店里的桌游玩了个遍",
        kind="TITLES_PLAYED",
        threshold=50,
        threshold_2=100,
        threshold_3=200,
    ),
    BadgeDef(
        code="DETECTIVE",
        icon="magnifier",
        name="推理达人",
        description="擅长找出真相",
        kind="MECHANIC",
        threshold=5,
        threshold_2=10,
        threshold_3=20,
    ),
    BadgeDef(
        code="TEAMMATE",
        icon="rings",
        name="合作伙伴",
        description="一起赢才是真的赢",
        kind="MECHANIC",
        threshold=5,
        threshold_2=10,
        threshold_3=20,
    ),
    BadgeDef(
        code="CRITIC",
        icon="comment",
        name="点评家",
        description="帮大家挑到好游戏",
        kind="RATINGS",
        threshold=10,
        threshold_2=30,
        threshold_3=60,
    ),
]


async def get_settings(session: AsyncSession) -> BadgeSettings:
    value = await config.get(session, SETTINGS_KEY)
    return BadgeSettings.model_validate(value) if value else BadgeSettings(badges=DEFAULT_BADGES)


async def put_settings(
    session: AsyncSession, data: BadgeSettings, *, actor: Principal
) -> BadgeSettings:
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
        action="mbr.badges.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def _progress(
    session: AsyncSession, user_id: uuid.UUID, defs: list[BadgeDef]
) -> dict[str, int]:
    kinds = {d.kind for d in defs}
    out: dict[str, int] = {}
    if kinds & {"TITLES_PLAYED", "MECHANIC"}:
        played = await services().gam.played_titles(session, user_id)
        out["TITLES_PLAYED"] = len(played)
        if "MECHANIC" in kinds:
            profiles = await services().gam.title_profiles(session, list(played))
            for d in defs:
                if d.kind == "MECHANIC" and d.mechanic:
                    out[f"MECHANIC:{d.mechanic}"] = sum(
                        1 for p in profiles.values() if d.mechanic in p.mechanics
                    )
    if "VISITS" in kinds:
        out["VISITS"] = len(
            {b.business_day for b in await services().ses.user_seats(session, user_id)}
        )
    if "RATINGS" in kinds:
        out["RATINGS"] = await services().gam.rated_count(session, user_id)
    return out


def _value(d: BadgeDef, progress: dict[str, int]) -> int:
    key = f"MECHANIC:{d.mechanic}" if d.kind == "MECHANIC" else d.kind
    return progress.get(key, 0)


async def check(session: AsyncSession, user_id: uuid.UUID) -> list[BadgeOut]:
    """检查并发放达成的徽章，返回上架徽章的进度（含已获得时间）。"""
    defs = [d for d in (await get_settings(session)).badges if d.active]
    if not defs:
        return []
    progress = await _progress(session, user_id, defs)
    now = clock.now()
    for d in defs:
        tier = _tier(d, _value(d, progress))
        if tier:
            stmt = insert(UserBadge).values(
                id=new_id(),
                store_id=current_store_id(),
                user_id=user_id,
                badge_code=d.code,
                awarded_at=now,
                tier=tier,
                tier_awarded_at=now,
            )
            # 级别只升不降：门槛改高、徽章下架都不收回
            await session.execute(
                stmt.on_conflict_do_update(
                    constraint="uq_user_badge",
                    set_={"tier": stmt.excluded.tier, "tier_awarded_at": now},
                    where=UserBadge.tier < stmt.excluded.tier,
                )
            )
    got = {
        b.badge_code: b
        for b in await session.scalars(
            select(UserBadge).where(
                UserBadge.store_id == current_store_id(), UserBadge.user_id == user_id
            )
        )
    }
    out = []
    for d in defs:
        ts = d.thresholds
        mine = got.get(d.code)
        tier = min(mine.tier, len(ts)) if mine else 0
        out.append(
            BadgeOut(
                code=d.code,
                name=d.name,
                description=d.description,
                kind=d.kind,
                threshold=ts[min(tier, len(ts) - 1)],
                thresholds=ts,
                tier=tier,
                mechanic=d.mechanic,
                icon=d.icon,
                progress=min(_value(d, progress), ts[-1]),
                awarded_at=mine.awarded_at if mine else None,
                tier_awarded_at=mine.tier_awarded_at if mine else None,
            )
        )
    return out


def _tier(d: BadgeDef, value: int) -> int:
    return sum(1 for t in d.thresholds if value >= t)


async def check_quietly(session: AsyncSession, user_ids: list[uuid.UUID]) -> None:
    for uid in user_ids:
        await check(session, uid)


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(UserBadge).where(UserBadge.user_id == user_id))
