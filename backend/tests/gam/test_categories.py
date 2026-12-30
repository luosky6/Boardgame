"""S54 桌游分类：S54-AC-01~03、08，迁移来回。"""

import asyncio
from typing import Any

import pytest
from alembic import command
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.dbtools import grant_runtime
from app.gam import service
from app.gam.category_defaults import CATEGORIES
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


async def _names(title_id: Any) -> set[str]:
    async with UnitOfWork() as s:
        names = {t.id: t.name for t in await service.list_terms(s)}
        got = next(
            b for b in await service.search_titles(s, include_unlisted=True) if b.id == title_id
        )
    return {names[i] for i in got.category_ids}


async def test_ac01_parent_rules():
    w = await make_world()
    with pytest.raises(ValidationError):
        TermIn(kind="SUBCATEGORY", name="记忆")
    with pytest.raises(ValidationError):
        TermIn(kind="CATEGORY", name="聚会", parent_id=w.terms["合作"])
    e = await error(_term(kind="SUBCATEGORY", name="记忆", parent_id=w.terms["合作"]))
    assert e.code == "GAM_TERM_PARENT"
    party = await _term(kind="CATEGORY", name="聚会")
    sub = await _term(kind="SUBCATEGORY", name="记忆", parent_id=party.id)
    assert sub.parent_id == party.id
    e = await error(_term(kind="SUBCATEGORY", name="更细", parent_id=sub.id))
    assert e.code == "GAM_TERM_PARENT"


async def test_ac02_subcategory_brings_category():
    w = await make_world()
    party = await _term(kind="CATEGORY", name="聚会")
    sub = await _term(kind="SUBCATEGORY", name="记忆", parent_id=party.id)
    t = await _title("测试桌游", [sub.id, w.terms["合作"]])
    assert set(t.category_ids) == {party.id, sub.id}
    assert t.mechanics == ["合作"]  # 分类不混进机制
    data = {k: v for k, v in t.model_dump().items() if k in TitleUpdate.model_fields}
    async with UnitOfWork() as s:
        t = await service.update_title(
            s, t.id, TitleUpdate(**data | {"term_ids": [party.id]}), actor=MANAGER
        )
    assert t.category_ids == [party.id]


async def test_ac03_load_defaults_only_fills_missing():
    w = await make_world()
    own = await _term(kind="CATEGORY", name="店长自定")
    kept = await _title("Cabo", [own.id])
    fresh = await _title("沙丘：帝国", [w.terms["合作"]])
    other = await _title("没有默认归类的")
    async with client(CLERK) as c:
        assert (await c.post(LOAD, headers={"Idempotency-Key": "x"})).status_code == 403

    total = len(CATEGORIES) + sum(len(v) for v in CATEGORIES.values())
    assert await _load("a") == {"added": total, "classified": 1}
    assert await _names(kept.id) == {"店长自定"}
    assert await _names(fresh.id) == {"德式策略", "工人放置", "卡牌对战", "卡牌构筑"}
    assert await _names(other.id) == set()
    async with UnitOfWork() as s:
        now = await service.get_title(s, fresh.id)
    assert now.mechanics == ["合作"] and now.version == fresh.version + 1
    assert await _load("b") == {"added": 0, "classified": 0}
    async with UnitOfWork() as s:
        n = await s.scalar(
            select(func.count()).where(AuditLog.action == "gam.category.load_defaults")
        )
    assert n == 1


async def test_ac03_inactive_terms_stay_off():
    await make_world()
    await _load("a")
    async with UnitOfWork() as s:
        t = next(x for x in await service.list_terms(s, "CATEGORY") if x.name == "聚会")
        await service.update_term(s, t.id, TermUpdate(name="聚会", active=False), actor=MANAGER)
    title = await _title("Cabo")
    assert await _load("b") == {"added": 0, "classified": 0}
    assert await _names(title.id) == set()


async def _deactivate(term: Any) -> None:
    async with UnitOfWork() as s:
        await service.update_term(
            s, term.id, TermUpdate(name=term.name, active=False), actor=MANAGER
        )


async def test_ac03_own_subcategory_and_inactive_subcategory():
    await make_world()
    mine = await _term(kind="CATEGORY", name="店长自定")
    await _term(kind="SUBCATEGORY", name="记忆", parent_id=mine.id)
    party = await _term(kind="CATEGORY", name="聚会")
    react = await _term(kind="SUBCATEGORY", name="动作反应", parent_id=party.id)
    await _deactivate(react)
    cabo, bell = await _title("Cabo"), await _title("哈铃果铃")
    await _load("a")
    assert await _names(cabo.id) == {"店长自定", "记忆"}  # 按店长的大类归
    assert await _names(bell.id) == {"聚会"}  # 细分停用，仍归到大类


async def test_ac03_concurrent_loads_classify_once():
    await make_world()
    title = await _title("Cabo")
    got = await asyncio.gather(_load("a"), _load("b"))
    assert sorted(x["classified"] for x in got) == [0, 1]
    assert await _names(title.id) == {"聚会", "记忆"}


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
    assert (await task)["classified"] == 0
    assert await _names(title.id) == {"店长自定"}


async def test_inactive_category_not_brought_by_subcategory():
    await make_world()
    party = await _term(kind="CATEGORY", name="聚会")
    sub = await _term(kind="SUBCATEGORY", name="记忆", parent_id=party.id)
    await _deactivate(party)
    assert (await error(_title("新作品", [sub.id]))).code == "GAM_TERM_INACTIVE"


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
        assert {t.name for t in await service.list_terms(s)} == set(w.terms)
        assert (await s.scalars(select(TitleTerm.term_id))).all() == [w.terms["合作"]]
