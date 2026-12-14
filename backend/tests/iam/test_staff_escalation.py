"""防止升权（2026-12-14 审核 §6 第 1 条，permissions.md §5）。

有 iam.staff.manage 但不是店长的人：不能改角色、不能分配店长角色或比自己权限多的角色、
不能动店长、不能改自己的角色或状态、不能重置店长或自己的密码。
"""

import pytest

from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.core.permissions import STAFF_DEFAULT_CODES
from app.iam import service
from app.iam.schemas import InviteIn, RoleIn, RoleUpdate, StaffAccountIn, StaffAddIn, StaffUpdate
from app.iam.service import admin_password
from tests.iam.helpers import login, make_staff, principal


async def _setup():
    """店长 + 一个自定义角色 hr（店员默认权限 + 员工管理）的员工 + 一个带退款权限的角色 fin。"""
    _, boss = await make_staff("boss", "manager")
    who = await login("hr1")
    async with UnitOfWork() as s:
        hr = await service.create_role(
            s,
            RoleIn(code="hr", name="人事", permissions=[*STAFF_DEFAULT_CODES, "iam.staff.manage"]),
            actor=boss,
        )
        fin = await service.create_role(
            s, RoleIn(code="fin", name="财务", permissions=["txn.refund"]), actor=boss
        )
        await service.add_staff_by_code(
            s, StaffAddIn(user_code=who.user.code, role_id=hr.id), actor=boss
        )
    hr_staff = await principal(who.token)
    assert hr_staff is not None and hr_staff.has("iam.staff.manage")
    return boss, hr_staff, hr, fin


async def _code(fn) -> str:  # type: ignore[no-untyped-def]
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await fn(s)
    return exc.value.code


async def test_non_manager_cannot_edit_roles():
    _, hr_staff, hr, _ = await _setup()
    assert (
        await _code(
            lambda s: service.update_role(
                s,
                hr.id,
                RoleUpdate(
                    name="人事", permissions=[*hr.permissions, "txn.refund"], version=hr.version
                ),
                actor=hr_staff,
            )
        )
        == "IAM_MANAGER_ONLY"
    )
    assert (
        await _code(
            lambda s: service.create_role(
                s, RoleIn(code="xx", name="x", permissions=["txn.refund"]), actor=hr_staff
            )
        )
        == "IAM_MANAGER_ONLY"
    )


async def test_non_manager_cannot_assign_manager_or_bigger_role():
    _, hr_staff, _, fin = await _setup()
    other = await login("o1")
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)

    def add(role_id):  # type: ignore[no-untyped-def]
        return lambda s: service.add_staff_by_code(
            s, StaffAddIn(user_code=other.user.code, role_id=role_id), actor=hr_staff
        )

    assert await _code(add(roles["manager"])) == "IAM_MANAGER_ONLY"
    assert await _code(add(fin.id)) == "IAM_ROLE_EXCEEDS_OWN"

    def invite(role_id):  # type: ignore[no-untyped-def]
        return lambda s: service.create_invite(s, InviteIn(role_id=role_id), actor=hr_staff)

    assert await _code(invite(roles["manager"])) == "IAM_MANAGER_ONLY"
    assert await _code(invite(fin.id)) == "IAM_ROLE_EXCEEDS_OWN"
    account = StaffAccountIn(
        username="boss2", display_name="假店长", role_id=roles["manager"], password="Passw0rd!x"
    )
    assert (
        await _code(lambda s: admin_password.create_account(s, account, actor=hr_staff))
        == "IAM_MANAGER_ONLY"
    )
    # 权限不超过自己的角色（店员）可以分配
    async with UnitOfWork() as s:
        out = await service.add_staff_by_code(
            s, StaffAddIn(user_code=other.user.code, role_id=roles["staff"]), actor=hr_staff
        )
    assert out.role_name == "店员"


async def test_cannot_change_own_role_or_touch_manager():
    _, hr_staff, _, _ = await _setup()
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)
        staff = {x.role_name: x for x in await service.list_staff(s)}
    me, boss_row = staff["人事"], staff["店长"]
    assert (
        await _code(
            lambda s: service.update_staff(
                s,
                me.id,
                StaffUpdate(
                    role_id=roles["staff"], display_name="我", status="ACTIVE", version=me.version
                ),
                actor=hr_staff,
            )
        )
        == "IAM_SELF_FORBIDDEN"
    )
    assert (
        await _code(
            lambda s: service.update_staff(
                s,
                boss_row.id,
                StaffUpdate(
                    role_id=boss_row.role_id,
                    display_name=boss_row.display_name,
                    status="DISABLED",
                    version=boss_row.version,
                ),
                actor=hr_staff,
            )
        )
        == "IAM_MANAGER_ONLY"
    )
    # 改自己的显示名可以
    async with UnitOfWork() as s:
        out = await service.update_staff(
            s,
            me.id,
            StaffUpdate(
                role_id=me.role_id, display_name="新名字", status="ACTIVE", version=me.version
            ),
            actor=hr_staff,
        )
    assert out.display_name == "新名字"


async def test_password_reset_guards():
    boss, hr_staff, _, _ = await _setup()
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)
        boss2 = await admin_password.create_account(
            s,
            StaffAccountIn(
                username="boss2",
                display_name="二店长",
                role_id=roles["manager"],
                password="Passw0rd!x",
            ),
            actor=boss,
        )
    assert (
        await _code(
            lambda s: admin_password.set_temporary_password(
                s, boss2.id, "Passw0rd!y", actor=hr_staff
            )
        )
        == "IAM_MANAGER_ONLY"
    )
    assert hr_staff.staff_id is not None
    assert (
        await _code(
            lambda s: admin_password.set_temporary_password(
                s, hr_staff.staff_id, "Passw0rd!y", actor=hr_staff
            )
        )
        == "IAM_SELF_FORBIDDEN"
    )
    # 店长可以重置另一位店长的密码
    async with UnitOfWork() as s:
        await admin_password.set_temporary_password(s, boss2.id, "Passw0rd!y", actor=boss)
