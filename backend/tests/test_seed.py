"""S1-AC-11、S2-AC-12、S3-AC-10：种子数据可以重复导入，不报错、不产生重复数据。"""

import csv
import io

from sqlalchemy import func, select

from app.core.db import UnitOfWork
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
from seeds import run_all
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
        assert (
            await _count(s, ConfigVersion) == 4
        )  # 时区、储值规则、运营设置（S8b）、数据设置（S9a）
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
        assert await _count(s, VocabularyTerm) == 23
        assert await _count(s, ImportBatch) == 1  # 第二次全部匹配，不再导入
        assert await config.get(s, "system.timezone") == {"business_timezone": "Asia/Shanghai"}
        assert (await store.get_store(s)).code == "S001"  # 门店 ID 与 current_store_id() 一致
        roles = {r.code for r in await iam.list_roles(s)}
    assert roles == {"manager", "staff"}
