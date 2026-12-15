"""后台账号密码登录与内置管理员（S11 spec §9.1，open-questions 84 用户决定）。

- 启动时没有账号 admin 就建内置管理员 admin（店长），初始密码 ADMIN_INITIAL_PASSWORD；
- 用初始密码（或被重置后）登录不发令牌，必须先改密码；
- 连续输错 MAX_FAILURES 次锁定 LOCK_DURATION；
- 只存加盐 scrypt 哈希，日志和审计都不含密码。
"""

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import ADMIN, Principal
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.iam.domain import user_code
from app.iam.models import ACTIVE, USER_CODE_SEQ, AdminPassword, AppUser
from app.iam.schemas import LoginOut, PasswordLoginOut, StaffAccountIn, StaffOut
from app.iam.service.auth import issue_session, login_result, revoke_sessions
from app.iam.service.settings import get_settings as get_iam_settings
from app.iam.service.staff import (
    bind_account_staff,
    bind_bootstrap_manager,
    check_password_resettable,
    staff_user_id,
)
from app.plt.service import audit

BUILTIN_USERNAME = "admin"
BUILTIN_NAME = "管理员"
MAX_FAILURES = 5
LOCK_DURATION = timedelta(minutes=15)

# scrypt 参数：n=2^14、r=8、p=1，约 16 MB 内存
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, digest = stored.split("$")
        if algo != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


def _system() -> Principal:
    return Principal(actor_type="SYSTEM", actor_id="bootstrap")


async def ensure_builtin_admin(session: AsyncSession) -> bool:
    """没有账号 admin 时建内置管理员。返回是否新建。并发启动用 advisory lock 串行化。"""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended('iam.builtin_admin', 0))")
    )
    exists = await session.execute(
        select(AdminPassword.id).where(AdminPassword.username == BUILTIN_USERNAME)
    )
    if exists.first() is not None:
        return False
    n = (await session.execute(select(USER_CODE_SEQ.next_value()))).scalar_one()
    user = AppUser(id=new_id(), code=user_code(n), nickname=BUILTIN_NAME)
    session.add(user)
    await session.flush()
    await bind_bootstrap_manager(session, user, BUILTIN_NAME)
    session.add(
        AdminPassword(
            id=new_id(),
            user_id=user.id,
            username=BUILTIN_USERNAME,
            password_hash=hash_password(get_settings().admin_initial_password),
            must_change=True,
            updated_at=clock.now(),
        )
    )
    await session.flush()
    await audit.record(
        session,
        actor=_system(),
        action="iam.admin.bootstrap",
        target_type="user",
        target_id=user.id,
        after={"username": BUILTIN_USERNAME},
    )
    return True


def _invalid() -> AppError:
    return AppError("IAM_PASSWORD_INVALID", "账号或密码不正确", status_code=401)


async def _check(session: AsyncSession, username: str, password: str) -> AdminPassword:
    """校验账号密码，处理失败计数与锁定。失败时在本事务内记下计数后抛错（调用方需提交）。"""
    acct = (
        await session.execute(
            select(AdminPassword)
            .where(AdminPassword.username == username.strip().lower())
            .with_for_update()
        )
    ).scalar_one_or_none()
    if acct is None:
        raise _invalid()
    now = clock.now()
    if acct.locked_until is not None and acct.locked_until > now:
        raise AppError(
            "IAM_PASSWORD_LOCKED",
            "密码错误次数过多，请 15 分钟后再试",
            status_code=429,
            details={"locked_until": acct.locked_until.isoformat()},
        )
    if not verify_password(password, acct.password_hash):
        acct.failed_count += 1
        if acct.failed_count >= MAX_FAILURES:
            acct.failed_count, acct.locked_until = 0, now + LOCK_DURATION
            await audit.record(
                session,
                actor=_system(),
                action="iam.admin.password_locked",
                target_type="user",
                target_id=acct.user_id,
            )
        await session.flush()
        raise _WrongPassword
    acct.failed_count, acct.locked_until = 0, None
    return acct


class _WrongPassword(Exception):
    """密码错误：失败计数要先提交，再把错误交给调用方（见 _run）。"""


async def _issue(session: AsyncSession, acct: AdminPassword, how: str) -> LoginOut:
    user = await session.get(AppUser, acct.user_id)
    assert user is not None
    if user.status != ACTIVE:
        raise Forbidden("IAM_USER_DISABLED", "账户已停用")
    token, expires_at = await issue_session(session, user.id, ADMIN)
    login = await login_result(session, user, token, expires_at)
    if login.staff is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有在职员工可以登录后台")
    await audit.record(
        session,
        actor=Principal(actor_type="USER", actor_id=str(user.id), user_id=user.id),
        action="iam.admin.login",
        target_type="user",
        target_id=user.id,
        after={"method": how},
    )
    return login


async def _login(session: AsyncSession, username: str, password: str) -> PasswordLoginOut:
    acct = await _check(session, username, password)
    if acct.must_change:
        await session.flush()
        return PasswordLoginOut(must_change=True, login=None)
    return PasswordLoginOut(must_change=False, login=await _issue(session, acct, "password"))


async def _min_length(session: AsyncSession) -> int:
    return (await get_iam_settings(session)).password_min_length


async def _validate_new(session: AsyncSession, acct: AdminPassword, new_password: str) -> None:
    limit = await _min_length(session)
    if len(new_password) < limit:
        raise AppError("IAM_PASSWORD_WEAK", f"新密码至少 {limit} 个字符", details={"limit": limit})
    if new_password.lower() == acct.username or new_password == (
        get_settings().admin_initial_password
    ):
        raise AppError("IAM_PASSWORD_WEAK", "新密码不能是账号名或初始密码")


async def _change(
    session: AsyncSession, username: str, old_password: str, new_password: str
) -> PasswordLoginOut:
    acct = await _check(session, username, old_password)
    await _validate_new(session, acct, new_password)
    if new_password == old_password:
        raise AppError("IAM_PASSWORD_WEAK", "新密码不能和原密码相同")
    acct.password_hash = hash_password(new_password)
    acct.must_change, acct.updated_at = False, clock.now()
    await session.flush()
    await audit.record(
        session,
        actor=Principal(actor_type="USER", actor_id=str(acct.user_id), user_id=acct.user_id),
        action="iam.admin.password_change",
        target_type="user",
        target_id=acct.user_id,
    )
    return PasswordLoginOut(must_change=False, login=await _issue(session, acct, "password"))


async def _run(fn, *args: str) -> PasswordLoginOut:  # type: ignore[no-untyped-def]
    """自己管理事务：密码错误时先提交失败计数，再抛出"账号或密码不正确"。"""
    async with UnitOfWork() as session:
        try:
            return await fn(session, *args)
        except _WrongPassword:
            pass
    raise _invalid()


async def login(username: str, password: str) -> PasswordLoginOut:
    """账号密码登录。需要改密码时不发令牌。"""
    return await _run(_login, username, password)


async def change(username: str, old_password: str, new_password: str) -> PasswordLoginOut:
    """校验原密码后改密码，并发后台令牌。"""
    return await _run(_change, username, old_password, new_password)


async def reset(session: AsyncSession, username: str = BUILTIN_USERNAME) -> bool:
    """运维命令：密码重置为初始密码、解除锁定、要求下次登录改密码。账号不存在返回 False。"""
    acct = (
        await session.execute(
            select(AdminPassword).where(AdminPassword.username == username).with_for_update()
        )
    ).scalar_one_or_none()
    if acct is None:
        return False
    acct.password_hash = hash_password(get_settings().admin_initial_password)
    acct.must_change, acct.failed_count, acct.locked_until = True, 0, None
    acct.updated_at = clock.now()
    await revoke_sessions(session, acct.user_id, ADMIN)  # 旧的后台登录一并失效
    await session.flush()
    await audit.record(
        session,
        actor=Principal(actor_type="SYSTEM", actor_id="cli"),
        action="iam.admin.password_reset",
        target_type="user",
        target_id=acct.user_id,
    )
    return True


# ---------- 店长添加账号与重置密码（S11 spec §9.4） ----------


async def _check_initial(session: AsyncSession, username: str, password: str) -> None:
    limit = await _min_length(session)
    if len(password) < limit:
        raise AppError(
            "IAM_PASSWORD_WEAK", f"初始密码至少 {limit} 个字符", details={"limit": limit}
        )
    if password.lower() == username:
        raise AppError("IAM_PASSWORD_WEAK", "初始密码不能是账号名")


async def create_account(
    session: AsyncSession, data: StaffAccountIn, *, actor: Principal
) -> StaffOut:
    """建一个没有微信身份的用户 + 员工 + 账号密码；首次登录必须改密码。"""
    await _check_initial(session, data.username, data.password)
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"iam.account:{data.username}"},
    )
    taken = (
        await session.execute(
            select(AdminPassword.id).where(AdminPassword.username == data.username)
        )
    ).first()
    if taken is not None:
        raise Conflict("IAM_USERNAME_TAKEN", "账号名已被使用")
    n = (await session.execute(select(USER_CODE_SEQ.next_value()))).scalar_one()
    user = AppUser(id=new_id(), code=user_code(n), nickname=data.display_name)
    session.add(user)
    await session.flush()
    out = await bind_account_staff(session, user, data.role_id, data.display_name, actor=actor)
    session.add(
        AdminPassword(
            id=new_id(),
            user_id=user.id,
            username=data.username,
            password_hash=hash_password(data.password),
            must_change=True,
            updated_at=clock.now(),
        )
    )
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iam.admin.account_create",
        target_type="staff",
        target_id=out.id,
        after={"username": data.username, "role": out.role_name},
    )
    return out.model_copy(update={"username": data.username})


async def set_temporary_password(
    session: AsyncSession, staff_id: uuid.UUID, password: str, *, actor: Principal
) -> None:
    """店长重置员工密码：临时密码，下次登录必须改；同时解除锁定。
    不能重置自己的（走改密码）；非店长不能重置店长的。"""
    await check_password_resettable(session, staff_id, actor)
    user_id = await staff_user_id(session, staff_id)
    acct = (
        await session.execute(
            select(AdminPassword).where(AdminPassword.user_id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if acct is None:
        raise NotFound("IAM_ACCOUNT_NOT_FOUND", "这个员工没有账号密码，只能扫码登录")
    await _check_initial(session, acct.username, password)
    acct.password_hash = hash_password(password)
    acct.must_change, acct.failed_count, acct.locked_until = True, 0, None
    acct.updated_at = clock.now()
    await revoke_sessions(session, acct.user_id, ADMIN)  # 旧的后台登录一并失效
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="iam.admin.password_reset",
        target_type="staff",
        target_id=staff_id,
    )
