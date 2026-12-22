"""权限点资料（IAM-06、PLT-11，S28b，ADR 0015）：名称、分组、排序存表，编码清单在代码里。"""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.permissions import ALL_CODES
from app.iam.models import ROLE_MANAGER, Permission
from app.iam.schemas import PermissionOut, PermissionUpdate
from app.plt.service import audit

logger = logging.getLogger(__name__)


def is_manager(actor: Principal) -> bool:
    """店长，或系统（种子、内置管理员）。"""
    return actor.actor_type == "SYSTEM" or actor.role_code == ROLE_MANAGER


def require_manager(actor: Principal, what: str) -> None:
    if not is_manager(actor):
        raise Forbidden("IAM_MANAGER_ONLY", f"只有店长可以{what}")


async def assignable_codes(session: AsyncSession) -> set[str]:
    """能分配给角色的编码：表里启用，并且当前版本的程序认识。"""
    active = await session.scalars(select(Permission.code).where(Permission.active))
    return set(active) & ALL_CODES


async def check_codes(session: AsyncSession, codes: list[str]) -> set[str]:
    unknown = set(codes) - await assignable_codes(session)
    if unknown:
        raise AppError(
            "IAM_PERMISSION_UNKNOWN",
            "包含未定义或已停用的权限点",
            details={"unknown": sorted(unknown)},
        )
    return set(codes)


async def staff_default_codes(session: AsyncSession) -> set[str]:
    """预设"店员"角色默认有的权限点。"""
    rows = await session.scalars(
        select(Permission.code).where(Permission.staff_default, Permission.active)
    )
    return set(rows) & ALL_CODES


async def permission_label(session: AsyncSession, code: str) -> str | None:
    """给 core 的权限守卫用：拒绝时提示的中文名称。"""
    return await session.scalar(select(Permission.label).where(Permission.code == code))


async def verify_permission_catalog(session: AsyncSession) -> None:
    """启动核对：程序用到的编码在表里缺失或停用就拒绝启动；表里多出来的只警告。"""
    rows = (await session.execute(select(Permission.code, Permission.active))).all()
    missing = ALL_CODES - {code for code, active in rows if active}
    if missing:
        raise RuntimeError(
            f"权限点表 iam.permission 缺少或停用了程序用到的编码：{sorted(missing)}；"
            "请先执行数据库迁移"
        )
    extra = {code for code, active in rows if active} - ALL_CODES
    if extra:
        logger.warning("unknown permission codes in iam.permission: %s", sorted(extra))


def _out(p: Permission) -> PermissionOut:
    data = {c.key: getattr(p, c.key) for c in Permission.__table__.columns}
    return PermissionOut(**data, assignable=p.active and p.code in ALL_CODES)


async def list_permissions(session: AsyncSession) -> list[PermissionOut]:
    rows = await session.scalars(select(Permission).order_by(Permission.sort, Permission.code))
    return [_out(p) for p in rows]


async def update_permission(
    session: AsyncSession, code: str, data: PermissionUpdate, *, actor: Principal
) -> PermissionOut:
    require_manager(actor, "修改权限点")
    row = await session.get(Permission, code, with_for_update=True)
    if row is None:
        raise NotFound("IAM_PERMISSION_NOT_FOUND", "权限点不存在")
    if row.version != data.version:
        raise Conflict("IAM_VERSION_CONFLICT", "权限点已被他人修改，请刷新后重试")
    before = _out(row).model_dump(mode="json")
    for field, value in data.model_dump(exclude={"version"}).items():
        setattr(row, field, value)
    row.version += 1
    await session.flush()
    out = _out(row)
    await audit.record(
        session,
        actor=actor,
        action="iam.permission.update",
        target_type="permission",
        target_id=code,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out
