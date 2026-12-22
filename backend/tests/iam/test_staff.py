"""S2-AC-03~06、14：角色权限点、停用、最后一名店长、邀请码。"""

import pytest

from app.core.auth import ADMIN
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict
from app.core.permissions import ALL_CODES
from app.iam import service
from app.iam.schemas import InviteIn, RoleUpdate, StaffUpdate
from app.iam.service.auth import issue_session
from tests.iam.helpers import SYSTEM, login, make_staff, principal
from tests.perms import STAFF_DEFAULT_CODES


async def test_preset_permissions():
    _, staff = await make_staff("s1")
    _, manager = await make_staff("m1", "manager")
    assert staff.permissions == STAFF_DEFAULT_CODES
    assert "ses.checkout.debt" not in staff.permissions
    assert manager.permissions == ALL_CODES


async def test_manager_grants_permission_effective_immediately():
    who, staff = await make_staff("s1")
    _, manager = await make_staff("m1", "manager")
    async with UnitOfWork() as s:
        role = next(r for r in await service.list_roles(s) if r.code == "staff")
        await service.update_role(
            s,
            role.id,
            RoleUpdate(
                name=role.name,
                permissions=[*role.permissions, "ses.checkout.debt"],
                version=role.version,
            ),
            actor=manager,
        )
    refreshed = await principal(who.token)
    assert refreshed is not None and refreshed.has("ses.checkout.debt")
    async with UnitOfWork() as s:  # 旧版本号再提交 → 冲突
        with pytest.raises(Conflict):
            await service.update_role(
                s,
                role.id,
                RoleUpdate(name="x", permissions=[], version=role.version),
                actor=manager,
            )


async def test_disable_staff_revokes_admin_but_keeps_customer():
    who, staff = await make_staff("s1")
    _, manager = await make_staff("m1", "manager")
    async with UnitOfWork() as s:
        admin_token, _ = await issue_session(s, who.user.id, ADMIN)
    async with UnitOfWork() as s:
        current = next(x for x in await service.list_staff(s) if x.id == staff.staff_id)
        await service.update_staff(
            s,
            current.id,
            StaffUpdate(
                role_id=current.role_id,
                display_name=current.display_name,
                status="DISABLED",
                version=current.version,
            ),
            actor=manager,
        )
    assert await principal(admin_token) is None  # 后台会话 401
    app = await principal(who.token)
    assert app is not None and not app.is_staff and not app.permissions  # 小程序：员工功能 403


async def test_last_manager_protected():
    _, manager = await make_staff("m1", "manager")
    async with UnitOfWork() as s:
        me = (await service.list_staff(s))[0]
        roles = await service.ensure_preset_roles(s)
        with pytest.raises(AppError) as exc:
            await service.update_staff(
                s,
                me.id,
                StaffUpdate(
                    role_id=roles["staff"], display_name="x", status="ACTIVE", version=me.version
                ),
                actor=manager,
            )
    assert exc.value.code == "IAM_LAST_MANAGER"


async def test_invite_single_use():
    _, manager = await make_staff("m1", "manager")
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)
        invite = await service.create_invite(s, InviteIn(role_id=roles["staff"]), actor=manager)
    first, second = await login("new1"), await login("new2")
    p1, p2 = await principal(first.token), await principal(second.token)
    async with UnitOfWork() as s:
        bound = await service.accept_invite(s, invite.text, None, actor=p1)
    assert bound.role_name == "店员"
    with pytest.raises(Conflict) as exc:
        async with UnitOfWork() as s:
            await service.accept_invite(s, invite.text, None, actor=p2)
    assert exc.value.code == "IAM_INVITE_USED"
    refreshed = await principal(first.token)
    assert refreshed is not None and refreshed.is_staff


async def test_add_by_code_and_duplicate():
    who = await login("x")
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)
    from app.iam.schemas import StaffAddIn

    data = StaffAddIn(user_code=who.user.code, role_id=roles["staff"])
    async with UnitOfWork() as s:
        await service.add_staff_by_code(s, data, actor=SYSTEM)
    with pytest.raises(Conflict):
        async with UnitOfWork() as s:
            await service.add_staff_by_code(s, data, actor=SYSTEM)
