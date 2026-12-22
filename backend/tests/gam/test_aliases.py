"""S28d 集石机制对照（GAM-17）：S28d-AC-09~11，迁移写入默认对照。"""

import asyncio
from typing import Any

import pytest
from alembic import command
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.dbtools import grant_runtime
from app.gam import service
from app.gam.mechanic_defaults import GSTONE_MECHANICS
from app.gam.schemas import MechanicAliasIn, TermUpdate
from app.gam.service import aliases, lookup
from app.plt.models import AuditLog
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.gam.helpers import CLERK, MANAGER, make_world
from tests.plt.helpers import client
from tests.ses.helpers import error

BASE = "/api/v1/gam/mechanic-aliases"


async def _draft() -> Any:
    """示例作品的模式是：合作、骰子、太空。"""
    async with UnitOfWork() as s:
        return await lookup.draft_from_gstone(s, "1")


async def _add(alias: str, term_id: Any) -> Any:
    async with UnitOfWork() as s:
        return await aliases.add_alias(
            s, MechanicAliasIn(alias=alias, term_id=term_id), actor=MANAGER
        )


@pytest.fixture(autouse=True)
def _mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "game_lookup_provider", "mock")


async def test_ac09_map_unmatched_then_auto_match():
    w = await make_world()
    assert "太空" in (await _draft()).unmatched_modes
    async with client(MANAGER) as c:
        r = await c.post(
            BASE,
            json={"alias": " 太空 ", "term_id": str(w.terms["推理"])},
            headers={"Idempotency-Key": "a"},
        )
        assert r.status_code == 201 and r.json()["alias"] == "太空"
        assert [a["alias"] for a in (await c.get(BASE)).json()] == ["太空"]
    d = await _draft()
    assert w.terms["推理"] in d.term_ids and "太空" not in d.unmatched_modes
    async with client(CLERK) as c:
        assert (await c.get(BASE)).status_code == 403
        r = await c.post(BASE, json={}, headers={"Idempotency-Key": "b"})
        assert r.status_code == 403


async def test_ac10_inactive_duplicate_and_delete():
    w = await make_world()
    row = await _add("太空", w.terms["推理"])
    e = await error(_add("太空", w.terms["合作"]))
    assert e.code == "GAM_ALIAS_TAKEN" and e.details == {"alias": "太空", "term": "推理"}
    # 推荐标签不是机制
    assert (await error(_add("别的", w.terms["新手友好"]))).code == "GAM_TERM_NOT_FOUND"
    async with UnitOfWork() as s:
        await service.update_term(
            s, w.terms["推理"], TermUpdate(name="推理", active=False), actor=MANAGER
        )
    d = await _draft()
    assert w.terms["推理"] not in d.term_ids and "太空" in d.unmatched_modes
    assert (await error(_add("别的", w.terms["推理"]))).code == "GAM_TERM_INACTIVE"
    async with client(MANAGER) as c:
        assert (await c.delete(f"{BASE}/{row.id}")).status_code == 204
        assert (await c.delete(f"{BASE}/{row.id}")).status_code == 404
    async with UnitOfWork() as s:
        actions = set(
            await s.scalars(select(AuditLog.action).where(AuditLog.target_type == "mechanic_alias"))
        )
    assert actions == {"gam.mechanic_alias.create", "gam.mechanic_alias.delete"}


async def test_ac11_load_defaults_only_fills_missing():
    w = await make_world()
    await _add("合作", w.terms["推理"])  # 店长改过的
    async with client(MANAGER) as c:
        r = await c.post(f"{BASE}/load-defaults", headers={"Idempotency-Key": "d"})
    want = {a for a, n in GSTONE_MECHANICS.items() if n in ("合作", "推理")}
    out = r.json()
    assert (out["added"], out["kept"]) == (len(want) - 1, 1)
    assert out["skipped"] == len(GSTONE_MECHANICS) - len(want)
    async with UnitOfWork() as s:
        rows = {a.alias: a.term_id for a in await aliases.list_aliases(s)}
        again = await aliases.load_defaults(s, actor=MANAGER)
    assert set(rows) == want and rows["合作"] == w.terms["推理"]
    assert again.added == 0


async def test_migration_fills_defaults_for_existing_terms():
    w = await make_world()
    try:
        await asyncio.to_thread(command.downgrade, alembic_config(), "0060")
    finally:
        await asyncio.to_thread(command.upgrade, alembic_config(), "head")
        await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    async with UnitOfWork() as s:
        rows = {a.alias: a.term_id for a in await aliases.list_aliases(s)}
    assert rows == {a: w.terms[n] for a, n in GSTONE_MECHANICS.items() if n in ("合作", "推理")}
