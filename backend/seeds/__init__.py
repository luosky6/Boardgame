"""种子数据。用法：python -m seeds（make seed）。

- 每个模块一个函数 `seed_<模块>(session)`，只通过该模块的公开 service 写入（硬性规则 1）。
- 必须可以重复执行：已存在就跳过，不产生重复数据（S1-AC-11）。
- 只放演示和测试需要的数据，不放真实价格和个人资料。
- S3 起：词表、约 80 款虚构作品、约 300 盒库存（seeds/gam.py）。
- S2 起：门店 S001（ID 与 app.core.store 生成的一致）、演示桌型 / 桌位 / 货架、演示账号。
- 桌型、桌位数量、营业时间都是**演示数据**，不是门店的真实配置。
"""

from datetime import UTC, datetime, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.store import current_store_id, store_id_for_code
from app.iam import service as iam
from app.plt.service import config
from app.str import service as store
from app.str.domain import WEEKDAYS, DayHours, WeeklyHours
from app.str.schemas import ShelfIn, TableIn, TableTypeIn
from seeds.gam import seed_gam

SEED_ACTOR = Principal(actor_type="SYSTEM", actor_id="seed")

# 演示账号：小程序模拟登录时选择这些名字（apps/miniapp/src/adapters/auth/mock.ts）
DEMO_ACCOUNTS = (
    ("demo-customer", "演示顾客", None),
    ("demo-staff", "演示店员", "staff"),
    ("demo-manager", "演示店长", "manager"),
)

# 种子配置一律从这个时间起生效
SEED_EFFECTIVE_FROM = datetime(2000, 1, 1, tzinfo=UTC)


async def seed_plt(session: AsyncSession) -> list[str]:
    created = []
    defaults = {
        # 营业日和展示使用的时区（CLAUDE.md 硬性规则 3）
        "system.timezone": {"business_timezone": "Asia/Shanghai"},
    }
    for key, value in defaults.items():
        if await config.ensure_default(session, key, value, effective_from=SEED_EFFECTIVE_FROM):
            created.append(f"config:{key}")
    return created


async def seed_str(session: AsyncSession) -> list[str]:
    created: list[str] = []
    hours = WeeklyHours(**{d: DayHours(open=time(12, 0), close=time(2, 0)) for d in WEEKDAYS})
    if await store.ensure_store(
        session,
        store_id=store_id_for_code("S001"),
        code="S001",
        name="演示门店",
        business_hours=hours,
    ):
        created.append("store:S001")
    assert current_store_id() == store_id_for_code("S001")

    types = {t.code: t for t in await store.list_table_types(session)}
    for code, name, sort in (("STD", "标准桌", 1), ("BIG", "大桌", 2)):
        if code not in types:
            types[code] = await store.create_table_type(
                session, TableTypeIn(code=code, name=name, sort=sort), actor=SEED_ACTOR
            )
            created.append(f"table_type:{code}")

    tables = {t.code for t in await store.list_tables(session)}
    for i in range(1, 9):
        code = f"T{i:03d}"
        if code in tables:
            continue
        big = i > 6
        await store.create_table(
            session,
            TableIn(
                code=code,
                capacity=8 if big else 4,
                zone="B 区" if big else "A 区",
                table_type_id=types["BIG" if big else "STD"].id,
            ),
            actor=SEED_ACTOR,
        )
        created.append(f"table:{code}")

    shelves = {s.code: s for s in await store.list_shelves(session)}
    for r in range(1, 5):
        rack_code = f"R{r:03d}"
        if rack_code not in shelves:
            shelves[rack_code] = await store.create_shelf(
                session, ShelfIn(code=rack_code, name=f"{r} 号货架"), actor=SEED_ACTOR
            )
            created.append(f"shelf:{rack_code}")
        for level in range(1, 5):
            code = f"{rack_code}-L{level:02d}"
            if code not in shelves:
                shelves[code] = await store.create_shelf(
                    session, ShelfIn(code=code, parent_id=shelves[rack_code].id), actor=SEED_ACTOR
                )
                created.append(f"shelf:{code}")
    return created


async def seed_iam(session: AsyncSession) -> list[str]:
    created: list[str] = []
    await iam.ensure_preset_roles(session)
    for name, nickname, role in DEMO_ACCOUNTS:
        if await iam.seed_demo_account(session, name, nickname, role):
            created.append(f"staff:{name}")
    return created


async def _seed_gam(session: AsyncSession) -> list[str]:
    return await seed_gam(session, SEED_ACTOR)


SEEDERS = [seed_plt, seed_str, seed_iam, _seed_gam]


async def run_all(session: AsyncSession) -> list[str]:
    created: list[str] = []
    for seeder in SEEDERS:
        created += await seeder(session)
    return created
