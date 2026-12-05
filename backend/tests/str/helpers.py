from datetime import time

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.store import current_store_id
from app.str.domain import DayHours, WeeklyHours
from app.str.schemas import TableIn, TableTypeIn
from app.str.service import create_table, create_table_type, ensure_store

ACTOR = Principal(actor_type="USER", actor_id="manager")
HOURS = WeeklyHours(**{d: DayHours(open=time(12, 0), close=time(2, 0)) for d in ("fri", "sat")})


async def make_store_with_table(code: str = "T001"):
    async with UnitOfWork() as s:
        await ensure_store(
            s, store_id=current_store_id(), code="S001", name="测试店", business_hours=HOURS
        )
        tt = await create_table_type(s, TableTypeIn(code="STD", name="标准桌"), actor=ACTOR)
        table = await create_table(
            s, TableIn(code=code, capacity=4, table_type_id=tt.id), actor=ACTOR
        )
    return tt, table
