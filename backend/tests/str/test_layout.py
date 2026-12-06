"""门店地图（S10b-AC-01）：校验、版本冲突、权限、审计。"""

import uuid

import pytest
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.plt.models import AuditLog
from app.str import service
from app.str.schemas import LayoutElementIn, LayoutIn, ShelfIn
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
