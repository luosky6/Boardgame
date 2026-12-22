"""后台菜单（PLT-11，S28b，ADR 0015）：只决定显示什么，接口权限仍由 require_permission 校验。"""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.iam.models import Menu, MenuPermission
from app.iam.schemas import MenuOut, MenuUpdate, MyMenuOut
from app.iam.service.permissions import check_codes, require_manager
from app.plt.service import audit


async def _permissions(session: AsyncSession) -> dict[str, list[str]]:
    rows = await session.execute(
        select(MenuPermission.menu_code, MenuPermission.permission_code).order_by(
            MenuPermission.permission_code
        )
    )
    out: dict[str, list[str]] = {}
    for menu, permission in rows:
        out.setdefault(menu, []).append(permission)
    return out


def _out(m: Menu, permissions: list[str]) -> MenuOut:
    data = {c.key: getattr(m, c.key) for c in Menu.__table__.columns}
    return MenuOut(**data, permissions=permissions)


async def list_menus(session: AsyncSession, client: str | None = None) -> list[MenuOut]:
    query = select(Menu).order_by(Menu.client, Menu.sort, Menu.code)
    if client is not None:
        query = query.where(Menu.client == client)
    rows = list(await session.scalars(query))
    perms = await _permissions(session)
    return [_out(m, perms.get(m.code, [])) for m in rows]


async def my_menus(session: AsyncSession, client: str, principal: Principal) -> list[MyMenuOut]:
    """有权限看的菜单，按顺序。隐藏的也返回（visible 为假），前端据此认得直接打开的网址。"""
    return [
        MyMenuOut.model_validate(m)
        for m in await list_menus(session, client)
        if not m.permissions or any(principal.has(p) for p in m.permissions)
    ]


async def update_menu(
    session: AsyncSession, code: str, data: MenuUpdate, *, actor: Principal
) -> MenuOut:
    require_manager(actor, "修改菜单")
    row = await session.get(Menu, code, with_for_update=True)
    if row is None:
        raise NotFound("IAM_MENU_NOT_FOUND", "菜单不存在")
    if row.version != data.version:
        raise Conflict("IAM_VERSION_CONFLICT", "菜单已被他人修改，请刷新后重试")
    old = (await _permissions(session)).get(code, [])
    if row.locked and (not data.visible or set(data.permissions) != set(old)):
        raise AppError(
            "IAM_MENU_LOCKED", "这个菜单受保护，不能隐藏，也不能改所需权限点；否则没有入口改回来"
        )
    before = _out(row, old).model_dump(mode="json")
    if set(data.permissions) != set(old):
        codes = await check_codes(session, data.permissions)
        await session.execute(delete(MenuPermission).where(MenuPermission.menu_code == code))
        session.add_all(MenuPermission(menu_code=code, permission_code=c) for c in sorted(codes))
    for field, value in data.model_dump(exclude={"version", "permissions"}).items():
        setattr(row, field, value)
    row.version += 1
    await session.flush()
    out = _out(row, sorted(set(data.permissions)))
    await audit.record(
        session,
        actor=actor,
        action="iam.menu.update",
        target_type="menu",
        target_id=code,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out
