import uuid
from dataclasses import dataclass

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.permissions import ALL_CODES
from app.core.store import current_store_id
from app.gam import service
from app.gam.schemas import CopyIn, EditionIn, TermIn, TitleIn
from app.str import service as str_service
from app.str.schemas import ShelfIn
from tests.perms import STAFF_DEFAULT_CODES
from tests.str.helpers import HOURS

MANAGER = Principal(
    actor_type="USER",
    actor_id="manager",
    staff_id=uuid.uuid4(),
    role_code="manager",
    permissions=frozenset(ALL_CODES),
)
CLERK = Principal(
    actor_type="USER",
    actor_id="clerk",
    staff_id=uuid.uuid4(),
    role_code="staff",
    permissions=frozenset(STAFF_DEFAULT_CODES),
)


@dataclass
class World:
    shelves: dict[str, uuid.UUID]
    terms: dict[str, uuid.UUID]


async def make_world() -> World:
    """门店、两个货架各两层、词表（机制：合作、推理；标签：新手友好）。"""
    async with UnitOfWork() as s:
        await str_service.ensure_store(
            s, store_id=current_store_id(), code="S001", name="测试店", business_hours=HOURS
        )
        shelves: dict[str, uuid.UUID] = {}
        for r in ("R001", "R002"):
            rack = await str_service.create_shelf(s, ShelfIn(code=r), actor=MANAGER)
            shelves[r] = rack.id
            for lv in ("L01", "L02"):
                layer = await str_service.create_shelf(
                    s, ShelfIn(code=f"{r}-{lv}", parent_id=rack.id), actor=MANAGER
                )
                shelves[layer.code] = layer.id
        terms = {}
        for kind, name in (("MECHANIC", "合作"), ("MECHANIC", "推理"), ("STAFF_TAG", "新手友好")):
            t = await service.create_term(s, TermIn(kind=kind, name=name), actor=MANAGER)  # type: ignore[arg-type]
            terms[name] = t.id
    return World(shelves=shelves, terms=terms)


def title_in(name: str, **kw) -> TitleIn:  # type: ignore[no-untyped-def]
    base = dict(name=name, difficulty=2, min_players=2, max_players=4, duration_min=60)
    base.update(kw)
    return TitleIn(**base)  # type: ignore[arg-type]


async def make_copy(world: World, name: str = "卡坦", shelf: str = "R001-L01"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        title = await service.create_title(s, title_in(name), actor=MANAGER)
        ed = await service.create_edition(
            s, EditionIn(title_id=title.id, name="中文版", language="中文"), actor=MANAGER
        )
        (copy,) = await service.create_copies(
            s, CopyIn(edition_id=ed.id, home_shelf_zone_id=world.shelves[shelf]), actor=MANAGER
        )
    return title, ed, copy
