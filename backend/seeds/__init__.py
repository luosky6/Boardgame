"""种子数据。用法：python -m seeds（make seed）。

- 每个模块一个函数 `seed_<模块>(session)`，只通过该模块的公开 service 写入（硬性规则 1）。
- 必须可以重复执行：已存在就跳过，不产生重复数据（S1-AC-11）。
- 只放演示和测试需要的数据，不放真实价格和个人资料。
- S3 起：词表、约 80 款虚构作品、约 300 盒库存（seeds/gam.py）。
- S2 起：门店 S001（ID 与 app.core.store 生成的一致）、演示桌型 / 桌位 / 货架、演示账号。
- 桌型、桌位数量、营业时间都是**演示数据**，不是门店的真实配置。
- S5a 起：一个演示价格版本（金额是虚构的，不是门店真实价格，D5 定价后由店长在后台发布新版本）。
- S5b 起：演示会员产品（学生月卡、周中月卡、年卡）和充值档位，金额与权益都是虚构的。
"""

from datetime import UTC, datetime, time

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.store import current_store_id, store_id_for_code
from app.dat import service as dat
from app.iam import service as iam
from app.iot import service as iot
from app.mbr import service as mbr
from app.mbr.schemas import ProductIn
from app.ops import service as ops
from app.plt.service import config
from app.str import service as store
from app.str.domain import WEEKDAYS, DayHours, WeeklyHours
from app.str.schemas import (
    LayoutElementIn,
    LayoutFloorIn,
    LayoutIn,
    LayoutOut,
    ShelfIn,
    TableIn,
    TableTypeIn,
)
from app.txn import service as txn
from app.txn.pricing import PricingConfig
from app.txn.schemas import CatalogProductIn, CategoryIn, PricingVersionIn, PublishIn, VoucherTypeIn
from app.txn.service import catalog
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


def _s10b_demo_shape(ids: dict, shelves: dict) -> list[tuple]:
    """S10b 的单层演示地图（S14b 前写入的样子），用来认出没被改过的老地图"""
    rows: list[tuple] = [
        ("WALL", None, None, 0, 0, 40, 1),
        ("WALL", None, None, 0, 23, 40, 1),
        ("WALL", None, None, 0, 1, 1, 22),
        ("WALL", None, None, 39, 1, 1, 22),
        ("DOOR", None, "入口", 17, 22, 6, 1),
        ("LABEL", None, "前台", 26, 19, 6, 2),
    ]
    rows += [
        ("TABLE", ids.get(f"T{i + 1:03d}"), None, 3 + 7 * (i % 3), 3 + 6 * (i // 3), 5, 3)
        for i in range(6)
    ]
    rows += [("TABLE", ids.get(f"T{i + 7:03d}"), None, 3 + 10 * i, 15, 8, 4) for i in range(2)]
    rows += [
        ("SHELF", shelves[f"R{r + 1:03d}"].id, None, 26 + 5 * (r % 2), 3 + 7 * (r // 2), 2, 6)
        for r in range(4)
    ]
    return sorted(rows, key=str)


def _is_s10b_demo(layout: LayoutOut, ids: dict, shelves: dict) -> bool:
    if [f.code for f in layout.floors] != ["1F"]:
        return False
    shape = [(e.kind, e.ref_id, e.label, e.x, e.y, e.w, e.h) for e in layout.elements]
    return sorted(shape, key=str) == _s10b_demo_shape(ids, shelves)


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

    # 演示地图（S10b；S14b 起两层）：从没保存过地图时写入；还是 S10b 原样的单层演示地图时升级成两层
    # （S14b 之前建的环境，地图已保存过，原来不会再写；店长改过的地图不动）
    current = await store.get_layout(session)
    ids = {t.code: t.id for t in await store.list_tables(session)}
    if current.version == 0 or _is_s10b_demo(current, ids, shelves):

        def el(kind: str, x: int, y: int, w: int, h: int, **kw: object) -> LayoutElementIn:
            return LayoutElementIn(kind=kind, x=x, y=y, w=w, h=h, **kw)  # type: ignore[arg-type]

        def shell(floor: str) -> list[LayoutElementIn]:
            return [
                el("WALL", 0, 0, 40, 1, floor=floor),
                el("WALL", 0, 23, 40, 1, floor=floor),
                el("WALL", 0, 1, 1, 22, floor=floor),
                el("WALL", 39, 1, 1, 22, floor=floor),
                el("WINDOW", 4, 0, 10, 1, floor=floor),
                el("WINDOW", 18, 0, 8, 1, floor=floor),
            ]

        # 一楼：大厅、前台、货架、楼梯口
        els = [
            *shell("1F"),
            el("DOOR", 17, 23, 6, 1, label="入口"),
            el("DESK", 26, 19, 7, 2, label="前台"),
            el("STAIRS", 34, 17, 4, 5, label="上二楼"),
            el("PLANT", 2, 21, 2, 2),
            el("PLANT", 23, 2, 2, 2),
        ]
        for i in range(4):
            els.append(
                el("TABLE", 3 + 8 * (i % 2), 3 + 7 * (i // 2), 5, 5, ref_id=ids[f"T{i + 1:03d}"])
            )
        for i in range(2):
            els.append(el("TABLE", 19, 4 + 7 * i, 3, 3, ref_id=ids[f"T{i + 5:03d}"], shape="ROUND"))
        for r in range(4):
            els.append(
                el(
                    "SHELF",
                    27 + 5 * (r % 2),
                    3 + 7 * (r // 2),
                    2,
                    6,
                    ref_id=shelves[f"R{r + 1:03d}"].id,
                )
            )
        # 二楼：包厢 A（隔断围出的区域，按桌计费）、开放区、楼梯口
        els += [
            *shell("2F"),
            el("ROOM", 1, 1, 16, 11, floor="2F", label="包厢 A"),
            el("WALL", 1, 12, 12, 1, floor="2F"),
            el("WALL", 17, 1, 1, 12, floor="2F"),
            el("DOOR", 13, 12, 4, 1, floor="2F", label="门"),
            el("TABLE", 4, 4, 9, 4, floor="2F", ref_id=ids["T007"]),
            el("TABLE", 24, 6, 4, 4, floor="2F", ref_id=ids["T008"], shape="ROUND"),
            el("STAIRS", 34, 17, 4, 5, floor="2F", label="下一楼"),
            el("PLANT", 20, 20, 2, 2, floor="2F"),
            el("LABEL", 20, 14, 10, 1, floor="2F", label="开放区"),
        ]
        floors = [LayoutFloorIn(code="1F", name="一楼"), LayoutFloorIn(code="2F", name="二楼")]
        await store.save_layout(
            session,
            LayoutIn(version=current.version, floors=floors, elements=els),
            actor=SEED_ACTOR,
        )
        created.append("layout" if current.version == 0 else "layout:two-floors")
    return created


async def seed_iam(session: AsyncSession) -> list[str]:
    created: list[str] = []
    await iam.ensure_preset_roles(session)
    if await iam.ensure_default_settings(session):
        created.append("config:iam.settings")
    for name, nickname, role in DEMO_ACCOUNTS:
        if await iam.seed_demo_account(session, name, nickname, role):
            created.append(f"staff:{name}")
    return created


async def _seed_gam(session: AsyncSession) -> list[str]:
    return await seed_gam(session, SEED_ACTOR)


DEMO_PRICING = "演示价格（虚构）"


async def seed_txn(session: AsyncSession) -> list[str]:
    """演示价格版本：标准桌 / 大桌，工作日与周末节假日。已有任何价格版本就跳过。"""
    created: list[str] = []
    if await txn.ensure_default_settings(session):
        created.append("config:txn.settings")
    if await txn.list_versions(session):
        return created
    types = {t.code: str(t.id) for t in await store.list_table_types(session)}
    cfg = PricingConfig.model_validate(
        {
            "start_minutes": 60,
            "rounding": {"mode": "BLOCK", "block_minutes": 30, "grace_minutes": 5},
            "overtime": {"mode": "HOURLY", "hourly_fen": 2000},
            "rates": {
                "WORKDAY": {
                    types["STD"]: {"hourly_fen": 1500, "cap_fen": 6000},
                    types["BIG"]: {"hourly_fen": 2000, "cap_fen": 8000},
                },
                "HOLIDAY": {
                    types["STD"]: {"hourly_fen": 1800, "cap_fen": 7200},
                    types["BIG"]: {"hourly_fen": 2500, "cap_fen": 10000},
                },
            },
        }
    )
    v = await txn.create_version(
        session, PricingVersionIn(name=DEMO_PRICING, config=cfg), actor=SEED_ACTOR
    )
    await txn.publish_version(
        session,
        v.id,
        PublishIn(effective_from=SEED_EFFECTIVE_FROM, version=v.version),
        actor=SEED_ACTOR,
        allow_past=True,
    )
    return [*created, "pricing:demo"]


def _rules(workday: object, holiday: object) -> dict[str, object]:
    def one(v: object) -> dict[str, object]:
        if isinstance(v, int):
            return {"mode": "DISCOUNT", "rate_pct": v}
        return {"mode": v}

    return {"WORKDAY": {"default": one(workday)}, "HOLIDAY": {"default": one(holiday)}}


# 演示会员产品（虚构）：编号、名称、售价（分）、有效天数、工作日规则、周末规则、需学生资格
DEMO_PRODUCTS = (
    ("STU30", "学生月卡（演示）", 9900, 30, "FREE", 80, True),
    ("WEEK30", "周中月卡（演示）", 19900, 30, "FREE", "NONE", False),
    ("YEAR", "年卡（演示）", 99900, 365, 70, 85, False),
)


async def seed_mbr(session: AsyncSession) -> list[str]:
    """演示会员产品与充值档位。已有任何会员产品就跳过产品；储值规则只在没有任何版本时写入。"""
    created: list[str] = []
    if await mbr.ensure_default_settings(
        session,
        mbr.WalletSettings.model_validate(
            {
                "tiers": [
                    {"amount_fen": 10000, "bonus_fen": 0},
                    {"amount_fen": 30000, "bonus_fen": 3000},
                    {"amount_fen": 50000, "bonus_fen": 8000},
                ],
                "pay_discount_pct": 95,
            }
        ),
    ):
        created.append("config:mbr.wallet")
    if await mbr.list_products(session, on_sale_only=False):
        return created
    for code, name, price, days, workday, holiday, student in DEMO_PRODUCTS:
        await mbr.create_product(
            session,
            ProductIn(
                code=code,
                name=name,
                price_fen=price,
                benefit=mbr.BenefitConfig.model_validate(
                    {
                        "valid_days": days,
                        "requires_student": student,
                        "time_rules": _rules(workday, holiday),
                        "daily_limit": 1,
                    }
                ),
            ),
            actor=SEED_ACTOR,
        )
        created.append(f"membership_product:{code}")
    return created


# 演示商品（虚构，open-questions #20）
# 分类名, 支付时机, 储值, 会员折扣, 储值折扣, [(编号, 名称, 分)]
DEMO_CATALOG = [
    (
        "饮料（演示）",
        "AT_CHECKOUT",
        True,
        True,
        True,
        [("D01", "柠檬茶", 1200), ("D02", "美式咖啡", 1800), ("D03", "矿泉水", 500)],
    ),
    (
        "零食（演示）",
        "IMMEDIATE",
        True,
        False,
        False,
        [("S01", "薯片", 800), ("S02", "坚果小包", 1500)],
    ),
]


async def seed_shop(session: AsyncSession) -> list[str]:
    """演示商品分类、商品与团购券类型（金额虚构）。已有任何分类就跳过。"""
    if await catalog.list_categories(session):
        return []
    created: list[str] = []
    for sort, (name, timing, wallet_ok, member_ok, wd_ok, items) in enumerate(DEMO_CATALOG):
        cat = await catalog.create_category(
            session,
            CategoryIn(
                name=name,
                sort=sort,
                pay_timing=timing,
                wallet_allowed=wallet_ok,
                member_discount_allowed=member_ok,
                wallet_discount_allowed=wd_ok,
            ),
            actor=SEED_ACTOR,
        )
        created.append(f"product_category:{name}")
        for i, (code, pname, price) in enumerate(items):
            await catalog.create_product(
                session,
                CatalogProductIn(
                    category_id=cat.id, code=code, name=pname, price_fen=price, sort=i
                ),
                actor=SEED_ACTOR,
            )
            created.append(f"product:{code}")
    for data in (
        VoucherTypeIn(
            platform="MEITUAN",
            name="50 元代金券（演示）",
            kind="FIXED_AMOUNT",
            face_fen=5000,
            settle_price_fen=4200,
        ),
        VoucherTypeIn(
            platform="MEITUAN",
            name="2 小时畅玩券（演示）",
            kind="HOURS",
            hours=2,
            settle_price_fen=3000,
        ),
    ):
        await catalog.create_voucher_type(session, data, actor=SEED_ACTOR)
        created.append(f"voucher_type:{data.name}")
    return created


# 演示检查清单（S8b），店长在后台 M-10 改
DEMO_CHECKLISTS = (
    (
        "开店检查",
        "OPEN",
        ("开灯、开空调", "桌面和椅子擦干净", "收银设备、平板开机并登录", "前一天的桌游都已归位"),
    ),
    ("日常检查", "DAILY", ("补充饮料和零食", "卫生间清洁", "检查待修理的桌游")),
    (
        "闭店检查",
        "CLOSE",
        ("所有桌已结账、没有计时中的玩家", "桌游全部归位", "关闭电器和空调", "锁门"),
    ),
)


async def seed_ops(session: AsyncSession) -> list[str]:
    """运营设置默认值；没有任何清单模板时放三张演示模板。"""
    created: list[str] = []
    if await ops.ensure_default_settings(session):
        created.append("config:ops.settings")
    if await ops.list_templates(session):
        return created
    for i, (name, kind, items) in enumerate(DEMO_CHECKLISTS):
        await ops.create_template(
            session,
            ops.ChecklistTemplateIn(
                name=name,
                kind=kind,  # type: ignore[arg-type]
                items=[ops.ChecklistItemIn(text=t) for t in items],
                sort=i,
            ),
            actor=SEED_ACTOR,
        )
        created.append(f"checklist_template:{name}")
    return created


async def seed_dat(session: AsyncSession) -> list[str]:
    """数据设置默认值；指标字典只补缺失的 (code, version)。"""
    created: list[str] = []
    if await dat.ensure_default_settings(session):
        created.append("config:dat.settings")
    if await iot.ensure_default_settings(session):
        created.append("config:iot.settings")
    if n := await dat.ensure_definitions(session):
        created.append(f"metric_definition:{n}")
    return created


SEEDERS = [
    seed_plt,
    seed_str,
    seed_iam,
    _seed_gam,
    seed_txn,
    seed_mbr,
    seed_shop,
    seed_ops,
    seed_dat,
]


async def run_all(session: AsyncSession) -> list[str]:
    created: list[str] = []
    for seeder in SEEDERS:
        created += await seeder(session)
    return created
