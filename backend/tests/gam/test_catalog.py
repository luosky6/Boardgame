"""S3 目录：作品与扩展、编号、词表、版本关系、搜索（S3-AC-08、11 后端）。"""

import asyncio

import pytest

from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.gam import service
from app.gam.schemas import (
    CopyIn,
    CopyStatusIn,
    EditionIn,
    RelationIn,
    TermUpdate,
    TitleUpdate,
)
from tests.gam.helpers import MANAGER, make_world, title_in


async def test_codes_and_expansions():
    await make_world()
    async with UnitOfWork() as s:
        a = await service.create_title(s, title_in("卡坦岛"), actor=MANAGER)
        b = await service.create_title(s, title_in("璀璨宝石"), actor=MANAGER)
        e1 = await service.create_title(
            s, title_in("卡坦岛：航海家", kind="EXPANSION", base_title_id=a.id), actor=MANAGER
        )
        e2 = await service.create_title(
            s, title_in("卡坦岛：城市与骑士", kind="EXPANSION", base_title_id=a.id), actor=MANAGER
        )
        v1 = await service.create_edition(
            s, EditionIn(title_id=e1.id, name="中文版", language="中文"), actor=MANAGER
        )
    assert (a.code, b.code, e1.code, e2.code) == ("G0001", "G0002", "G0001-E01", "G0001-E02")
    assert v1.code == "G0001-E01-V01"
    async with UnitOfWork() as s:
        detail = await service.get_title(s, a.id)
    assert [x.code for x in detail.expansions] == ["G0001-E01", "G0001-E02"]


async def test_expansion_of_expansion_rejected():
    await make_world()
    async with UnitOfWork() as s:
        a = await service.create_title(s, title_in("卡坦岛"), actor=MANAGER)
        e = await service.create_title(
            s, title_in("航海家", kind="EXPANSION", base_title_id=a.id), actor=MANAGER
        )
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.create_title(
                s, title_in("套娃", kind="EXPANSION", base_title_id=e.id), actor=MANAGER
            )
    assert exc.value.code == "GAM_EXPANSION_OF_EXPANSION"


async def test_manual_code_format_and_duplicate():
    await make_world()
    async with UnitOfWork() as s:
        await service.create_title(s, title_in("A", code="G0100"), actor=MANAGER)
        nxt = await service.create_title(s, title_in("B"), actor=MANAGER)
    assert nxt.code == "G0101"
    with pytest.raises(AppError):
        async with UnitOfWork() as s:
            await service.create_title(s, title_in("C", code="X1"), actor=MANAGER)
    with pytest.raises(Conflict):
        async with UnitOfWork() as s:
            await service.create_title(s, title_in("D", code="G0100"), actor=MANAGER)


async def test_concurrent_editions_get_distinct_codes():
    await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(s, title_in("卡坦岛"), actor=MANAGER)

    async def add(i: int):  # type: ignore[no-untyped-def]
        async with UnitOfWork() as s:
            return await service.create_edition(
                s, EditionIn(title_id=t.id, name=f"版{i}", language="中文"), actor=MANAGER
            )

    eds = await asyncio.gather(*(add(i) for i in range(5)))
    assert sorted(e.code for e in eds) == [f"G0001-V0{i}" for i in range(1, 6)]


async def test_relation_cycle_rejected():
    await make_world()
    async with UnitOfWork() as s:
        a = await service.create_title(s, title_in("卡坦岛"), actor=MANAGER)
        e = await service.create_title(
            s, title_in("航海家", kind="EXPANSION", base_title_id=a.id), actor=MANAGER
        )
        va = await service.create_edition(
            s, EditionIn(title_id=a.id, name="中文版", language="中文"), actor=MANAGER
        )
        ve = await service.create_edition(
            s, EditionIn(title_id=e.id, name="中文版", language="中文"), actor=MANAGER
        )
        rel = await service.create_relation(
            s,
            RelationIn(from_edition_id=ve.id, to_edition_id=va.id, kind="REQUIRES"),
            actor=MANAGER,
        )
    assert (rel.from_code, rel.to_code) == ("G0001-E01-V01", "G0001-V01")
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.create_relation(
                s,
                RelationIn(from_edition_id=va.id, to_edition_id=ve.id, kind="REQUIRES"),
                actor=MANAGER,
            )
    assert exc.value.code == "GAM_RELATION_CYCLE"
    with pytest.raises(AppError):
        async with UnitOfWork() as s:
            await service.create_relation(
                s,
                RelationIn(from_edition_id=va.id, to_edition_id=va.id, kind="COMPATIBLE_WITH"),
                actor=MANAGER,
            )
    async with UnitOfWork() as s:
        detail = await service.get_title(s, e.id)
        assert [r.kind for r in detail.relations] == ["REQUIRES"]
        await service.delete_relation(s, rel.id, actor=MANAGER)
        assert (await service.get_title(s, e.id)).relations == []


async def test_search_filters_and_available_count():
    w = await make_world()
    async with UnitOfWork() as s:
        coop = await service.create_title(
            s,
            title_in(
                "瘟疫危机",
                difficulty=2,
                min_players=2,
                max_players=4,
                term_ids=[w.terms["合作"], w.terms["新手友好"]],
                aliases=["Pandemic"],
            ),
            actor=MANAGER,
        )
        await service.create_title(
            s, title_in("重策", difficulty=4, min_players=1, max_players=4), actor=MANAGER
        )
        await service.create_title(
            s, title_in("两人对战", difficulty=1, min_players=2, max_players=2), actor=MANAGER
        )
        hidden = await service.create_title(s, title_in("下架的", listed=False), actor=MANAGER)
        ed = await service.create_edition(
            s, EditionIn(title_id=coop.id, name="中文版", language="中文"), actor=MANAGER
        )
        copies = await service.create_copies(s, CopyIn(edition_id=ed.id, count=3), actor=MANAGER)
        await service.change_status(
            s, copies[0].id, CopyStatusIn(status="INSPECTION", version=1), actor=MANAGER
        )
    async with UnitOfWork() as s:
        found = await service.search_titles(s, players=4, max_difficulty=2)
        assert [t.name for t in found] == ["瘟疫危机"]
        assert found[0].available_count == 2  # 送检的那盒不算
        assert found[0].mechanics == ["合作"] and found[0].staff_tags == ["新手友好"]
        assert [t.name for t in await service.search_titles(s, q="pandemic")] == ["瘟疫危机"]
        both = await service.search_titles(s, mechanic_ids=[w.terms["合作"], w.terms["推理"]])
        assert both == []
        assert hidden.id not in [t.id for t in await service.search_titles(s)]
        assert hidden.id in [
            t.id
            for t in await service.search_titles(s, include_unlisted=True, include_catalog=True)
        ]


async def test_inactive_term_cannot_be_newly_selected():
    w = await make_world()
    async with UnitOfWork() as s:
        t = await service.create_title(s, title_in("A", term_ids=[w.terms["推理"]]), actor=MANAGER)
        await service.update_term(
            s, w.terms["推理"], TermUpdate(name="推理", active=False), actor=MANAGER
        )
    async with UnitOfWork() as s:  # 已关联的停用词可以保留
        data = TitleUpdate(
            **title_in("A2", term_ids=[w.terms["推理"]]).model_dump(
                exclude={"kind", "base_title_id", "code"}
            ),
            version=t.version,
        )
        out = await service.update_title(s, t.id, data, actor=MANAGER)
        assert out.name == "A2" and out.mechanics == ["推理"]
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.create_title(s, title_in("B", term_ids=[w.terms["推理"]]), actor=MANAGER)
    assert exc.value.code == "GAM_TERM_INACTIVE"
