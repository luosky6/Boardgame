"""S3 库存与标签：入库、归属货架、状态流转、退役、标签更换（S3-AC-04、05、06、09）。"""

import pytest

from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.gam import service
from app.gam.models import AssetLocationHistory, GameTitle
from app.gam.schemas import AssetTagIssueIn, CopyIn, CopyStatusIn, CopyUpdate, EditionIn
from app.plt.models import AuditLog, Outbox
from tests.gam.helpers import CLERK, MANAGER, make_copy, make_world, title_in
from tests.plt.helpers import client, count


async def test_batch_copies_numbered_and_shelved():
    w = await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(s, title_in("卡坦岛"), actor=MANAGER)
        ed = await service.create_edition(
            s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
        )
        out = await service.create_copies(
            s,
            CopyIn(edition_id=ed.id, count=3, home_shelf_zone_id=w.shelves["R001-L02"]),
            actor=MANAGER,
        )
    assert [c.code for c in out] == ["G0001-V01-C001", "G0001-V01-C002", "G0001-V01-C003"]
    assert {c.home_shelf_code for c in out} == {"R001-L02"}
    assert await count(AssetLocationHistory) == 3


async def test_shelf_must_be_layer():
    w = await make_world()
    with pytest.raises(AppError) as exc:
        await make_copy(w, shelf="R001")
    assert exc.value.code == "GAM_SHELF_NOT_LAYER"


async def test_move_shelf_keeps_history():
    w = await make_world()
    _, _, c = await make_copy(w)
    async with UnitOfWork() as s:
        out = await service.update_copy(
            s, c.id, CopyUpdate(home_shelf_zone_id=w.shelves["R002-L01"], version=1), actor=MANAGER
        )
    assert out.home_shelf_code == "R002-L01"
    assert [(loc.location_code, loc.to_at is None) for loc in out.locations] == [
        ("R002-L01", True),
        ("R001-L01", False),
    ]
    with pytest.raises(Conflict):  # 旧版本号
        async with UnitOfWork() as s:
            await service.update_copy(s, c.id, CopyUpdate(version=1), actor=MANAGER)


async def test_status_transitions_and_retire():
    w = await make_world()
    _, _, c = await make_copy(w)
    async with UnitOfWork() as s:
        out = await service.change_status(
            s, c.id, CopyStatusIn(status="INSPECTION", version=1), actor=CLERK
        )
    assert out.status == "INSPECTION"
    with pytest.raises(Conflict) as exc:  # 送检中不能直接退役
        async with UnitOfWork() as s:
            await service.change_status(
                s, c.id, CopyStatusIn(status="RETIRED", reason="坏了", version=2), actor=MANAGER
            )
    assert exc.value.code == "GAM_STATUS_TRANSITION"
    async with UnitOfWork() as s:
        await service.change_status(
            s, c.id, CopyStatusIn(status="MAINTENANCE", version=2), actor=CLERK
        )
    with pytest.raises(Forbidden):  # 店员不能退役
        async with UnitOfWork() as s:
            await service.change_status(
                s, c.id, CopyStatusIn(status="RETIRED", reason="坏了", version=3), actor=CLERK
            )
    with pytest.raises(AppError) as exc2:  # 退役要原因
        async with UnitOfWork() as s:
            await service.change_status(
                s, c.id, CopyStatusIn(status="RETIRED", version=3), actor=MANAGER
            )
    assert exc2.value.code == "CORE_REASON_REQUIRED"
    async with UnitOfWork() as s:
        await service.change_status(
            s,
            c.id,
            CopyStatusIn(status="RETIRED", reason="缺件无法补齐", version=3),
            actor=MANAGER,
        )
    async with UnitOfWork() as s:
        assert c.id not in [x.id for x in await service.list_copies(s)]
        assert c.id in [x.id for x in await service.list_copies(s, status="RETIRED")]
        detail = await service.get_copy(s, c.id)
    assert detail.status == "RETIRED"
    assert await count(Outbox) >= 3
    assert await count(AuditLog) > 0


async def test_qr_tag_replace_revokes_old():
    w = await make_world()
    _, _, c = await make_copy(w)
    async with UnitOfWork() as s:
        old = await service.issue_tag(s, c.id, AssetTagIssueIn(kind="QR"), actor=MANAGER)
    assert old.url and old.url.endswith(f"/g/{old.token}")
    async with UnitOfWork() as s:
        pub = await service.resolve_asset_tag(s, old.token)  # type: ignore[arg-type]
    assert pub.code == c.code and pub.title_name == "卡坦"
    async with UnitOfWork() as s:
        new = await service.issue_tag(s, c.id, AssetTagIssueIn(kind="QR"), actor=MANAGER)
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.resolve_asset_tag(s, old.token)  # type: ignore[arg-type]
    assert exc.value.status_code == 410
    async with UnitOfWork() as s:
        assert (await service.resolve_asset_tag(s, new.token)).id == c.id  # type: ignore[arg-type]
        await service.revoke_tag(s, new.tag_id, actor=MANAGER)
    with pytest.raises(NotFound):
        async with UnitOfWork() as s:
            await service.resolve_asset_tag(s, "nonexistent-token")


async def test_uhf_epc_unique_and_normalized():
    w = await make_world()
    _, _, a = await make_copy(w, "A")
    _, _, b = await make_copy(w, "B")
    async with UnitOfWork() as s:
        t = await service.issue_tag(
            s, a.id, AssetTagIssueIn(kind="UHF", epc="e2 00-12:ab"), actor=MANAGER
        )
    assert t.epc == "E20012AB" and t.token is None
    with pytest.raises(Conflict) as exc:
        async with UnitOfWork() as s:
            await service.issue_tag(
                s, b.id, AssetTagIssueIn(kind="UHF", epc="E20012AB"), actor=MANAGER
            )
    assert exc.value.code == "GAM_EPC_IN_USE"
    with pytest.raises(AppError):
        async with UnitOfWork() as s:
            await service.issue_tag(s, b.id, AssetTagIssueIn(kind="UHF", epc="XYZ"), actor=MANAGER)
    async with UnitOfWork() as s:
        detail = await service.get_copy(s, a.id)
    assert [(x.kind, x.epc) for x in detail.tags] == [("UHF", "E20012AB")]


async def test_http_public_and_staff_views():
    """公开视图与店员视图；店员不能改作品、不能退役（S3-AC-07）。"""
    w = await make_world()
    title, _, c = await make_copy(w)
    async with UnitOfWork() as s:
        tag = await service.issue_tag(s, c.id, AssetTagIssueIn(kind="NFC"), actor=MANAGER)
        hidden = await service.create_title(s, title_in("下架", listed=False), actor=MANAGER)
    async with client(principal=None) as anon:
        r = await anon.get(f"/api/v1/gam/tags/{tag.token}")
        assert r.status_code == 200 and r.json()["code"] == c.code
        assert "locations" not in r.json()
        r = await anon.get("/api/v1/gam/titles")
        assert [t["name"] for t in r.json()] == ["卡坦"]
        assert r.json()[0]["available_count"] == 1
        assert (await anon.get(f"/api/v1/gam/titles/{hidden.id}")).status_code == 404
        assert (await anon.get("/api/v1/gam/copies")).status_code == 401
    async with client(principal=CLERK) as staff:
        assert (await staff.get(f"/api/v1/gam/titles/{hidden.id}")).status_code == 200
        assert len((await staff.get("/api/v1/gam/copies")).json()) == 1
        r = await staff.post(
            "/api/v1/gam/titles",
            json=title_in("X").model_dump(mode="json"),
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 403
        r = await staff.post(
            f"/api/v1/gam/copies/{c.id}/status",
            json={"status": "RETIRED", "version": c.version},
            headers={"Idempotency-Key": "k1b"},
        )
        assert r.status_code == 403
    async with client(principal=MANAGER) as m:
        body = title_in("新作").model_dump(mode="json")
        r1 = await m.post("/api/v1/gam/titles", json=body, headers={"Idempotency-Key": "k2"})
        r2 = await m.post("/api/v1/gam/titles", json=body, headers={"Idempotency-Key": "k2"})
        assert r1.status_code == 201 and r1.json()["id"] == r2.json()["id"]
        r = await m.post(
            "/api/v1/gam/copies",
            json={"edition_id": str(c.edition_id), "count": 2},
            headers={"Idempotency-Key": "k3"},
        )
        assert r.status_code == 201 and len(r.json()) == 2
    assert title.code == "G0001"


async def test_on_shelf_and_on_table_counts():
    """S14c-AC-01、02：作品列表 / 详情给在架、在桌盒数；在店状态给全店在架数。"""
    from sqlalchemy import update

    from app.gam.models import ON_TABLE, GameCopy

    w = await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(s, title_in("璀璨宝石"), actor=MANAGER)
        ed = await service.create_edition(
            s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
        )
        copies = await service.create_copies(
            s,
            CopyIn(edition_id=ed.id, count=3, home_shelf_zone_id=w.shelves["R001-L02"]),
            actor=MANAGER,
        )
        await s.execute(
            update(GameCopy).where(GameCopy.asset_id == copies[0].id).values(status=ON_TABLE)
        )
    async with client(None) as anon:
        brief = (await anon.get("/api/v1/gam/titles")).json()[0]
        detail = (await anon.get(f"/api/v1/gam/titles/{t.id}")).json()
        floor = (await anon.get("/api/v1/gam/floor")).json()
    assert (brief["available_count"], brief["on_table_count"]) == (2, 1)
    assert (detail["available_count"], detail["on_table_count"]) == (2, 1)
    assert floor["copies_on_shelf"] == 2


async def test_copy_carries_title_cover():
    """S14g-AC-05：库存列表、详情带作品封面，店员端桌游库显示。"""
    w = await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(
            s, title_in("璀璨宝石", cover_url="https://img.example.com/s.jpg"), actor=MANAGER
        )
        ed = await service.create_edition(
            s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
        )
        (c,) = await service.create_copies(
            s, CopyIn(edition_id=ed.id, home_shelf_zone_id=w.shelves["R001-L01"]), actor=MANAGER
        )
    _, _, bare = await make_copy(w)
    assert c.title_cover_url == "https://img.example.com/s.jpg"
    async with UnitOfWork() as s:
        rows = {r.code: r.title_cover_url for r in await service.list_copies(s)}
        detail = await service.get_copy(s, c.id)
    assert rows[c.code] == "https://img.example.com/s.jpg"
    assert rows[bare.code] is None
    assert detail.title_cover_url == "https://img.example.com/s.jpg"


async def test_catalog_only_title_enters_store_with_first_copy():
    """只在资料库的作品店里两端都看不到，后台能查到；入库第一盒时自动上架。"""
    await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(s, title_in("只有资料的", listed=False), actor=MANAGER)
        ed = await service.create_edition(
            s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
        )
        assert await service.search_titles(s) == []
        assert await service.search_titles(s, include_unlisted=True) == []
        found = await service.search_titles(s, include_unlisted=True, include_catalog=True)
        assert [(x.id, x.in_store) for x in found] == [(t.id, False)]
        # 顾客传了参数也看不到
        assert await service.search_titles(s, include_catalog=True) == []
    async with UnitOfWork() as s:
        await service.create_copies(s, CopyIn(edition_id=ed.id, count=1), actor=MANAGER)
    async with UnitOfWork() as s:
        (shown,) = await service.search_titles(s)
        assert (shown.listed, shown.in_store) == (True, True)


async def test_unlisted_title_with_stock_stays_unlisted():
    """店长主动下架、仍有库存的：店员看得到，再入库也不会自动上架。"""
    w = await make_world()
    title, ed, _ = await make_copy(w)
    async with UnitOfWork() as s:
        (await s.get(GameTitle, title.id)).listed = False
    async with UnitOfWork() as s:
        await service.create_copies(s, CopyIn(edition_id=ed.id, count=1), actor=MANAGER)
    async with UnitOfWork() as s:
        assert await service.search_titles(s) == []
        (seen,) = await service.search_titles(s, include_unlisted=True)
        assert (seen.listed, seen.in_store) == (False, True)
