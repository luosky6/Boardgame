"""员工、角色、权限点、邀请码（IAM-06，permissions.md §1、§5）。"""

import uuid
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import ADMIN, Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.permissions import ALL_CODES
from app.core.store import current_store_id
from app.core.tokens import hash_token, new_token
from app.iam.models import (
    ACTIVE,
    DISABLED,
    ROLE_MANAGER,
    ROLE_STAFF,
    AdminPassword,
    AppUser,
    Role,
    RolePermission,
    Staff,
    StaffInvite,
)
from app.iam.schemas import (
    InviteIn,
    InviteOut,
    RoleIn,
    RoleOut,
    RoleUpdate,
    StaffAddIn,
    StaffOut,
    StaffUpdate,
    UserBrief,
)
from app.iam.service.auth import revoke_sessions
from app.iam.service.permissions import (
    assignable_codes,
    check_codes,
    is_manager,
    require_manager,
    staff_default_codes,
)
from app.iam.service.profile import require_user
from app.plt.service import audit, events

INVITE_PREFIX = "bg:invite:"
PRESET_ROLES = ((ROLE_MANAGER, "店长"), (ROLE_STAFF, "店员"))


# ---------- 角色 ----------


# ---------- 防止升权（2026-12-14 审核 §6 第 1 条，permissions.md §5） ----------


async def _check_assignable(session: AsyncSession, role: Role, actor: Principal) -> None:
    """非店长只能分配不超过自己权限的角色，不能分配店长角色。"""
    if is_manager(actor):
        return
    if role.code == ROLE_MANAGER:
        raise Forbidden("IAM_MANAGER_ONLY", "只有店长可以分配店长角色")
    extra = set((await _role_out(session, role)).permissions) - actor.permissions
    if extra:
        raise Forbidden(
            "IAM_ROLE_EXCEEDS_OWN",
            "不能分配比自己权限更多的角色",
            details={"extra": sorted(extra)},
        )


async def check_password_resettable(
    session: AsyncSession, staff_id: uuid.UUID, actor: Principal
) -> None:
    """重置员工密码前调用：不能重置自己的（走改密码）；非店长不能重置店长的。"""
    staff = await session.get(Staff, staff_id)
    if staff is None or staff.store_id != current_store_id():
        raise NotFound("IAM_STAFF_NOT_FOUND", "员工不存在")
    if actor.staff_id is not None and staff.id == actor.staff_id:
        raise Forbidden("IAM_SELF_FORBIDDEN", "不能在这里重置自己的密码，请用修改密码")
    if (await _load_role(session, staff.role_id)).code == ROLE_MANAGER:
        require_manager(actor, "重置店长的密码")


async def _role_out(session: AsyncSession, role: Role) -> RoleOut:
    if role.code == ROLE_MANAGER:
        perms = sorted(ALL_CODES)
    else:
        perms = sorted(
            await session.scalars(
                select(RolePermission.permission_code).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_code.in_(await assignable_codes(session)),
                )
            )
        )
    return RoleOut(
        id=role.id,
        code=role.code,
        name=role.name,
        is_preset=role.is_preset,
        version=role.version,
        permissions=perms,
    )


async def _set_permissions(session: AsyncSession, role_id: uuid.UUID, codes: set[str]) -> None:
    # 停用的、当前版本不认识的编码不在界面上，保留原记录（S28b spec §7）
    await session.execute(
        delete(RolePermission).where(
            RolePermission.role_id == role_id,
            RolePermission.permission_code.in_(await assignable_codes(session)),
        )
    )
    session.add_all(RolePermission(role_id=role_id, permission_code=c) for c in sorted(codes))
    await session.flush()


async def ensure_preset_roles(session: AsyncSession) -> dict[str, uuid.UUID]:
    """种子数据用：创建预设角色（店员按 permissions.md 的默认值）。返回 code → id。"""
    store_id = current_store_id()
    ids: dict[str, uuid.UUID] = {}
    for code, name in PRESET_ROLES:
        role = (
            await session.execute(select(Role).where(Role.store_id == store_id, Role.code == code))
        ).scalar_one_or_none()
        if role is None:
            role = Role(id=new_id(), store_id=store_id, code=code, name=name, is_preset=True)
            session.add(role)
            await session.flush()
            if code == ROLE_STAFF:
                await _set_permissions(session, role.id, await staff_default_codes(session))
        ids[code] = role.id
    return ids


async def list_roles(session: AsyncSession) -> list[RoleOut]:
    roles = await session.scalars(
        select(Role)
        .where(Role.store_id == current_store_id())
        .order_by(Role.is_preset.desc(), Role.code)
    )
    return [await _role_out(session, r) for r in roles]


async def _load_role(session: AsyncSession, role_id: uuid.UUID, *, lock: bool = False) -> Role:
    role = await session.get(Role, role_id, with_for_update=lock)
    if role is None or role.store_id != current_store_id():
        raise NotFound("IAM_ROLE_NOT_FOUND", "角色不存在")
    return role


async def create_role(session: AsyncSession, data: RoleIn, *, actor: Principal) -> RoleOut:
    require_manager(actor, "新建角色")
    codes = await check_codes(session, data.permissions)
    exists = (
        await session.execute(
            select(Role.id).where(Role.store_id == current_store_id(), Role.code == data.code)
        )
    ).first()
    if exists:
        raise Conflict("IAM_ROLE_DUPLICATE", f"角色编号 {data.code} 已存在")
    role = Role(id=new_id(), store_id=current_store_id(), code=data.code, name=data.name)
    session.add(role)
    await session.flush()
    await _set_permissions(session, role.id, codes)
    out = await _role_out(session, role)
    await audit.record(
        session,
        actor=actor,
        action="iam.role.create",
        target_type="role",
        target_id=role.id,
        after=out.model_dump(mode="json"),
    )
    return out


async def update_role(
    session: AsyncSession, role_id: uuid.UUID, data: RoleUpdate, *, actor: Principal
) -> RoleOut:
    require_manager(actor, "修改角色")
    role = await _load_role(session, role_id, lock=True)
    if role.version != data.version:
        raise Conflict("IAM_VERSION_CONFLICT", "角色已被他人修改，请刷新后重试")
    if role.code == ROLE_MANAGER and set(data.permissions) != set(ALL_CODES):
        raise AppError("IAM_MANAGER_ROLE_FIXED", "店长角色固定拥有全部权限，不能修改")
    codes = await check_codes(session, data.permissions)
    before = (await _role_out(session, role)).model_dump(mode="json")
    role.name = data.name
    role.version += 1
    if role.code != ROLE_MANAGER:
        await _set_permissions(session, role.id, codes)
    await session.flush()
    out = await _role_out(session, role)
    await audit.record(
        session,
        actor=actor,
        action="iam.role.update",
        target_type="role",
        target_id=role.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


# ---------- 员工 ----------


async def _staff_out(session: AsyncSession, staff: Staff) -> StaffOut:
    user = await session.get(AppUser, staff.user_id)
    role = await session.get(Role, staff.role_id)
    assert user is not None and role is not None
    username = (
        await session.execute(
            select(AdminPassword.username).where(AdminPassword.user_id == staff.user_id)
        )
    ).scalar_one_or_none()
    return StaffOut(
        id=staff.id,
        user=UserBrief.model_validate(user),
        display_name=staff.display_name,
        role_id=role.id,
        role_name=role.name,
        status=staff.status,  # type: ignore[arg-type]
        version=staff.version,
        username=username,
    )


async def list_staff(session: AsyncSession) -> list[StaffOut]:
    rows = await session.scalars(
        select(Staff).where(Staff.store_id == current_store_id()).order_by(Staff.created_at)
    )
    return [await _staff_out(session, s) for s in rows]


async def _active_managers(session: AsyncSession) -> int:
    return (
        await session.execute(
            select(func.count())
            .select_from(Staff)
            .join(Role, Role.id == Staff.role_id)
            .where(
                Staff.store_id == current_store_id(),
                Staff.status == ACTIVE,
                Role.code == ROLE_MANAGER,
            )
        )
    ).scalar_one()


async def _bind(
    session: AsyncSession,
    user: AppUser,
    role: Role,
    display_name: str | None,
    *,
    actor: Principal,
    action: str,
) -> StaffOut:
    """把用户设为员工；已有（停用的）员工记录则恢复并更新角色。"""
    if user.status != ACTIVE:
        raise AppError("IAM_USER_NOT_ACTIVE", "该用户不可用")
    await require_user(session, user.id)  # 和注销互斥（S39）
    staff = (
        await session.execute(
            select(Staff)
            .where(Staff.store_id == current_store_id(), Staff.user_id == user.id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    name = display_name or user.nickname or user.code
    if staff is not None and staff.status == ACTIVE:
        raise Conflict("IAM_STAFF_EXISTS", "该用户已经是员工")
    if staff is None:
        staff = Staff(
            id=new_id(),
            store_id=current_store_id(),
            user_id=user.id,
            display_name=name,
            role_id=role.id,
        )
        session.add(staff)
    else:
        staff.status, staff.role_id, staff.display_name = ACTIVE, role.id, name
        staff.version += 1
    await session.flush()
    out = await _staff_out(session, staff)
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type="staff",
        target_id=staff.id,
        after={"role": role.code, "status": ACTIVE},
    )
    await events.publish(
        session,
        "STAFF_BOUND",
        {"staff_id": str(staff.id), "user_id": str(user.id), "role_id": str(role.id)},
        entity_refs={"staff_id": str(staff.id), "user_id": str(user.id)},
        entity_key=f"staff:{staff.id}",
        actor=actor,
    )
    return out


async def add_staff_by_code(
    session: AsyncSession, data: StaffAddIn, *, actor: Principal
) -> StaffOut:
    user = (
        await session.execute(select(AppUser).where(AppUser.code == data.user_code))
    ).scalar_one_or_none()
    if user is None:
        raise NotFound("IAM_USER_NOT_FOUND", f"找不到用户 {data.user_code}，请让对方先登录小程序")
    role = await _load_role(session, data.role_id)
    await _check_assignable(session, role, actor)
    return await _bind(session, user, role, data.display_name, actor=actor, action="iam.staff.add")


async def update_staff(
    session: AsyncSession, staff_id: uuid.UUID, data: StaffUpdate, *, actor: Principal
) -> StaffOut:
    staff = await session.get(Staff, staff_id, with_for_update=True)
    if staff is None or staff.store_id != current_store_id():
        raise NotFound("IAM_STAFF_NOT_FOUND", "员工不存在")
    if staff.version != data.version:
        raise Conflict("IAM_VERSION_CONFLICT", "员工信息已被他人修改，请刷新后重试")
    if data.status == ACTIVE and staff.status != ACTIVE:
        await require_user(session, staff.user_id)  # 停用期间注销的不能恢复（S39）
    old_role = await _load_role(session, staff.role_id)
    new_role = await _load_role(session, data.role_id)
    is_self = actor.staff_id is not None and staff.id == actor.staff_id
    if old_role.code == ROLE_MANAGER and not is_self:
        require_manager(actor, "修改店长")
    if new_role.id != old_role.id:
        await _check_assignable(session, new_role, actor)
    was_manager = staff.status == ACTIVE and old_role.code == ROLE_MANAGER
    stays_manager = data.status == ACTIVE and new_role.code == ROLE_MANAGER
    if was_manager and not stays_manager:
        # 锁住全部店长记录后再数，防止两个店长同时互相撤销
        await session.execute(
            select(Staff.id).where(Staff.store_id == current_store_id()).with_for_update()
        )
        if await _active_managers(session) <= 1:
            raise AppError("IAM_LAST_MANAGER", "至少要保留一名在职店长")
    if is_self and (new_role.id != old_role.id or data.status != staff.status):
        raise Forbidden("IAM_SELF_FORBIDDEN", "不能修改自己的角色或状态，请让其他店长操作")
    before = {"role": old_role.code, "status": staff.status, "display_name": staff.display_name}
    staff.role_id, staff.display_name, staff.status = new_role.id, data.display_name, data.status
    staff.version += 1
    await session.flush()
    if data.status == DISABLED and before["status"] == ACTIVE:
        await revoke_sessions(session, staff.user_id, ADMIN)
        await events.publish(
            session,
            "STAFF_DISABLED",
            {"staff_id": str(staff.id), "user_id": str(staff.user_id)},
            entity_refs={"staff_id": str(staff.id)},
            entity_key=f"staff:{staff.id}",
            actor=actor,
        )
    await audit.record(
        session,
        actor=actor,
        action="iam.staff.update",
        target_type="staff",
        target_id=staff.id,
        before=before,
        after={"role": new_role.code, "status": staff.status, "display_name": staff.display_name},
    )
    return await _staff_out(session, staff)


# ---------- 邀请码 ----------


async def create_invite(session: AsyncSession, data: InviteIn, *, actor: Principal) -> InviteOut:
    role = await _load_role(session, data.role_id)
    await _check_assignable(session, role, actor)
    code = new_token(18)
    now = clock.now()
    expires_at = now + timedelta(hours=data.valid_hours)
    session.add(
        StaffInvite(
            id=new_id(),
            store_id=current_store_id(),
            code_hash=hash_token(code),
            role_id=role.id,
            created_by=actor.actor_id,
            created_at=now,
            expires_at=expires_at,
        )
    )
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iam.invite.create",
        target_type="role",
        target_id=role.id,
        after={"role": role.code, "expires_at": expires_at.isoformat()},
    )
    return InviteOut(text=INVITE_PREFIX + code, role_name=role.name, expires_at=expires_at)


async def accept_invite(
    session: AsyncSession, text: str, display_name: str | None, *, actor: Principal
) -> StaffOut:
    """店员扫码后确认绑定。邀请码只能用一次，过期失效。"""
    if not text.startswith(INVITE_PREFIX) or actor.user_id is None:
        raise AppError("IAM_INVITE_INVALID", "邀请码无效")
    invite = (
        await session.execute(
            select(StaffInvite)
            .where(StaffInvite.code_hash == hash_token(text.removeprefix(INVITE_PREFIX)))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if invite is None or invite.store_id != current_store_id():
        raise AppError("IAM_INVITE_INVALID", "邀请码无效")
    if invite.used_at is not None:
        raise Conflict("IAM_INVITE_USED", "邀请码已被使用")
    if invite.expires_at <= clock.now():
        raise AppError("IAM_INVITE_EXPIRED", "邀请码已过期，请让店长重新生成")
    user = await session.get(AppUser, actor.user_id)
    role = await _load_role(session, invite.role_id)
    assert user is not None
    out = await _bind(session, user, role, display_name, actor=actor, action="iam.invite.accept")
    invite.used_at, invite.used_by_user_id = clock.now(), user.id
    await session.flush()
    return out


async def seed_demo_account(
    session: AsyncSession, mock_name: str, nickname: str, role_code: str | None
) -> bool:
    """种子数据用（仅开发 / 测试）：建一个模拟微信用户，可选设为员工。返回是否新建了员工记录。"""
    from app.iam.adapters.wechat import MockWechatAuth
    from app.iam.service.auth import find_or_create_user

    info = await MockWechatAuth().exchange_code(f"mock:{mock_name}")
    user = await find_or_create_user(session, info.openid, info.unionid)
    if user.nickname is None:
        user.nickname = nickname
    if role_code is None:
        return False
    exists = (
        await session.execute(
            select(Staff.id).where(Staff.store_id == current_store_id(), Staff.user_id == user.id)
        )
    ).first()
    if exists:
        return False
    roles = await ensure_preset_roles(session)
    role = await _load_role(session, roles[role_code])
    system = Principal(actor_type="SYSTEM", actor_id="seed")
    await _bind(session, user, role, nickname, actor=system, action="iam.staff.seed")
    return True


async def staff_names(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """给其他模块用：员工显示名（没填用"店员"）。"""
    if not ids:
        return {}
    rows = await session.scalars(select(Staff).where(Staff.id.in_(ids)))
    return {s.id: s.display_name or "店员" for s in rows}


async def bind_bootstrap_manager(session: AsyncSession, user: AppUser, display_name: str) -> None:
    """内置管理员（S11 spec §9.1）：把系统建的用户设为店长。"""
    roles = await ensure_preset_roles(session)
    role = await _load_role(session, roles[ROLE_MANAGER])
    system = Principal(actor_type="SYSTEM", actor_id="bootstrap")
    await _bind(session, user, role, display_name, actor=system, action="iam.staff.bootstrap")


async def bind_account_staff(
    session: AsyncSession,
    user: AppUser,
    role_id: uuid.UUID,
    display_name: str,
    *,
    actor: Principal,
) -> StaffOut:
    """店长添加的账号密码账号（S11 spec §9.4）：把新建的用户设为指定角色的员工。"""
    role = await _load_role(session, role_id)
    await _check_assignable(session, role, actor)
    return await _bind(session, user, role, display_name, actor=actor, action="iam.staff.add")


async def staff_user_id(session: AsyncSession, staff_id: uuid.UUID) -> uuid.UUID:
    staff = await session.get(Staff, staff_id)
    if staff is None or staff.store_id != current_store_id():
        raise NotFound("IAM_STAFF_NOT_FOUND", "员工不存在")
    return staff.user_id
