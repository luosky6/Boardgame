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
