from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.iam import service
from app.iam.schemas import LoginOut, StaffAddIn


async def login(name: str) -> LoginOut:
    async with UnitOfWork() as s:
        return await service.login_wechat(s, f"mock:{name}")


async def principal(token: str) -> Principal | None:
    async with UnitOfWork() as s:
        return await service.resolve_token(s, token)


SYSTEM = Principal(actor_type="SYSTEM", actor_id="test")


async def make_staff(name: str, role: str = "staff") -> tuple[LoginOut, Principal]:
    """登录一个用户并设为员工，返回登录结果和（实时解析的）身份。"""
    who = await login(name)
    async with UnitOfWork() as s:
        roles = await service.ensure_preset_roles(s)
        await service.add_staff_by_code(
            s, StaffAddIn(user_code=who.user.code, role_id=roles[role]), actor=SYSTEM
        )
    p = await principal(who.token)
    assert p is not None
    return who, p
