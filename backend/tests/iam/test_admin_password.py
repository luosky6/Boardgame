"""内置管理员与后台账号密码登录（S11-AC-07、S11-AC-08、S11-AC-09，S11 spec §9.1）。"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.iam.models import AdminPassword, Role, Staff
from app.iam.service import admin_password
from app.plt.models import AuditLog
from tests.iam.helpers import principal
from tests.plt.helpers import client

INITIAL = "123456"
NEW = "store-pass-2026"


async def _ensure() -> bool:
    async with UnitOfWork() as s:
        return await admin_password.ensure_builtin_admin(s)


async def _account() -> AdminPassword:
    async with UnitOfWork() as s:
        return (await s.execute(select(AdminPassword))).scalar_one()


async def test_builtin_admin_created_once_and_is_manager():
    """S11-AC-07：首次启动建内置管理员（店长）；并发、重复启动只有一个；改过的密码不被覆盖。"""
    results = await asyncio.gather(_ensure(), _ensure(), _ensure())
    assert sorted(results) == [False, False, True]
    acct = await _account()
    assert acct.username == "admin" and acct.must_change
    assert admin_password.verify_password(INITIAL, acct.password_hash)
    assert INITIAL not in acct.password_hash  # 只存哈希
    async with UnitOfWork() as s:
        staff, role = (
            await s.execute(
                select(Staff, Role)
                .join(Role, Role.id == Staff.role_id)
                .where(Staff.user_id == acct.user_id)
            )
        ).one()
        assert staff.status == "ACTIVE" and role.code == "manager"

    await admin_password.change("admin", INITIAL, NEW)
    assert await _ensure() is False
    assert admin_password.verify_password(NEW, (await _account()).password_hash)


async def test_first_login_requires_password_change():
    """S11-AC-08：初始密码登录不发令牌；新密码不合规被拒；改完发令牌；旧密码失效。"""
    await _ensure()
    first = await admin_password.login("admin", INITIAL)
    assert first.must_change and first.login is None

    for weak in ("short", "admin", "ADMIN", INITIAL):
        with pytest.raises(AppError) as e:
            await admin_password.change("admin", INITIAL, weak)
        assert e.value.code == "IAM_PASSWORD_WEAK"

    changed = await admin_password.change("admin", INITIAL, NEW)
    assert not changed.must_change and changed.login is not None
    p = await principal(changed.login.token)
    assert p is not None and p.session_kind == "ADMIN" and p.is_staff

    again = await admin_password.login(" Admin ", NEW)  # 账号名不区分大小写、忽略首尾空格
    assert again.login is not None
    with pytest.raises(AppError) as e:
        await admin_password.login("admin", INITIAL)
    assert e.value.code == "IAM_PASSWORD_INVALID" and e.value.status_code == 401

    async with UnitOfWork() as s:
        actions = set(await s.scalars(select(AuditLog.action)))
    assert {"iam.admin.bootstrap", "iam.admin.password_change", "iam.admin.login"} <= actions


async def test_lockout_disable_and_reset():
    """S11-AC-09：连续输错 5 次锁定 15 分钟；员工停用后不能登录；重置命令恢复初始密码。"""
    t0 = datetime(2026, 12, 7, 2, 0, tzinfo=UTC)
    frozen = clock.FrozenClock(t0)
    clock.set_clock(frozen)
    await _ensure()
    await admin_password.change("admin", INITIAL, NEW)

    for _ in range(5):
        with pytest.raises(AppError) as e:
            await admin_password.login("admin", "wrong-password")
        assert e.value.code == "IAM_PASSWORD_INVALID"
    with pytest.raises(AppError) as e:
        await admin_password.login("admin", NEW)  # 锁定期间正确密码也拒绝
    assert e.value.code == "IAM_PASSWORD_LOCKED" and e.value.status_code == 429

    frozen.advance(timedelta(minutes=15, seconds=1))
    assert (await admin_password.login("admin", NEW)).login is not None

    # 重置：恢复初始密码、要求改密码
    async with UnitOfWork() as s:
        assert await admin_password.reset(s)
    assert (await admin_password.login("admin", INITIAL)).must_change

    # 员工停用后不能登录
    await admin_password.change("admin", INITIAL, NEW)
    acct = await _account()
    async with UnitOfWork() as s:
        await s.execute(
            update(Staff).where(Staff.user_id == acct.user_id).values(status="DISABLED")
        )
    with pytest.raises(AppError) as e:
        await admin_password.login("admin", NEW)
    assert e.value.code == "CORE_STAFF_REQUIRED"


async def test_http_password_login():
    """S11-AC-08：HTTP 接口；错误时不泄露账号是否存在。"""
    await _ensure()
    async with client(None) as c:
        r = await c.post(
            "/api/v1/iam/admin-login/password", json={"username": "nobody", "password": "x"}
        )
        assert r.status_code == 401 and r.json()["code"] == "IAM_PASSWORD_INVALID"
        r = await c.post(
            "/api/v1/iam/admin-login/password", json={"username": "admin", "password": INITIAL}
        )
        assert r.status_code == 200 and r.json() == {"must_change": True, "login": None}
        r = await c.post(
            "/api/v1/iam/admin-login/password/change",
            json={"username": "admin", "password": INITIAL, "new_password": NEW},
        )
        assert r.status_code == 200 and r.json()["login"]["staff"] is not None


async def _manager():
    from tests.iam.helpers import make_staff

    return await make_staff("boss", role="manager")


async def _roles():
    from app.iam import service

    async with UnitOfWork() as s:
        return await service.ensure_preset_roles(s)


async def test_manager_creates_account():
    """S11-AC-11：店长添加账号；按角色有权限；首次登录必须改密码；重复、格式、太短被拒。"""
    from app.iam.schemas import StaffAccountIn
    from tests.iam.helpers import make_staff

    _, boss = await _manager()
    roles = await _roles()
    data = StaffAccountIn(
        username=" Clerk.Wang ", display_name="小王", role_id=roles["staff"], password="temp-pass-1"
    )
    assert data.username == "clerk.wang"
    async with UnitOfWork() as s:
        out = await admin_password.create_account(s, data, actor=boss)
    assert out.username == "clerk.wang" and out.role_name == "店员"

    first = await admin_password.login("clerk.wang", "temp-pass-1")
    assert first.must_change and first.login is None
    done = await admin_password.change("clerk.wang", "temp-pass-1", "clerk-own-pass")
    assert done.login is not None and done.login.staff is not None
    assert done.login.staff.role_code == "staff"

    async with UnitOfWork() as s:
        with pytest.raises(AppError) as e:
            await admin_password.create_account(s, data, actor=boss)
    assert e.value.code == "IAM_USERNAME_TAKEN"
    await _ensure()  # 内置 admin 已存在时也不能占用 admin
    async with UnitOfWork() as s:
        with pytest.raises(AppError) as e:
            await admin_password.create_account(
                s, data.model_copy(update={"username": "admin"}), actor=boss
            )
    assert e.value.code == "IAM_USERNAME_TAKEN"
    async with UnitOfWork() as s:
        with pytest.raises(AppError) as e:
            await admin_password.create_account(
                s,
                data.model_copy(update={"username": "abcdefgh", "password": "abcdefgh"}),
                actor=boss,
            )
    assert e.value.code == "IAM_PASSWORD_WEAK"

    # 接口：格式不对 422；店员没有员工管理权限 403
    async with client(boss) as c:
        r = await c.post(
            "/api/v1/iam/staff-accounts",
            json={
                "username": "9bad",
                "display_name": "x",
                "role_id": str(roles["staff"]),
                "password": "long-enough",
            },
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 422
        r = await c.post(
            "/api/v1/iam/staff-accounts",
            json={
                "username": "short",
                "display_name": "x",
                "role_id": str(roles["staff"]),
                "password": "1234567",
            },
            headers={"Idempotency-Key": "k2"},
        )
        assert r.status_code == 400 and r.json()["code"] == "IAM_PASSWORD_WEAK"
        assert r.json()["details"] == {"limit": 8}
    _, clerk = await make_staff("clerk2")
    async with client(clerk) as c:
        r = await c.post(
            "/api/v1/iam/staff-accounts",
            json={
                "username": "other",
                "display_name": "x",
                "role_id": str(roles["staff"]),
                "password": "long-enough",
            },
            headers={"Idempotency-Key": "k3"},
        )
        assert r.status_code == 403

    async with UnitOfWork() as s:
        actions = set(await s.scalars(select(AuditLog.action)))
    assert "iam.admin.account_create" in actions


async def test_manager_resets_password():
    """S11-AC-12：重置后旧密码失效、临时密码只能进改密码、解除锁定；只能用于有账号密码的员工。"""
    from app.iam.schemas import StaffAccountIn
    from tests.iam.helpers import make_staff

    _, boss = await _manager()
    roles = await _roles()
    async with UnitOfWork() as s:
        out = await admin_password.create_account(
            s,
            StaffAccountIn(
                username="cashier",
                display_name="收银",
                role_id=roles["staff"],
                password="temp-pass-1",
            ),
            actor=boss,
        )
    logged_in = await admin_password.change("cashier", "temp-pass-1", "cashier-pass-1")
    assert logged_in.login is not None
    for _ in range(5):
        with pytest.raises(AppError):
            await admin_password.login("cashier", "nope-nope")

    async with client(boss) as c:
        r = await c.post(f"/api/v1/iam/staff/{out.id}/password", json={"password": "reset-pass-1"})
        assert r.status_code == 204
    assert await principal(logged_in.login.token) is None  # 重置后旧的后台登录失效
    with pytest.raises(AppError) as e:
        await admin_password.login("cashier", "cashier-pass-1")
    assert e.value.code == "IAM_PASSWORD_INVALID"
    again = await admin_password.login("cashier", "reset-pass-1")  # 已解除锁定
    assert again.must_change and again.login is None

    # 只扫码登录的员工没有账号密码
    _, wx = await make_staff("wx-clerk")
    async with client(boss) as c:
        r = await c.get("/api/v1/iam/staff")
        by_name = {x["display_name"]: x for x in r.json()}
        assert by_name["收银"]["username"] == "cashier"
        wx_staff = next(x for x in r.json() if x["username"] is None and x["role_name"] == "店员")
        r = await c.post(
            f"/api/v1/iam/staff/{wx_staff['id']}/password", json={"password": "reset-pass-1"}
        )
        assert r.status_code == 404 and r.json()["code"] == "IAM_ACCOUNT_NOT_FOUND"

    async with UnitOfWork() as s:
        actions = list(await s.scalars(select(AuditLog.action)))
    assert "iam.admin.password_reset" in actions
