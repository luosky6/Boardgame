"""core 鉴权依赖：令牌解析器可插拔、员工与权限点校验（S2 T01）。"""

import httpx
from fastapi import FastAPI

from app.core.auth import (
    CurrentPrincipal,
    Principal,
    register_token_resolver,
    require_permission,
    require_staff,
)
from app.core.errors import install_error_handlers
from app.core.permissions import ALL_CODES, BY_CODE, STAFF_DEFAULT_CODES

PRINCIPALS = {"customer": Principal(actor_type="USER", actor_id="u1")}


def _app() -> FastAPI:
    import uuid

    staff = Principal(
        actor_type="USER",
        actor_id="u2",
        staff_id=uuid.uuid4(),
        permissions=frozenset({"ses.table.lock"}),
    )
    tokens = {"customer": PRINCIPALS["customer"], "staff": staff}

    async def resolver(_session, token):  # type: ignore[no-untyped-def]
        return tokens.get(token)

    register_token_resolver(resolver)
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/me")
    async def me(p: CurrentPrincipal) -> dict[str, str]:
        return {"actor": p.actor_id}

    @app.get("/staff-only", dependencies=[require_staff()])
    async def staff_only() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/lock", dependencies=[require_permission("ses.table.lock")])
    async def lock() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/debt", dependencies=[require_permission("ses.checkout.debt")])
    async def debt() -> dict[str, bool]:
        return {"ok": True}

    return app


async def _get(path: str, token: str | None) -> httpx.Response:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        return await c.get(path, headers=headers)


async def test_resolver_and_status_codes():
    try:
        assert (await _get("/me", None)).status_code == 401
        assert (await _get("/me", "bad")).json()["code"] == "CORE_AUTH_INVALID"
        assert (await _get("/me", "customer")).json() == {"actor": "u1"}
        r = await _get("/staff-only", "customer")
        assert r.status_code == 403
        assert r.json()["code"] == "CORE_STAFF_REQUIRED"
        assert (await _get("/staff-only", "staff")).status_code == 200
        assert (await _get("/lock", "staff")).status_code == 200
        denied = await _get("/debt", "staff")
        assert denied.status_code == 403
        assert denied.json()["details"] == {"permission": "ses.checkout.debt"}
    finally:
        register_token_resolver(None)


def test_unknown_permission_rejected():
    import pytest

    with pytest.raises(ValueError):
        require_permission("no.such.permission")


def test_permission_catalog_matches_doc_defaults():
    """权限矩阵中"只有店长"的权限点不能出现在店员默认里（permissions.md §3）。"""
    manager_only = {"ses.checkout.debt", "txn.refund", "txn.discount", "txn.waive"}
    assert manager_only <= ALL_CODES
    assert not manager_only & STAFF_DEFAULT_CODES
    assert BY_CODE["str.table.maintain"].requires_reason
