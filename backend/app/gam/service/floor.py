"""在店状态（S10b，C-01 首页地图、M-01）：桌位状态 + 在桌桌游 + 匿名在桌人数（S14h），不含玩家信息。

组合 STR 的桌位、地图和营业时间，SES 的桌位占用状态，以及 GAM 自己的在桌记录。
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.store import current_store_id
from app.gam.models import ON_SHELF, GameCopy, GameEdition, GameTitle, TablePlacement
from app.gam.schemas import FloorLevel, FloorOut, FloorStore, FloorTable
from app.ses import service as ses_service
from app.str import service as str_service


async def _games_by_table(session: AsyncSession) -> dict[uuid.UUID, list[str]]:
    rows = await session.execute(
        select(TablePlacement.table_id, GameTitle.name)
        .join(GameCopy, GameCopy.asset_id == TablePlacement.copy_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(TablePlacement.store_id == current_store_id(), TablePlacement.ended_at.is_(None))
        .order_by(TablePlacement.placed_at)
    )
    out: dict[uuid.UUID, list[str]] = {}
    for table_id, name in rows.all():
        names = out.setdefault(table_id, [])
        if name not in names:
            names.append(name)
    return out


async def floor(session: AsyncSession) -> FloorOut:
    now = clock.now()
    store = await str_service.get_store(session)
    day = await str_service.business_day(session, now)
    hours = await str_service.business_hours_on(session, day)
    tables = await str_service.list_tables(session)
    states = await ses_service.table_states(session)
    people = await ses_service.people_at_tables(session)
    games = await _games_by_table(session)
    layout = await str_service.get_layout(session)
    on_shelf = (
        await session.execute(select(func.count()).where(GameCopy.status == ON_SHELF))
    ).scalar_one()
    out_tables = []
    for t in tables:
        status = "OFF" if t.service_status != "IN_SERVICE" else states.get(t.id, "FREE")
        out_tables.append(
            FloorTable(
                id=t.id,
                code=t.code,
                short_code=t.short_code,
                name=t.name,
                capacity=t.capacity,
                status=status,  # type: ignore[arg-type]
                games=games.get(t.id, []) if status == "BUSY" else [],
                people=people.get(t.id, 0) if status == "BUSY" else 0,
            )
        )
    usable = [t for t in out_tables if t.status != "OFF"]
    return FloorOut(
        store=FloorStore(
            name=store.name,
            open_today=hours is not None,
            opens_at=hours[0] if hours else None,
            closes_at=hours[1] if hours else None,
            open_now=hours is not None and hours[0] <= now < hours[1],
        ),
        free=sum(1 for t in usable if t.status == "FREE"),
        total=len(usable),
        tables=out_tables,
        cols=layout.cols,
        rows=layout.rows,
        copies_on_shelf=on_shelf,
        floors=[FloorLevel(code=f.code, name=f.name) for f in layout.floors],
        elements=[e.model_dump(mode="json") for e in layout.elements],
    )
