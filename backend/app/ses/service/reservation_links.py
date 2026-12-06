"""预约与入桌登记的衔接（S7a spec §4.2、§4.3）。

RSV 依赖 SES（经 GAM），SES 不能反过来导入 RSV，所以由 RSV 在启动时注册：
- 预留查询：桌况显示"已预定"、登记到被预留的桌时要求二次确认；
- 到店关联：登记时带 reservation_id，预检可关联，登记成功的同一事务里标记到店。
没有注册时（例如只测 SES）这些功能都不生效。
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal


@dataclass(frozen=True)
class HeldInfo:
    reservation_id: uuid.UUID
    start_at: datetime
    party_size: int


HeldLookup = Callable[[AsyncSession], Awaitable[dict[uuid.UUID, HeldInfo]]]
ArrivalCheck = Callable[[AsyncSession, uuid.UUID], Awaitable[None]]
ArrivalMark = Callable[[AsyncSession, uuid.UUID, uuid.UUID, Principal], Awaitable[None]]


@dataclass
class _Links:
    held: HeldLookup | None = None
    check: ArrivalCheck | None = None
    mark: ArrivalMark | None = None


_links = _Links()


def register_reservation_links(*, held: HeldLookup, check: ArrivalCheck, mark: ArrivalMark) -> None:
    _links.held, _links.check, _links.mark = held, check, mark


async def held_tables(session: AsyncSession) -> dict[uuid.UUID, HeldInfo]:
    return await _links.held(session) if _links.held else {}


async def check_arrivable(session: AsyncSession, reservation_id: uuid.UUID) -> None:
    if _links.check is None:
        raise RuntimeError("预约模块未注册")
    await _links.check(session, reservation_id)


async def mark_arrived(
    session: AsyncSession, reservation_id: uuid.UUID, table_session_id: uuid.UUID, actor: Principal
) -> None:
    if _links.mark is None:
        raise RuntimeError("预约模块未注册")
    await _links.mark(session, reservation_id, table_session_id, actor)
