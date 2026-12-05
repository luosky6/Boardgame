import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.core.permissions import STAFF_DEFAULT_CODES
from app.iam import service as iam_service
from app.plt.models import Outbox
from app.ses import hooks as _hooks  # noqa: F401 — 注册停用 / 注销检查
from app.ses import service
from app.ses.models import Seat, SeatEvent
from app.ses.schemas import CustomerBindIn, RegisterIn, SessionOut
from app.str import service as str_service
from app.str.schemas import TableIn
from tests.iam.helpers import login, principal
from tests.str.helpers import ACTOR, make_store_with_table

CLERK = Principal(
    actor_type="USER",
    actor_id="clerk",
    staff_id=uuid.uuid4(),
    role_code="staff",
    permissions=frozenset(STAFF_DEFAULT_CODES),
)
SES_EVENTS = frozenset(
    {
        "TABLE_LOCKED",
        "SEAT_ADDED",
        "SEAT_BOUND",
        "SEAT_UNBOUND",
        "SEAT_REMOVED",
        "SEAT_START_CORRECTED",
        "SEATS_MOVED",
        "TABLE_RELEASED",
    }
)
# 上海 2026-12-05（周六）18:00
T0 = datetime(2026, 12, 5, 10, 0, tzinfo=UTC)


@dataclass
class Tables:
    ids: dict[str, uuid.UUID]
    tokens: dict[str, str]


async def make_tables(*codes: str, big: bool = False) -> Tables:
    """门店 + 若干 4 人桌（默认 T001、T002），每张桌一个二维码令牌。冻结时钟在 T0。

    big=True 时再加一张 8 人桌 T009。
    """
    clock.set_clock(clock.FrozenClock(T0))
    codes = codes or ("T001", "T002")
    tt, first = await make_store_with_table(codes[0])
    ids = {first.code: first.id}
    async with UnitOfWork() as s:
        for code in codes[1:]:
            t = await str_service.create_table(
                s, TableIn(code=code, capacity=4, table_type_id=tt.id), actor=ACTOR
            )
            ids[code] = t.id
        if big:
            t = await str_service.create_table(
                s, TableIn(code="T009", capacity=8, table_type_id=tt.id), actor=ACTOR
            )
            ids["T009"] = t.id
        tokens = {
            code: (await str_service.issue_tag(s, tid, "QR", actor=ACTOR)).token
            for code, tid in ids.items()
        }
    return Tables(ids=ids, tokens=tokens)


async def customer(name: str) -> Principal:
    who = await login(name)
    p = await principal(who.token)
    assert p is not None and p.user_id is not None
    return p


async def identity_code(p: Principal) -> str:
    async with UnitOfWork() as s:
        return (await iam_service.issue_identity_code(s, principal=p)).text


def advance(minutes: int) -> None:
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=minutes)))


async def counts() -> dict[str, int]:
    async with UnitOfWork() as s:
        return {
            "seats": await s.scalar(select(func.count()).select_from(Seat)) or 0,
            "seat_events": await s.scalar(select(func.count()).select_from(SeatEvent)) or 0,
            "events": await s.scalar(
                select(func.count()).select_from(Outbox).where(Outbox.event_type.in_(SES_EVENTS))
            )
            or 0,
        }


async def event_types() -> list[str]:
    async with UnitOfWork() as s:
        rows = await s.execute(select(Outbox.event_type).order_by(Outbox.id))  # UUIDv7 按时间有序
        return [r[0] for r in rows if r[0] in SES_EVENTS]


async def register(
    table_id: uuid.UUID, count: int = 2, codes: list[str] | None = None, actor: Principal = CLERK
) -> SessionOut:
    async with UnitOfWork() as s:
        return await service.register_players(
            s, table_id, RegisterIn(count=count, identity_codes=codes or []), actor=actor
        )


async def self_bind(token: str, p: Principal, seat_id: uuid.UUID):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.bind_by_customer(
            s, token, CustomerBindIn(seat_id=seat_id), principal=p
        )


async def error(coro: Awaitable[Any]) -> AppError:
    with pytest.raises(AppError) as exc:
        await coro
    return exc.value


async def outcome(coro: Awaitable[Any]) -> str:
    try:
        await coro
        return "ok"
    except AppError as e:
        return e.code


def by_label(out: SessionOut, label: str) -> uuid.UUID:
    return next(s.id for s in out.seats if s.label == label)
