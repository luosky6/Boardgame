"""S2 接口层：权限覆盖检查，以及通过 HTTP 走一遍关键流程（S2-AC-03、04、08、09、10）。"""

import uuid

from fastapi.routing import APIRoute

from app.core.auth import get_principal
from app.core.db import UnitOfWork
from app.core.store import current_store_id
from app.iam import service as iam
from app.iam.schemas import StaffAddIn
from app.main import create_app
from app.str import service as str_service
from tests.iam.helpers import SYSTEM
from tests.plt.helpers import client
from tests.str.helpers import HOURS

# 不需要登录的接口
PUBLIC = {
    "POST /api/v1/iam/auth/wechat-login",
    "POST /api/v1/iam/admin-login/tickets",
    "POST /api/v1/iam/admin-login/tickets/{ticket_id}/poll",
    "GET /api/v1/str/store",
    "GET /api/v1/str/tags/{token}",
    "GET /api/v1/gam/titles",
    "GET /api/v1/gam/titles/{title_id}",
    "GET /api/v1/gam/vocabulary",
    "GET /api/v1/gam/tags/{token}",
    "GET /api/v1/ses/tables/{token}",
    "POST /api/v1/txn/callbacks/wechat",
}
# 只要登录、操作对象是本人的接口
SELF = {
    "POST /api/v1/iam/auth/logout",
    "GET /api/v1/iam/auth/session",
    "GET /api/v1/iam/me",
    "PATCH /api/v1/iam/me",
    "POST /api/v1/iam/me/phone",
    "POST /api/v1/iam/me/identity-code",
    "POST /api/v1/iam/me/deletion",
    "POST /api/v1/iam/staff-invites/accept",
    "GET /api/v1/plt/ping",
    "POST /api/v1/ses/tables/{token}/bind",
    "GET /api/v1/ses/me/current",
    "GET /api/v1/txn/me/debts",
    "GET /api/v1/txn/pay/{pay_code}",
    "POST /api/v1/txn/pay/{pay_code}/wechat",
    "GET /api/v1/txn/payments/{payment_id}",
    "POST /api/v1/txn/pay/{pay_code}/wallet",
    "POST /api/v1/txn/membership-orders",
    "POST /api/v1/txn/topup-orders",
    "GET /api/v1/mbr/products",
    "GET /api/v1/mbr/wallet-settings",
    "GET /api/v1/mbr/me",
    "GET /api/v1/mbr/me/ledger",
}


def _calls(dependant) -> list:  # type: ignore[no-untyped-def]
    out = []
    for d in dependant.dependencies:
        out.append(d.call)
        out.extend(_calls(d))
    return out


def test_every_route_declares_access():
    """每个业务接口要么在公开 / 本人清单里，要么声明了员工或权限点依赖。"""
    app = create_app()
    problems = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api/"):
            continue
        for method in route.methods:
            name = f"{method} {route.path}"
            calls = _calls(route.dependant)
            guarded = any(
                getattr(c, "permission_code", None) or getattr(c, "required_staff", False)
                for c in calls
            )
            if name in PUBLIC:
                if get_principal in calls:
                    problems.append(f"{name} 标为公开却要求登录")
            elif name in SELF:
                if get_principal not in calls:
                    problems.append(f"{name} 没有要求登录")
            elif not guarded:
                problems.append(f"{name} 没有声明员工或权限点")
    assert problems == []


async def _setup():
    async with UnitOfWork() as s:
        await str_service.ensure_store(
            s, store_id=current_store_id(), code="S001", name="测试店", business_hours=HOURS
        )
        roles = await iam.ensure_preset_roles(s)
    return roles


async def _login(c, name: str) -> dict:
    r = await c.post("/api/v1/iam/auth/wechat-login", json={"code": f"mock:{name}"})
    assert r.status_code == 200, r.text
    return r.json()


def _auth(login: dict, key: str | None = None) -> dict:
    h = {"Authorization": f"Bearer {login['token']}"}
    if key:
        h["Idempotency-Key"] = key
    return h


async def test_staff_and_manager_flow_over_http():
    roles = await _setup()
    async with client(principal=None) as c:
        boss = await _login(c, "boss")
        clerk = await _login(c, "clerk")
        guest = await _login(c, "guest")
        async with UnitOfWork() as s:
            for who, role in ((boss, "manager"), (clerk, "staff")):
                await iam.add_staff_by_code(
                    s, StaffAddIn(user_code=who["user"]["code"], role_id=roles[role]), actor=SYSTEM
                )

        # 店长建桌型和桌位
        r = await c.post(
            "/api/v1/str/table-types",
            json={"code": "STD", "name": "标准桌"},
            headers=_auth(boss, "k1"),
        )
        assert r.status_code == 201, r.text
        tt = r.json()
        # 店员没有 str.layout.manage
        r = await c.post(
            "/api/v1/str/tables",
            json={"code": "T001", "capacity": 4, "table_type_id": tt["id"]},
            headers=_auth(clerk, "k2"),
        )
        assert r.status_code == 403 and r.json()["code"] == "CORE_PERMISSION_DENIED"
        r = await c.post(
            "/api/v1/str/tables",
            json={"code": "T001", "capacity": 4, "table_type_id": tt["id"]},
            headers=_auth(boss, "k3"),
        )
        assert r.status_code == 201
        table = r.json()

        # 停用需要原因（S2-AC-04）
        body = {"service_status": "MAINTENANCE", "version": table["version"]}
        r = await c.post(
            f"/api/v1/str/tables/{table['id']}/service", json=body, headers=_auth(clerk, "k4")
        )
        assert r.status_code == 422
        r = await c.post(
            f"/api/v1/str/tables/{table['id']}/service",
            json={**body, "reason": "桌面破损"},
            headers=_auth(clerk, "k5"),
        )
        assert r.status_code == 200 and r.json()["service_status"] == "MAINTENANCE"
        # 顾客看不到员工接口
        assert (await c.get("/api/v1/str/tables", headers=_auth(guest))).status_code == 403

        # 标签：发放、更换、旧标签 410（S2-AC-08）
        old = (
            await c.post(
                f"/api/v1/str/tables/{table['id']}/tags", json={"kind": "QR"}, headers=_auth(boss)
            )
        ).json()
        new = (
            await c.post(
                f"/api/v1/str/tables/{table['id']}/tags", json={"kind": "QR"}, headers=_auth(boss)
            )
        ).json()
        assert (await c.get(f"/api/v1/str/tags/{new['token']}")).json()["code"] == "T001"
        gone = await c.get(f"/api/v1/str/tags/{old['token']}")
        assert gone.status_code == 410 and "T001" not in gone.text

        # 身份码：顾客出示，店员识别（S2-AC-09）
        code = (await c.post("/api/v1/iam/me/identity-code", headers=_auth(guest))).json()
        r = await c.post(
            "/api/v1/iam/identity-codes/resolve", json={"text": code["text"]}, headers=_auth(clerk)
        )
        assert r.json()["code"] == guest["user"]["code"]
        r = await c.post(
            "/api/v1/iam/identity-codes/resolve", json={"text": code["text"]}, headers=_auth(guest)
        )
        assert r.status_code == 403

        # 审计查询（S2-AC-10）：店员没有权限，店长可以按对象查到停用记录
        assert (await c.get("/api/v1/plt/audit", headers=_auth(clerk))).status_code == 403
        r = await c.get(
            "/api/v1/plt/audit",
            params={
                "target_type": "table",
                "target_id": table["id"],
                "action_prefix": "str.table.service",
            },
            headers=_auth(boss),
        )
        entries = r.json()
        assert len(entries) == 1 and entries[0]["reason"] == "桌面破损"
        assert entries[0]["actor_id"] == clerk["user"]["id"]


async def test_session_info_and_idempotent_profile_update():
    await _setup()
    async with client(principal=None) as c:
        me = await _login(c, "pat")
        info = (await c.get("/api/v1/iam/auth/session", headers=_auth(me))).json()
        assert info["staff"] is None and "token" not in info
        key = str(uuid.uuid4())
        body = {"nickname": "阿帕", "show_in_companions": False, "version": me["user"]["version"]}
        first = await c.patch("/api/v1/iam/me", json=body, headers=_auth(me, key))
        replay = await c.patch("/api/v1/iam/me", json=body, headers=_auth(me, key))
        assert first.status_code == replay.status_code == 200
        assert first.json() == replay.json()
        r = await c.post("/api/v1/iam/auth/logout", headers=_auth(me))
        assert r.status_code == 204
        assert (await c.get("/api/v1/iam/me", headers=_auth(me))).status_code == 401
