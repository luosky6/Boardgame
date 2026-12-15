"""S6 在桌、归位、配件清单与维修档案（S6 spec §8：S6-AC-01~12）。"""

import asyncio
import uuid

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 TABLE_RELEASED
from app.gam import service
from app.gam.models import AssetLocationHistory, MaintenanceRecord, TablePlacement
from app.gam.schemas import (
    CopyIn,
    CopyStatusIn,
    EditionIn,
    MaintenanceIn,
    ManifestIn,
    PlaceIn,
    RelationIn,
    ReshelveIn,
)
from app.plt.dispatcher import Dispatcher
from app.plt.models import Outbox
from app.ses import service as ses_service
from app.ses.schemas import MoveIn, RemoveIn
from tests.gam.helpers import MANAGER, make_copy, make_world, title_in
from tests.iam.helpers import login, principal
from tests.plt.helpers import client
from tests.ses.helpers import CLERK, customer, error, identity_code, make_tables, register

pytestmark = pytest.mark.asyncio


async def drain() -> None:
    await Dispatcher(Settings()).drain()


async def place(copy_id: uuid.UUID, table_id: uuid.UUID | None, actor=CLERK, correct=False):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.place(
            s, copy_id, PlaceIn(table_id=table_id, correct=correct), actor=actor
        )


async def detail(copy_id: uuid.UUID):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.get_copy(s, copy_id)


async def release(out) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await ses_service.remove_seats(
            s, RemoveIn(seat_ids=[x.id for x in out.seats], reason="测试"), actor=CLERK
        )
    await drain()


async def events_of(kind: str) -> list[dict]:  # type: ignore[type-arg]
    async with UnitOfWork() as s:
        rows = await s.scalars(select(Outbox).where(Outbox.event_type == kind).order_by(Outbox.id))
        return [r.payload for r in rows]


@pytest.fixture
async def world():  # type: ignore[no-untyped-def]
    tables = await make_tables("T001", "T002")
    w = await make_world()
    return tables, w


async def test_place_on_open_table(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-01：在架 → 在桌；在桌记录、TABLE 位置、GAME_PLACED。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    await register(tables.ids["T001"])
    out = await place(copy.id, tables.ids["T001"])
    assert out.changed and out.warnings == []
    assert out.item.status == "ON_TABLE" and out.item.table_code == "T001"
    d = await detail(copy.id)
    assert d.locations[0].location_type == "TABLE" and d.locations[0].location_code == "T001"
    assert d.locations[0].to_at is None and d.locations[1].to_at is not None
    assert d.placements[0].placed_by_type == "STAFF"
    (ev,) = await events_of("GAME_PLACED")
    assert ev["from_status"] == "ON_SHELF" and ev["table_id"] == str(tables.ids["T001"])
    # 再登记同一桌：幂等
    again = await place(copy.id, tables.ids["T001"])
    assert not again.changed and len(await events_of("GAME_PLACED")) == 1


async def test_place_rejected(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-02：未开台的桌、检查中的库存都拒绝。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    assert (await error(place(copy.id, tables.ids["T001"]))).code == "GAM_TABLE_NOT_OPEN"
    await register(tables.ids["T001"])
    async with UnitOfWork() as s:
        await service.change_status(
            s, copy.id, CopyStatusIn(status="INSPECTION", version=copy.version), actor=CLERK
        )
    e = await error(place(copy.id, tables.ids["T001"]))
    assert e.code == "GAM_COPY_NOT_PLACEABLE"
    assert e.message == "这盒检查中，不能登记在桌" and e.details == {"status": "INSPECTION"}


async def test_concurrent_place_one_location(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-03：同一盒并发登记到两张桌，只有一条未结束记录（AC-09）。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    await register(tables.ids["T001"])
    await register(tables.ids["T002"])
    await asyncio.gather(place(copy.id, tables.ids["T001"]), place(copy.id, tables.ids["T002"]))
    async with UnitOfWork() as s:
        rows = list(
            await s.scalars(select(TablePlacement).where(TablePlacement.copy_id == copy.id))
        )
        current = list(
            await s.scalars(
                select(AssetLocationHistory).where(
                    AssetLocationHistory.asset_id == copy.id, AssetLocationHistory.to_at.is_(None)
                )
            )
        )
    assert len(rows) == 2 and sum(r.ended_at is None for r in rows) == 1
    assert [r.end_reason for r in rows if r.ended_at] == ["MOVED"]
    assert len(current) == 1
    assert len(await events_of("GAME_MOVED")) == 1


async def test_expansion_warns_only(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-04：扩展到没有基础版的桌只提示；有基础版后不提示。"""
    tables, w = world
    base, base_ed, base_copy = await make_copy(w, "卡坦")
    async with UnitOfWork() as s:
        exp = await service.create_title(
            s, title_in("卡坦：航海家", kind="EXPANSION", base_title_id=base.id), actor=MANAGER
        )
        exp_ed = await service.create_edition(
            s, EditionIn(title_id=exp.id, name="中文版", language="中文"), actor=MANAGER
        )
        (e1, e2) = await service.create_copies(
            s, CopyIn(edition_id=exp_ed.id, count=2), actor=MANAGER
        )
    await register(tables.ids["T001"])
    first = await place(e1.id, tables.ids["T001"])
    assert first.changed and first.warnings and "卡坦" in first.warnings[0]
    # 原文不变，同时带说明码和参数（S22）
    assert first.warnings == ["这是《卡坦》的扩展，本桌还没有登记基础版"]
    assert first.warning_items[0].code == "EXPANSION_NO_BASE"
    assert first.warning_items[0].params == {"base": "卡坦"}
    await place(base_copy.id, tables.ids["T001"])
    second = await place(e2.id, tables.ids["T001"])
    assert second.warnings == []
    # 版本关系"兼容"也算：另一桌只有兼容的版本
    async with UnitOfWork() as s:
        other = await service.create_title(s, title_in("别的基础"), actor=MANAGER)
        other_ed = await service.create_edition(
            s, EditionIn(title_id=other.id, name="中文版", language="中文"), actor=MANAGER
        )
        (oc,) = await service.create_copies(s, CopyIn(edition_id=other_ed.id), actor=MANAGER)
        await service.create_relation(
            s,
            RelationIn(
                from_edition_id=exp_ed.id, to_edition_id=other_ed.id, kind="COMPATIBLE_WITH"
            ),
            actor=MANAGER,
        )
    await register(tables.ids["T002"])
    await place(oc.id, tables.ids["T002"])
    moved = await place(e1.id, tables.ids["T002"])
    assert moved.warnings == [] and base_ed.id != other_ed.id


async def test_customer_place_only_own_table(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-05：顾客只能登记到自己所在的桌。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    alice = await customer("alice")
    assert (await error(place(copy.id, None, actor=alice))).code == "GAM_NOT_AT_TABLE"
    await register(tables.ids["T001"], codes=[await identity_code(alice)])
    await register(tables.ids["T002"])
    e = await error(place(copy.id, tables.ids["T002"], actor=alice))
    assert e.code == "GAM_NOT_AT_TABLE" and e.status_code == 403
    out = await place(copy.id, None, actor=alice)
    assert out.item.table_code == "T001"
    d = await detail(copy.id)
    assert d.placements[0].placed_by_type == "USER"


async def test_release_turns_to_reshelve(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-06 / S6-AC-07：释放 → 待归位；另一桌直接拿走（R29）。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    s1 = await register(tables.ids["T001"])
    await place(copy.id, tables.ids["T001"])
    await release(s1)
    async with UnitOfWork() as s:
        assert await ses_service.get_open_session(s, tables.ids["T001"]) is None
        assert await service.to_reshelve_count(s) == 1
    d = await detail(copy.id)
    assert d.status == "TO_RESHELVE" and d.table_code == "T001"
    assert d.placements[0].end_reason == "TABLE_RELEASED"
    assert d.locations[0].location_type == "TABLE" and d.locations[0].to_at is None
    assert (await events_of("GAME_TO_RESHELVE"))[0]["table_id"] == str(tables.ids["T001"])
    # 订阅者幂等：重复处理不变
    await drain()
    assert len(await events_of("GAME_TO_RESHELVE")) == 1
    await register(tables.ids["T002"])
    out = await place(copy.id, tables.ids["T002"])
    assert out.item.status == "ON_TABLE" and out.item.table_code == "T002"
    assert (await events_of("GAME_PLACED"))[-1]["from_status"] == "TO_RESHELVE"


async def test_reshelve_staff_only(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-08：批量归位；位置回到归属层；顾客不能归位。"""
    tables, w = world
    _, _, a = await make_copy(w, "卡坦")
    _, _, b = await make_copy(w, "璀璨宝石", shelf="R002-L02")
    _, _, c = await make_copy(w, "阿瓦隆")
    s1 = await register(tables.ids["T001"])
    await place(a.id, tables.ids["T001"])
    await place(b.id, tables.ids["T001"])
    await release(s1)
    await register(tables.ids["T002"])
    await place(a.id, tables.ids["T002"])  # a 在桌，b 待归位，c 在架
    alice = await customer("alice")
    async with client(alice) as http:  # 归位只有店员（R30）
        r = await http.post(
            "/api/v1/gam/copies/reshelve",
            json={"copy_ids": [str(a.id)]},
            headers={"Idempotency-Key": "r1"},
        )
    assert r.status_code == 403
    async with UnitOfWork() as s:
        out = await service.reshelve(s, ReshelveIn(copy_ids=[a.id, b.id, c.id]), actor=CLERK)
    assert out.reshelved == 2
    da, db = await detail(a.id), await detail(b.id)
    assert da.status == db.status == "ON_SHELF"
    assert db.locations[0].location_code == "R002-L02" and db.locations[0].to_at is None
    assert da.placements[0].end_reason == "RESHELVED"
    assert len(await events_of("GAME_RESHELVED")) == 2


async def test_reshelve_rejects_other_status(world) -> None:  # type: ignore[no-untyped-def]
    tables, w = world
    _, _, copy = await make_copy(w)
    async with UnitOfWork() as s:
        await service.change_status(
            s, copy.id, CopyStatusIn(status="INSPECTION", version=copy.version), actor=CLERK
        )
    async with UnitOfWork() as s:
        e = await error(service.reshelve(s, ReshelveIn(copy_ids=[copy.id]), actor=CLERK))
    assert e.code == "GAM_COPY_NOT_RESHELVABLE"


async def test_games_follow_whole_table_move(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-09：整桌换桌桌游随桌；部分玩家换桌桌游不动。"""
    tables, w = world
    _, _, a = await make_copy(w, "卡坦")
    _, _, b = await make_copy(w, "阿瓦隆")
    s1 = await register(tables.ids["T001"], count=2)
    await register(tables.ids["T002"], count=1)
    await place(a.id, tables.ids["T001"])
    async with UnitOfWork() as s:
        await ses_service.move_seats(
            s, MoveIn(seat_ids=[s1.seats[0].id], target_table_id=tables.ids["T002"]), actor=CLERK
        )
    await drain()
    assert (await detail(a.id)).table_code == "T001"
    await place(b.id, tables.ids["T001"])
    async with UnitOfWork() as s:
        await ses_service.move_seats(
            s, MoveIn(seat_ids=[s1.seats[1].id], target_table_id=tables.ids["T002"]), actor=CLERK
        )
    await drain()
    da, db = await detail(a.id), await detail(b.id)
    assert da.status == db.status == "ON_TABLE"
    assert da.table_code == db.table_code == "T002"
    assert da.placements[1].end_reason == "MOVED"


async def test_maintenance_from_table(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-10：在桌送修结束在桌记录并开维修记录；上架时自动结束。"""
    tables, w = world
    _, _, copy = await make_copy(w)
    await register(tables.ids["T001"])
    out = await place(copy.id, tables.ids["T001"])
    async with UnitOfWork() as s:
        d = await service.change_status(
            s,
            copy.id,
            CopyStatusIn(status="MAINTENANCE", reason="卡牌受潮", version=out.item.version),
            actor=CLERK,
        )
    assert d.status == "MAINTENANCE" and d.placements[0].end_reason == "MAINTENANCE"
    assert d.maintenance[0].description == "卡牌受潮" and d.maintenance[0].closed_at is None
    assert all(loc.to_at is not None for loc in d.locations)
    async with UnitOfWork() as s:
        await service.add_record(
            s,
            copy.id,
            MaintenanceIn(kind="PARTS", description="补 2 张卡", cost_fen=500),
            actor=CLERK,
        )
        d = await service.change_status(
            s, copy.id, CopyStatusIn(status="ON_SHELF", version=d.version), actor=CLERK
        )
    assert all(m.closed_at is not None for m in d.maintenance) and len(d.maintenance) == 2
    assert d.locations[0].location_code == "R001-L01" and d.locations[0].to_at is None
    async with UnitOfWork() as s:
        n = len(list(await s.scalars(select(MaintenanceRecord))))
    assert n == 2


async def test_manifest(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-11：配件清单版本冲突 409；店员不能编辑。"""
    _, w = world
    _, _, copy = await make_copy(w)
    async with UnitOfWork() as s:
        m = await service.set_manifest(
            s,
            copy.id,
            ManifestIn(items=[{"name": "卡牌", "qty": 95}], version=0),
            actor=MANAGER,  # type: ignore[list-item]
        )
    assert m.version == 1
    async with UnitOfWork() as s:
        e = await error(
            service.set_manifest(s, copy.id, ManifestIn(items=[], version=0), actor=MANAGER)
        )
    assert e.status_code == 409
    d = await detail(copy.id)
    assert d.manifest is not None and d.manifest.items[0].qty == 95
    async with client(CLERK) as c:
        r = await c.put(f"/api/v1/gam/copies/{copy.id}/manifest", json={"items": [], "version": 1})
    assert r.status_code == 403


async def test_customer_privacy(world) -> None:  # type: ignore[no-untyped-def]
    """S6-AC-12：顾客只看到本桌桌游、无登记人；店员接口 403（AC-10）。"""
    tables, w = world
    _, _, a = await make_copy(w, "卡坦")
    _, _, b = await make_copy(w, "阿瓦隆")
    who = await login("bob")
    bob = await principal(who.token)
    assert bob is not None
    c = client(bob)
    h: dict[str, str] = {}
    r = await c.get("/api/v1/gam/me/placements", headers=h)
    assert r.status_code == 200 and r.json()["games"] == []
    await register(tables.ids["T001"], codes=[await identity_code(bob)])
    await register(tables.ids["T002"])
    await place(a.id, tables.ids["T001"])
    await place(b.id, tables.ids["T002"])
    r = await c.get("/api/v1/gam/me/placements", headers=h)
    body = r.json()
    assert [g["title_name"] for g in body["games"]] == ["卡坦"] and body["table_code"] == "T001"
    assert "placed_by_type" not in body["games"][0] and "placed_by_id" not in body["games"][0]
    assert (await c.get("/api/v1/gam/placements", headers=h)).status_code == 403
    r = await c.post(
        "/api/v1/gam/copies/reshelve",
        json={"copy_ids": [str(a.id)]},
        headers={**h, "Idempotency-Key": "k1"},
    )
    assert r.status_code == 403
    r = await c.post(
        f"/api/v1/gam/copies/{b.id}/place",
        json={},
        headers={**h, "Idempotency-Key": "k2"},
    )
    assert r.status_code == 200 and r.json()["item"]["table_code"] == "T001"
