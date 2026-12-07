"""门店地图（S10b-AC-01）：校验、版本冲突、权限、审计。"""

import uuid

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.plt.models import AuditLog
from app.str import service
from app.str.schemas import LayoutElementIn, LayoutFloorIn, LayoutIn, ShelfIn
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.str.helpers import ACTOR, make_store_with_table


def _el(kind: str, **kw) -> LayoutElementIn:  # type: ignore[no-untyped-def]
    return LayoutElementIn(kind=kind, **{"x": 0, "y": 0, "w": 2, "h": 2, **kw})  # type: ignore[arg-type]


async def _save(elements: list[LayoutElementIn], version: int = 0):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await service.save_layout(
            s, LayoutIn(version=version, elements=elements), actor=ACTOR
        )


async def test_save_and_replace():
    _, table = await make_store_with_table()
    async with UnitOfWork() as s:
        shelf = await service.create_shelf(s, ShelfIn(code="R001"), actor=ACTOR)
        assert (await service.get_layout(s)).elements == []
    out = await _save(
        [
            _el("TABLE", ref_id=table.id, x=2, y=3),
            _el("SHELF", ref_id=shelf.id, x=10),
            _el("WALL", w=40, h=1, y=23, label="外墙"),
        ]
    )
    assert out.version == 1 and len(out.elements) == 3
    out = await _save([_el("DOOR", x=38, y=22)], version=1)  # 整张图替换
    assert out.version == 2 and [e.kind for e in out.elements] == ["DOOR"]
    async with UnitOfWork() as s:
        log = (
            (await s.execute(select(AuditLog).where(AuditLog.action == "str.layout.save")))
            .scalars()
            .all()
        )
    assert [entry.after["elements"] for entry in log] == [3, 1]  # type: ignore[index]


async def test_rejects_invalid():
    _, table = await make_store_with_table()
    cases = [
        ([_el("WALL", x=39, w=2)], "STR_LAYOUT_OUT_OF_BOUNDS"),
        ([_el("TABLE")], "STR_LAYOUT_REF_REQUIRED"),
        ([_el("TABLE", ref_id=uuid.uuid4())], "STR_LAYOUT_REF_NOT_FOUND"),
        (
            [_el("TABLE", ref_id=table.id), _el("TABLE", ref_id=table.id, x=5)],
            "STR_LAYOUT_REF_DUPLICATE",
        ),
        ([_el("LABEL", ref_id=table.id)], "STR_LAYOUT_REF_UNEXPECTED"),
    ]
    for elements, code in cases:
        with pytest.raises(AppError) as exc:
            await _save(elements)
        assert exc.value.code == code
    await _save([])
    with pytest.raises(Conflict):
        await _save([], version=0)  # 旧版本号


async def test_api_permissions():
    _, table = await make_store_with_table()
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    body = {
        "version": 0,
        "elements": [{"kind": "TABLE", "ref_id": str(table.id), "x": 1, "y": 1, "w": 3, "h": 2}],
    }
    key = {"Idempotency-Key": "k"}
    async with client(None) as c:
        r = await c.get("/api/v1/str/layout")  # 公开
        assert r.status_code == 200 and r.json()["cols"] == 40
    async with client(staff) as c:
        assert (await c.put("/api/v1/str/layout", json=body, headers=key)).status_code == 403
    async with client(mgr) as c:
        r = await c.put("/api/v1/str/layout", json=body, headers=key)
        assert r.status_code == 200, r.text
        assert r.json()["version"] == 1
        bad = {"version": 1, "elements": [{**body["elements"][0], "x": 40}]}  # type: ignore[dict-item]
        r = await c.put("/api/v1/str/layout", json=bad, headers={"Idempotency-Key": "k2"})
        assert r.status_code == 422


async def test_floors_shapes_rotation_roundtrip():
    """S14b-AC-02：两层、新元素、圆桌、旋转，读回一致；审计记楼层数。"""
    _, table = await make_store_with_table()
    floors = [LayoutFloorIn(code="1F", name="一楼"), LayoutFloorIn(code="2F", name="二楼")]
    els = [
        _el("ROOM", label="包厢 A", floor="2F", w=10, h=8),
        _el("TABLE", ref_id=table.id, floor="2F", x=2, y=2, shape="ROUND", rotation=45),
        _el("STAIRS", label="下一楼", floor="2F", x=20),
        _el("STAIRS", label="上二楼", x=20),
        _el("PLANT", x=30),
        _el("DESK", label="前台", x=30, y=10, w=6, h=2, rotation=90),
        _el("WINDOW", x=5, w=8, h=1),
    ]
    async with UnitOfWork() as s:
        out = await service.save_layout(
            s, LayoutIn(version=0, floors=floors, elements=els), actor=ACTOR
        )
    assert out.version == 1
    assert [(f.code, f.name) for f in out.floors] == [("1F", "一楼"), ("2F", "二楼")]
    async with UnitOfWork() as s:
        got = await service.get_layout(s)
    key = lambda e: (e.floor, e.kind, e.x, e.y)  # noqa: E731
    want = sorted(
        [
            (
                e.floor,
                e.kind,
                e.label,
                e.x,
                e.y,
                e.w,
                e.h,
                e.shape if e.kind == "TABLE" else None,
                e.rotation,
            )
            for e in els
        ]
    )
    have = sorted(
        [
            (e.floor, e.kind, e.label, e.x, e.y, e.w, e.h, e.shape, e.rotation)
            for e in sorted(got.elements, key=key)
        ]
    )
    assert have == want
    # 楼层顺序按提交顺序；改顺序再保存
    async with UnitOfWork() as s:
        out = await service.save_layout(
            s, LayoutIn(version=1, floors=list(reversed(floors)), elements=els), actor=ACTOR
        )
    assert [f.code for f in out.floors] == ["2F", "1F"]
    async with UnitOfWork() as s:
        log = (
            (await s.execute(select(AuditLog).where(AuditLog.action == "str.layout.save")))
            .scalars()
            .all()
        )
    assert log[-1].after["floors"] == 2  # type: ignore[index]


async def test_table_defaults_to_rect():
    _, table = await make_store_with_table()
    out = await _save([_el("TABLE", ref_id=table.id)])
    assert out.elements[0].shape == "RECT" and out.elements[0].floor == "1F"
    assert [f.code for f in out.floors] == ["1F"]


async def test_rejects_invalid_v2():
    """S14b-AC-03"""
    _, table = await make_store_with_table()
    one = [LayoutFloorIn(code="1F")]
    cases = [
        ([LayoutFloorIn(code="1F"), LayoutFloorIn(code="1F")], [], "STR_LAYOUT_FLOOR_DUPLICATE"),
        (one, [_el("WALL", floor="2F")], "STR_LAYOUT_FLOOR_NOT_FOUND"),
        (one, [_el("WALL", shape="ROUND")], "STR_LAYOUT_SHAPE_UNEXPECTED"),
        (one, [_el("TABLE", ref_id=table.id, rotation=20)], "STR_LAYOUT_ROTATION_INVALID"),
        (one, [_el("ROOM")], "STR_LAYOUT_LABEL_REQUIRED"),
    ]
    for floors, els, code in cases:
        with pytest.raises(AppError) as err:
            async with UnitOfWork() as s:
                await service.save_layout(
                    s, LayoutIn(version=0, floors=floors, elements=els), actor=ACTOR
                )
        assert err.value.code == code
    for n in (0, 6):
        with pytest.raises(ValidationError):
            LayoutIn(
                version=0,
                floors=[LayoutFloorIn(code=f"{i}F") for i in range(1, n + 1)],
                elements=[],
            )
    with pytest.raises(ValidationError):
        LayoutFloorIn(code="一楼")
