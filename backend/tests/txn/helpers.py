import uuid
from datetime import timedelta

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.permissions import ALL_CODES
from app.str import service as str_service
from app.txn.pricing import PricingConfig
from app.txn.schemas import PricingVersionIn, PublishIn, SeatQuoteItem, SeatSegment
from app.txn.service import pricing
from tests.perms import STAFF_DEFAULT_CODES
from tests.ses.helpers import T0, Tables, make_tables

MANAGER = Principal(
    actor_type="USER",
    actor_id="manager",
    staff_id=uuid.uuid4(),
    role_code="manager",
    permissions=ALL_CODES,
)
CASHIER = Principal(
    actor_type="USER",
    actor_id="cashier",
    staff_id=uuid.uuid4(),
    role_code="staff",
    permissions=frozenset(STAFF_DEFAULT_CODES),
)
# 周六（HOLIDAY）每小时 1200，封顶 6000；起步 60 分钟，按分钟折算；打烊后每小时 3000
HOURLY = 1200


def config(type_id: str) -> PricingConfig:
    return PricingConfig.model_validate(
        {
            "start_minutes": 60,
            "rounding": {"mode": "MINUTE", "grace_minutes": 0},
            "overtime": {"mode": "HOURLY", "hourly_fen": 3000},
            "rates": {
                "WORKDAY": {type_id: {"hourly_fen": 1000, "cap_fen": 5000}},
                "HOLIDAY": {type_id: {"hourly_fen": HOURLY, "cap_fen": 6000}},
            },
        }
    )


async def setup_pricing(*codes: str) -> Tables:
    """门店、桌位，加一个在 T0 前一天生效的价格版本；时钟停在 T0。"""
    tables = await make_tables(*codes)
    clock.set_clock(clock.FrozenClock(T0 - timedelta(days=1)))
    async with UnitOfWork() as s:
        types = await str_service.list_table_types(s)
        v = await pricing.create_version(
            s, PricingVersionIn(name="测试价格", config=config(str(types[0].id))), actor=MANAGER
        )
        await pricing.publish_version(
            s, v.id, PublishIn(effective_from=clock.now(), version=v.version), actor=MANAGER
        )
    clock.set_clock(clock.FrozenClock(T0))
    return tables


def item(table_id: uuid.UUID, minutes: int, user_id: uuid.UUID | None = None) -> SeatQuoteItem:
    """一个从 T0 - minutes 开始、到此刻结束的玩家。"""
    end = clock.now()
    return SeatQuoteItem(
        seat_id=uuid.uuid4(),
        label="T1-01",
        user_id=user_id,
        segments=(SeatSegment(table_id, end - timedelta(minutes=minutes), end),),
    )
