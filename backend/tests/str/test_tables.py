"""STR 服务：桌位、货架、停用、标签（S2-AC-08 后端部分）。"""

import pytest
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.plt.models import AuditLog, Outbox
from app.str import service
from app.str.schemas import ShelfIn, TableIn, TableServiceIn, TableUpdate
from tests.plt.helpers import count
from tests.str.helpers import ACTOR, make_store_with_table


async def test_duplicate_table_code_rejected():
    tt, _ = await make_store_with_table()
    with pytest.raises(Conflict) as exc:  # 冲突时整个事务回滚
        async with UnitOfWork() as s:
            await service.create_table(
                s, TableIn(code="T001", capacity=2, table_type_id=tt.id), actor=ACTOR
            )
    assert exc.value.code == "STR_CODE_DUPLICATE"


async def test_update_requires_current_version():
    tt, table = await make_store_with_table()
    data = TableUpdate(code="T001", capacity=6, table_type_id=tt.id, version=table.version)
    async with UnitOfWork() as s:
        updated = await service.update_table(s, table.id, data, actor=ACTOR)
    assert updated.capacity == 6 and updated.version == table.version + 1
    async with UnitOfWork() as s:
        with pytest.raises(Conflict):
            await service.update_table(s, table.id, data, actor=ACTOR)  # 旧版本号


async def test_maintenance_audited_and_published():
    _, table = await make_store_with_table()
    async with UnitOfWork() as s:
        out = await service.set_table_service(
            s,
            table.id,
            TableServiceIn(service_status="MAINTENANCE", reason="桌腿松了", version=table.version),
            actor=ACTOR,
        )
    assert out.service_status == "MAINTENANCE"
    async with UnitOfWork() as s:
        log = (
            await s.execute(select(AuditLog).where(AuditLog.action == "str.table.service"))
        ).scalar_one()
        ev = (
            await s.execute(select(Outbox).where(Outbox.event_type == "TABLE_SERVICE_CHANGED"))
        ).scalar_one()
    assert log.reason == "桌腿松了"
    assert ev.payload["service_status"] == "MAINTENANCE"


async def test_maintenance_check_blocks():
    _, table = await make_store_with_table()

    async def busy(_s, _table_id):
        return "桌上还有未结束的会话"

    service.register_maintenance_check(busy)
    try:
        async with UnitOfWork() as s:
            with pytest.raises(Conflict) as exc:
                await service.set_table_service(
                    s,
                    table.id,
                    TableServiceIn(service_status="MAINTENANCE", reason="x", version=1),
                    actor=ACTOR,
                )
        assert exc.value.code == "STR_TABLE_IN_USE"
    finally:
        from app.str.service import tables

        tables._maintenance_checks.remove(busy)


async def test_shelves_have_two_levels():
    await make_store_with_table()
    async with UnitOfWork() as s:
        rack = await service.create_shelf(s, ShelfIn(code="R001"), actor=ACTOR)
        layer = await service.create_shelf(
            s, ShelfIn(code="R001-L01", parent_id=rack.id), actor=ACTOR
        )
        with pytest.raises(AppError) as exc:
            await service.create_shelf(s, ShelfIn(code="X", parent_id=layer.id), actor=ACTOR)
    assert exc.value.code == "STR_SHELF_LEVEL"


async def test_tag_replacement_revokes_old_token():
    _, table = await make_store_with_table()
    async with UnitOfWork() as s:
        old = await service.issue_tag(s, table.id, "QR", actor=ACTOR)
        nfc = await service.issue_tag(s, table.id, "NFC", actor=ACTOR)
    async with UnitOfWork() as s:
        new = await service.issue_tag(s, table.id, "QR", actor=ACTOR)
    assert old.url.endswith(f"/t/{old.token}")
    assert nfc.url.endswith(f"/t/{nfc.token}?via=nfc")  # 碰 NFC 与扫码分开记录
    async with UnitOfWork() as s:
        assert (await service.resolve_tag(s, new.token)).code == "T001"
        assert (await service.resolve_tag(s, nfc.token)).code == "T001"  # 二维码和 NFC 互不影响
        with pytest.raises(AppError) as exc:
            await service.resolve_tag(s, old.token)
    assert exc.value.status_code == 410
    assert exc.value.code == "STR_TAG_REVOKED"
    assert await count(AuditLog) >= 4
