"""S1-AC-11、S2-AC-12、S3-AC-10：种子数据可以重复导入，不报错、不产生重复数据。"""

import csv
import io

from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.gam import category_defaults
from app.gam.models import Asset, GameTitle, ImportBatch, VocabularyTerm
from app.iam import service as iam
from app.iam.models import AppUser, Staff
from app.mbr.models import MembershipProduct
from app.ops.models import ChecklistTemplate
from app.plt.models import ConfigVersion
from app.plt.service import config
from app.str import service as store
from app.str.models import ShelfZone, Store, StoreTable
from app.txn.models import Product, VoucherType
from seeds import gam, run_all
from seeds.gam import catalog_csv


async def _count(s, model) -> int:  # type: ignore[no-untyped-def]
    return (await s.execute(select(func.count()).select_from(model))).scalar_one()


async def test_seed_is_idempotent():
    async with UnitOfWork() as session:
        first = await run_all(session)
    async with UnitOfWork() as session:
        second = await run_all(session)
    assert first and second == []
    async with UnitOfWork() as s:
        # 时区、储值规则、运营设置（S8b）、数据设置（S9a）、IoT 设置（I0）、账号、交易设置（S23）
        assert await _count(s, ConfigVersion) == 7
        assert await _count(s, MembershipProduct) == 3
        assert await _count(s, ChecklistTemplate) == 3
        assert await _count(s, Product) == 5
        assert await _count(s, VoucherType) == 2
        assert await _count(s, Store) == 1
        assert await _count(s, StoreTable) == 8
        assert await _count(s, ShelfZone) == 20
        assert await _count(s, AppUser) == 3
        assert await _count(s, Staff) == 2
        rows = list(csv.DictReader(io.StringIO(catalog_csv())))
        assert await _count(s, GameTitle) == len({r["作品名"] for r in rows})
        assert await _count(s, Asset) == len(rows)
        # 机制（种子的加默认分类的，去重）、推荐标签、大类（S54）
        mechanics = {*gam.MECHANICS, *category_defaults.MECHANICS}
        words = len(mechanics) + len(gam.STAFF_TAGS) + len(category_defaults.CATEGORIES)
        assert await _count(s, VocabularyTerm) == words
        assert await _count(s, ImportBatch) == 1  # 第二次全部匹配，不再导入
        assert await config.get(s, "system.timezone") == {"business_timezone": "Asia/Shanghai"}
        assert (await store.get_store(s)).code == "S001"  # 门店 ID 与 current_store_id() 一致
        roles = {r.code for r in await iam.list_roles(s)}
    assert roles == {"manager", "staff"}


async def test_seed_upgrades_untouched_single_floor_demo_map():
    """S14h-AC-10：还是 S10b 单层演示地图的环境，重新导入种子升级成两层；改过的地图不动"""
    from app.str.schemas import LayoutIn
    from seeds import SEED_ACTOR, _s10b_demo_shape

    async with UnitOfWork() as session:
        await run_all(session)
        ids = {t.code: t.id for t in await store.list_tables(session)}
        shelves = {z.code: z for z in await store.list_shelves(session)}
        cur = await store.get_layout(session)
        old = [
            {"kind": k, "ref_id": ref, "label": label, "x": x, "y": y, "w": w, "h": h}
            for k, ref, label, x, y, w, h in _s10b_demo_shape(ids, shelves)
        ]
        await store.save_layout(
            session,
            LayoutIn.model_validate({"version": cur.version, "elements": old}),
            actor=SEED_ACTOR,
        )
    async with UnitOfWork() as session:
        assert "layout:two-floors" in await run_all(session)
        upgraded = await store.get_layout(session)
    assert [f.code for f in upgraded.floors] == ["1F", "2F"]

    # 改过一处（挪一张桌）就不再认作演示地图
    old[6] = {**old[6], "x": old[6]["x"] + 1}
    async with UnitOfWork() as session:
        await store.save_layout(
            session,
            LayoutIn.model_validate({"version": upgraded.version, "elements": old}),
            actor=SEED_ACTOR,
        )
    async with UnitOfWork() as session:
        assert "layout:two-floors" not in await run_all(session)
        kept = await store.get_layout(session)
    assert [f.code for f in kept.floors] == ["1F"]
