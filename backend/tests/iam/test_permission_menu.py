"""S28b：权限点资料与菜单存数据库（IAM-06、PLT-11，ADR 0015）。"""

import asyncio
import logging
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import AppEnv, Settings
from app.core.db import UnitOfWork
from app.core.permissions import ALL_CODES
from app.dbtools import grant_runtime
from app.iam import service
from app.iam.models import Menu, MenuPermission, Permission, RolePermission
from app.iam.schemas import RoleIn, RoleUpdate, StaffAddIn
from app.main import create_app
from app.plt.models import AuditLog
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.iam.helpers import login, make_staff, principal
from tests.perms import STAFF_DEFAULT_CODES

API = "/api/v1/iam"
MODELS = (Permission, Menu, MenuPermission)

# 升级前写死在 apps/admin-web/src/menu.ts 的菜单：编号 → (路径, 所需权限点)
OLD_MENUS: dict[str, tuple[str, set[str]]] = {
    "M-01": ("overview", {"dat.report.view"}),
    "M-02": ("analytics", {"dat.report.view"}),
    "M-03": ("floor", set()),
    "M-04": ("store", {"str.layout.manage"}),
    "M-05": ("games", {"gam.catalog.manage"}),
    "M-06": ("rules", {"plt.config.manage", "txn.pricing.manage", "mbr.product.manage"}),
    "M-07": ("members", {"iam.user.view", "mbr.product.manage", "mbr.wallet.adjust"}),
    "M-08": ("finance", {"txn.finance.view"}),
    "M-09": ("staff", {"iam.staff.manage"}),
    "M-10": ("templates", {"ops.checklist.template"}),
    "M-11": ("data-quality", {"dat.report.view"}),
    "M-12": ("audit", {"plt.audit.view"}),
    "M-14": ("devices", {"iot.view"}),
    "M-13": ("system", {"plt.config.manage", "dat.export"}),
    "WORKBENCH": ("agent", {"agt.workbench"}),
}


@pytest.fixture(autouse=True)
async def catalog() -> AsyncIterator[None]:
    """资料表清理时保留；这里的测试会改它们，结束后按原样还原。"""
    engine = create_async_engine(TEST_URL, poolclass=NullPool)
    async with engine.connect() as conn:
        rows = {m: [dict(r) for r in (await conn.execute(select(m))).mappings()] for m in MODELS}
    yield
    async with engine.begin() as conn:
        await conn.execute(
            text("TRUNCATE iam.menu_permission, iam.role_permission, iam.menu, iam.permission")
        )
        for model in MODELS:
            await conn.execute(model.__table__.insert(), rows[model])
    await engine.dispose()


def _client(token: str) -> httpx.AsyncClient:
    app = create_app(Settings(app_env=AppEnv.TEST, scheduler_enabled=False))
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://t",
        headers={"Authorization": f"Bearer {token}"},
    )


async def _put(c: httpx.AsyncClient, path: str, body: dict[str, Any]) -> httpx.Response:
    return await c.put(API + path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex})


async def _hr():  # type: ignore[no-untyped-def]
    """有 iam.staff.manage 的非店长。"""
    _, boss = await make_staff("boss", "manager")
    who = await login("hr1")
    async with UnitOfWork() as s:
        role = await service.create_role(
            s, RoleIn(code="hr", name="人事", permissions=["iam.staff.manage"]), actor=boss
        )
        await service.add_staff_by_code(
            s, StaffAddIn(user_code=who.user.code, role_id=role.id), actor=boss
        )
    return who


PERM_FIELDS = ("label", "label_en", "label_ja", "group_name", "group_en", "group_ja", "sort")
MENU_FIELDS = (
    *("title", "title_en", "title_ja", "summary", "summary_en", "summary_ja"),
    *("icon", "sort", "visible", "permissions"),
)


async def _perm(c: httpx.AsyncClient, code: str) -> dict[str, Any]:
    rows = (await c.get(f"{API}/permissions")).json()
    return next(p for p in rows if p["code"] == code)


async def _menu(c: httpx.AsyncClient, code: str) -> dict[str, Any]:
    rows = (await c.get(f"{API}/menus")).json()
    return next(m for m in rows if m["code"] == code)


def _body(row: dict[str, Any], fields: tuple[str, ...], **changes: Any) -> dict[str, Any]:
    return {**{f: row[f] for f in fields}, "version": row["version"], **changes}


# ---------- 迁移与核对 ----------


async def test_ac01_catalog_matches_code_and_old_menus():
    """S28b-AC-01：迁移写入的资料与升级前写死的一致。"""
    async with UnitOfWork() as s:
        perms = {p.code: p for p in await service.list_permissions(s)}
        menus = await service.list_menus(s)
        await service.verify_permission_catalog(s)
    assert perms.keys() == ALL_CODES
    assert all(p.assignable and p.label_en and p.label_ja for p in perms.values())
    assert {c for c, p in perms.items() if p.staff_default} == STAFF_DEFAULT_CODES
    assert perms["txn.refund"].requires_reason and not perms["rsv.manage"].requires_reason
    assert [(m.code, (m.path, set(m.permissions))) for m in menus] == list(OLD_MENUS.items())
    assert all(m.visible and m.title_en and m.title_ja for m in menus)
    assert [m.code for m in menus if m.locked] == ["M-09"]


@pytest.fixture
async def _regrant() -> AsyncIterator[None]:
    yield
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)


async def test_ac01_upgrade_keeps_role_permissions(_regrant: None):
    """S28b-AC-01：升级前后角色记录不变；不认识的编码补成停用，不丢记录、不生效。"""
    who, boss = await make_staff("amy", "staff")
    engine = create_engine(TEST_URL)

    def rows() -> set[tuple[str, str]]:
        with engine.connect() as conn:
            q = "SELECT role_id::text, permission_code FROM iam.role_permission"
            return {(r[0], r[1]) for r in conn.execute(text(q))}

    await asyncio.to_thread(command.downgrade, alembic_config(), "0058")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO iam.role_permission (role_id, permission_code) "
                "SELECT DISTINCT role_id, 'old.gone' FROM iam.role_permission"
            )
        )
    before = rows()
    await asyncio.to_thread(command.upgrade, alembic_config(), "head")
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    assert rows() == before
    engine.dispose()
    amy = await principal(who.token)
    assert amy is not None and amy.permissions == boss.permissions == STAFF_DEFAULT_CODES
    async with UnitOfWork() as s:
        gone = await s.get(Permission, "old.gone")
        assert gone is not None and not gone.active
        await s.execute(RolePermission.__table__.delete().where(text("true")))
        await s.delete(gone)


@pytest.mark.parametrize("change", ["停用", "删除"])
async def test_ac02_missing_code_refuses_to_start(change: str):
    """S28b-AC-02：代码在用的权限点缺失或停用，拒绝启动并报出编码。"""
    async with UnitOfWork() as s:
        row = await s.get(Permission, "txn.refund")
        assert row is not None
        if change == "停用":
            row.active = False
        else:
            await s.delete(row)
    app = create_app(Settings(app_env=AppEnv.TEST, scheduler_enabled=False))
    with pytest.raises(RuntimeError, match=r"txn\.refund"):
        async with app.router.lifespan_context(app):
            pass


async def test_ac03_extra_code_warns_and_cannot_be_assigned(caplog: pytest.LogCaptureFixture):
    """S28b-AC-03：表里多出的编码只警告；不能分配；改角色时保留已有记录。"""
    _, boss = await make_staff("boss", "manager")
    async with UnitOfWork() as s:
        s.add(Permission(code="new.feature", label="新功能", group_name="系统"))
    async with UnitOfWork() as s:
        with caplog.at_level(logging.WARNING):
            await service.verify_permission_catalog(s)
        assert "new.feature" in caplog.text
        listed = {p.code: p.assignable for p in await service.list_permissions(s)}
        assert listed["new.feature"] is False
        with pytest.raises(Exception, match="未定义"):
            await service.create_role(
                s, RoleIn(code="x1", name="x", permissions=["new.feature"]), actor=boss
            )
    async with UnitOfWork() as s:
        role = await service.create_role(
            s, RoleIn(code="x2", name="x", permissions=["txn.refund"]), actor=boss
        )
        s.add(RolePermission(role_id=role.id, permission_code="new.feature"))
        await s.flush()
        out = await service.update_role(
            s, role.id, RoleUpdate(name="x", permissions=["rsv.manage"], version=1), actor=boss
        )
        assert out.permissions == ["rsv.manage"]
        kept = await s.scalars(
            select(RolePermission.permission_code).where(RolePermission.role_id == role.id)
        )
        assert set(kept) == {"new.feature", "rsv.manage"}


async def test_inactive_permission_is_not_effective_for_staff_but_manager_keeps_all():
    """spec §4.1：停用的权限点对非店长不生效；店长不查表。"""
    staff, _ = await make_staff("amy", "staff")
    boss, _ = await make_staff("boss", "manager")
    async with UnitOfWork() as s:
        row = await s.get(Permission, "ses.seat.add")
        assert row is not None
        row.active = False
    amy, manager = await principal(staff.token), await principal(boss.token)
    assert amy is not None and amy.permissions == STAFF_DEFAULT_CODES - {"ses.seat.add"}
    assert manager is not None and manager.permissions == ALL_CODES


# ---------- 权限点接口 ----------


async def test_ac04_rename_permission():
    """S28b-AC-04：改名后列表和缺权限提示用新名称，校验不变，有审计。"""
    boss, _ = await make_staff("boss", "manager")
    staff, _ = await make_staff("amy", "staff")
    async with _client(boss.token) as c:
        old = await _perm(c, "iam.staff.manage")
        r = await _put(
            c,
            "/permissions/iam.staff.manage",
            _body(old, PERM_FIELDS, label=" 管理员工 ", label_ja="  "),
        )
        assert r.status_code == 200
        assert r.json()["label"] == "管理员工"
        assert r.json()["label_ja"] is None  # 空白按没填
        assert (await _perm(c, "iam.staff.manage"))["version"] == old["version"] + 1
    async with _client(staff.token) as c:
        denied = await c.get(f"{API}/staff")
    assert denied.status_code == 403
    assert denied.json()["code"] == "CORE_PERMISSION_DENIED"
    assert denied.json()["message"] == "缺少权限：管理员工"
    assert denied.json()["details"] == {"permission": "iam.staff.manage"}
    async with UnitOfWork() as s:
        log = (
            await s.scalars(select(AuditLog).where(AuditLog.action == "iam.permission.update"))
        ).one()
    assert log.before is not None and log.after is not None
    assert (log.before["label"], log.after["label"]) == (old["label"], "管理员工")


async def test_ac05_non_manager_can_view_but_not_edit():
    """S28b-AC-05：有员工管理权的非店长只能看。"""
    hr = await _hr()
    async with _client(hr.token) as c:
        perm, menu = await _perm(c, "txn.refund"), await _menu(c, "M-03")
        for r in (
            await _put(c, "/permissions/txn.refund", _body(perm, PERM_FIELDS, label="x")),
            await _put(c, "/menus/M-03", _body(menu, MENU_FIELDS, title="x")),
        ):
            assert (r.status_code, r.json()["code"]) == (403, "IAM_MANAGER_ONLY")
        assert await _perm(c, "txn.refund") == perm
        assert await _menu(c, "M-03") == menu


async def test_staff_without_permission_cannot_view_admin_lists():
    staff, _ = await make_staff("amy", "staff")
    async with _client(staff.token) as c:
        assert (await c.get(f"{API}/permissions")).status_code == 403
        assert (await c.get(f"{API}/menus")).status_code == 403
        assert (await c.get(f"{API}/menus/mine")).status_code == 200


async def test_ac06_fixed_fields_rejected():
    """S28b-AC-06：编码、路径、需原因、店员默认等不能改。"""
    boss, _ = await make_staff("boss", "manager")
    async with _client(boss.token) as c:
        perm, menu = await _perm(c, "txn.refund"), await _menu(c, "M-03")
        for field, value in (
            *(("code", "a.b"), ("requires_reason", False)),
            *(("staff_default", True), ("active", False)),
        ):
            body = _body(perm, PERM_FIELDS, **{field: value})
            assert (await _put(c, "/permissions/txn.refund", body)).status_code == 422
        for field, value in (("code", "M-99"), ("path", "x"), ("locked", True), ("open_new", True)):
            body = _body(menu, MENU_FIELDS, **{field: value})
            assert (await _put(c, "/menus/M-03", body)).status_code == 422
        blank = _body(perm, PERM_FIELDS, label="  ")
        assert (await _put(c, "/permissions/txn.refund", blank)).status_code == 422
        assert await _perm(c, "txn.refund") == perm
        assert await _menu(c, "M-03") == menu
        body = _body(perm, PERM_FIELDS)
        assert (await _put(c, "/permissions/no.such", body)).status_code == 404
        assert (await _put(c, "/menus/M-99", _body(menu, MENU_FIELDS))).status_code == 404


async def test_ac10_version_conflict():
    """S28b-AC-10：两人同时改同一条，后者 409。"""
    boss, _ = await make_staff("boss", "manager")
    async with _client(boss.token) as c:
        perm, menu = await _perm(c, "txn.refund"), await _menu(c, "M-03")
        for path, row, fields, key in (
            ("/permissions/txn.refund", perm, PERM_FIELDS, "label"),
            ("/menus/M-03", menu, MENU_FIELDS, "title"),
        ):
            first, second = await asyncio.gather(
                _put(c, path, _body(row, fields, **{key: "甲"})),
                _put(c, path, _body(row, fields, **{key: "乙"})),
            )
            assert sorted((first.status_code, second.status_code)) == [200, 409]
            loser = first if first.status_code == 409 else second
            assert loser.json()["code"] == "IAM_VERSION_CONFLICT"


# ---------- 菜单 ----------


async def _mine(token: str) -> list[dict[str, Any]]:
    async with _client(token) as c:
        r = await c.get(f"{API}/menus/mine", params={"client": "ADMIN"})
    assert r.status_code == 200
    return r.json()


async def test_ac01_my_menus_follow_old_rules():
    """S28b-AC-01：店长、店员看到的菜单与升级前的规则一致。"""
    for name, role, perms in (
        ("boss", "manager", set(ALL_CODES)),
        ("amy", "staff", set(STAFF_DEFAULT_CODES)),
    ):
        who, _ = await make_staff(name, role)
        expected = [c for c, (_, need) in OLD_MENUS.items() if not need or need & perms]
        assert [m["code"] for m in await _mine(who.token)] == expected


async def test_ac07_edit_menu():
    """S28b-AC-07：改名、换顺序、隐藏、改所需权限点；隐藏的带 visible=false。"""
    boss, _ = await make_staff("boss", "manager")
    staff, _ = await make_staff("amy", "staff")
    async with _client(boss.token) as c:
        floor = await _menu(c, "M-03")
        body = _body(floor, MENU_FIELDS, title="前台", sort=1, permissions=["plt.audit.view"])
        assert (await _put(c, "/menus/M-03", body)).status_code == 200
        devices = await _menu(c, "M-14")
        body = _body(devices, MENU_FIELDS, visible=False)
        assert (await _put(c, "/menus/M-14", body)).status_code == 200
        bad = _body(await _menu(c, "M-04"), MENU_FIELDS, permissions=["no.such"])
        assert (await _put(c, "/menus/M-04", bad)).json()["code"] == "IAM_PERMISSION_UNKNOWN"
    mine = await _mine(boss.token)
    assert (mine[0]["code"], mine[0]["title"]) == ("M-03", "前台")
    assert [m["code"] for m in mine if not m["visible"]] == ["M-14"]
    assert "M-03" not in [m["code"] for m in await _mine(staff.token)]
    async with UnitOfWork() as s:
        logs = list(await s.scalars(select(AuditLog).where(AuditLog.action == "iam.menu.update")))
    assert {x.target_id for x in logs} == {"M-03", "M-14"}


async def test_ac08_locked_menu():
    """S28b-AC-08：M-09 不能隐藏、不能改所需权限点；名称可以改。"""
    boss, _ = await make_staff("boss", "manager")
    async with _client(boss.token) as c:
        row = await _menu(c, "M-09")
        for change in ({"visible": False}, {"permissions": []}, {"permissions": ["txn.refund"]}):
            r = await _put(c, "/menus/M-09", _body(row, MENU_FIELDS, **change))
            assert (r.status_code, r.json()["code"]) == (400, "IAM_MENU_LOCKED")
        ok = await _put(c, "/menus/M-09", _body(row, MENU_FIELDS, title="人员"))
        assert ok.status_code == 200


async def test_ac12_every_menu_registered_in_frontend():
    """S28b-AC-12：每个后台菜单在前端都登记了页面，编号和路径一致。"""
    source = Path(__file__).parents[3] / "apps/admin-web/src/menu.ts"
    block = re.search(r"MENU_PATHS = \{(.*?)\}", source.read_text(encoding="utf-8"), re.S)
    assert block is not None
    registered = dict(re.findall(r"'?([\w-]+)'?: '([\w-]+)'", block[1]))
    async with UnitOfWork() as s:
        menus = {m.code: m.path for m in await service.list_menus(s, "ADMIN")}
    assert registered == menus
