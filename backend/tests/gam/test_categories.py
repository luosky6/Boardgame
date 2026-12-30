"""S54 桌游分类：S54-AC-01~03、08，迁移来回。"""

import asyncio
from typing import Any

import pytest
from alembic import command
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.dbtools import grant_runtime
from app.gam import service
from app.gam.category_defaults import CATEGORIES, GAMES, MECHANICS
from app.gam.models import TitleTerm
from app.gam.schemas import TermIn, TermUpdate, TitleUpdate
from app.gam.service import lookup
from app.plt.models import AuditLog
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.gam.helpers import CLERK, MANAGER, make_world, title_in
from tests.plt.helpers import client
from tests.ses.helpers import error

LOAD = "/api/v1/gam/vocabulary/load-default-categories"


async def _term(**kw: Any) -> Any:
    async with UnitOfWork() as s:
        return await service.create_term(s, TermIn(**kw), actor=MANAGER)


async def _title(name: str, term_ids: list[Any] | None = None) -> Any:
    async with UnitOfWork() as s:
        return await service.create_title(s, title_in(name, term_ids=term_ids or []), actor=MANAGER)


async def _load(key: str) -> Any:
    async with client(MANAGER) as c:
        r = await c.post(LOAD, headers={"Idempotency-Key": key})
    assert r.status_code == 200
    return r.json()


async def _marks(title_id: Any) -> tuple[set[str], set[str]]:
    """作品的（大类，机制）。"""
    async with UnitOfWork() as s:
        names = {t.id: t.name for t in await service.list_terms(s)}
        got = next(
            b for b in await service.search_titles(s, include_unlisted=True) if b.id == title_id
        )
    return {names[i] for i in got.category_ids}, set(got.mechanics)


async def _deactivate(name: str) -> None:
    async with UnitOfWork() as s:
        t = next(x for x in await service.list_terms(s) if x.name == name)
        await service.update_term(s, t.id, TermUpdate(name=name, active=False), actor=MANAGER)


def test_ac01_defaults_use_known_terms():
    for name, (categories, mechanics) in GAMES.items():
        assert categories and set(categories) <= set(CATEGORIES), name
        assert set(mechanics) <= set(MECHANICS), name
        assert len(name) <= 64
    assert "抽象" not in CATEGORIES
    assert "德式策略" in GAMES["花砖物语"][0] and "德式策略" in GAMES["璀璨宝石"][0]
    assert "聚会" in GAMES["UNO"][0]


async def test_ac02_category_is_separate_from_mechanics():
    w = await make_world()
    party = await _term(kind="CATEGORY", name="聚会")
    t = await _title("测试桌游", [party.id, w.terms["合作"]])
    assert t.category_ids == [party.id] and t.mechanics == ["合作"]
    assert (await error(_term(kind="CATEGORY", name="聚会"))).code == "GAM_DUPLICATE"
    # 改别的字段大类还在；换大类后只剩新的
    card = await _term(kind="CATEGORY", name="卡牌")
    data = {k: v for k, v in t.model_dump().items() if k in TitleUpdate.model_fields}
    async with UnitOfWork() as s:
        same = await service.update_title(
            s, t.id, TitleUpdate(**data | {"duration_min": 45}), actor=MANAGER
        )
    assert same.category_ids == [party.id] and same.mechanics == ["合作"]
    data |= {"version": same.version, "term_ids": [card.id, w.terms["合作"]]}
    async with UnitOfWork() as s:
        now = await service.update_title(s, t.id, TitleUpdate(**data), actor=MANAGER)
    assert now.category_ids == [card.id] and now.mechanics == ["合作"]


async def test_ac03_load_defaults_only_fills_missing():
    w = await make_world()
    own = await _term(kind="CATEGORY", name="店长自定")
    cat_only = await _title("Cabo", [own.id])
    coop_only = await _title("骇客潜行", [w.terms["合作"]])
    mech_only = await _title("行动代号", [w.terms["新手友好"], w.terms["合作"], w.terms["推理"]])
    both = await _title("阿瓦隆", [own.id, w.terms["推理"]])
    other = await _title("没有默认分类的")
    async with client(CLERK) as c:
        assert (await c.post(LOAD, headers={"Idempotency-Key": "x"})).status_code == 403

    out = await _load("a")
    assert out == {"added": len(CATEGORIES) + len(MECHANICS) - 2, "classified": 3}
    assert await _marks(cat_only.id) == ({"店长自定"}, set(GAMES["Cabo"][1]))
    want = GAMES["骇客潜行"]
    assert await _marks(coop_only.id) == (set(want[0]), {"合作", *want[1]})
    assert await _marks(mech_only.id) == (set(GAMES["行动代号"][0]), {"合作", "推理"})
    assert await _marks(both.id) == ({"店长自定"}, {"推理"})
    assert await _marks(other.id) == (set(), set())
    async with UnitOfWork() as s:
        now = await service.get_title(s, mech_only.id)
    assert now.staff_tags == ["新手友好"] and now.version == mech_only.version + 1
    assert await _load("b") == {"added": 0, "classified": 0}
    async with UnitOfWork() as s:
        n = await s.scalar(
            select(func.count()).where(AuditLog.action == "gam.category.load_defaults")
        )
    assert n == 1


async def test_ac03_inactive_terms_are_not_used():
    await make_world()
    await _load("a")
    await _deactivate("记忆")
    title = await _title("Cabo")
    assert (await _load("b"))["classified"] == 1
    assert await _marks(title.id) == (set(GAMES["Cabo"][0]), set(GAMES["Cabo"][1]) - {"记忆"})


async def test_ac03_concurrent_loads_classify_once():
    await make_world()
    title = await _title("Cabo")
    got = await asyncio.gather(_load("a"), _load("b"))
    assert sorted(x["classified"] for x in got) == [0, 1]
    assert await _marks(title.id) == (set(GAMES["Cabo"][0]), set(GAMES["Cabo"][1]))


async def test_ac03_load_waits_for_title_being_saved():
    await make_world()
    own = await _term(kind="CATEGORY", name="店长自定")
    title = await _title("Cabo")
    data = {k: v for k, v in title.model_dump().items() if k in TitleUpdate.model_fields}
    async with UnitOfWork() as s:
        await service.update_title(
            s, title.id, TitleUpdate(**data | {"term_ids": [own.id]}), actor=MANAGER
        )
        task = asyncio.create_task(_load("a"))
        await asyncio.sleep(0.5)
        assert not task.done()
    await task
    assert await _marks(title.id) == ({"店长自定"}, set(GAMES["Cabo"][1]))


async def test_ac08_gstone_draft_brings_category(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "game_lookup_provider", "mock")
    await make_world()
    await _load("a")
    async with UnitOfWork() as s:
        ids = {t.id for t in await service.list_terms(s, "CATEGORY") if t.name == "聚会"}
        draft = await lookup.draft_from_gstone(s, "1")
    assert ids and ids <= set(draft.term_ids)


async def test_migration_round_trip_keeps_other_terms():
    w = await make_world()
    await _title("Cabo", [w.terms["合作"]])
    await _load("a")
    try:
        await asyncio.to_thread(command.downgrade, alembic_config(), "0080")
    finally:
        await asyncio.to_thread(command.upgrade, alembic_config(), "head")
        await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    async with UnitOfWork() as s:
        assert {t.name for t in await service.list_terms(s)} >= set(w.terms)
        kinds = {t.kind for t in await service.list_terms(s)}
        assert "CATEGORY" not in kinds
        assert w.terms["合作"] in (await s.scalars(select(TitleTerm.term_id))).all()
