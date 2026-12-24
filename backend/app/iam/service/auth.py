"""登录、会话与令牌解析（IAM-01、IAM-06）。"""

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import ADMIN, APP, Principal
from app.core.config import get_settings
from app.core.errors import Forbidden
from app.core.ids import new_id
from app.core.permissions import ALL_CODES
from app.core.store import current_store_id
from app.core.tokens import hash_token, new_token
from app.iam.adapters.wechat import get_wechat_auth
from app.iam.domain import user_code
from app.iam.models import (
    ACTIVE,
    ROLE_MANAGER,
    USER_CODE_SEQ,
    AppUser,
    AuthSession,
    Permission,
    Role,
    RolePermission,
    Staff,
    WechatIdentity,
)
from app.iam.schemas import LoginOut, MeOut, SessionInfo, StaffInfo
from app.plt.service import events


async def _staff_info(session: AsyncSession, user_id: uuid.UUID) -> StaffInfo | None:
    """当前门店的在职员工身份和权限点（实时读取）。"""
    row = (
        await session.execute(
            select(Staff, Role)
            .join(Role, Role.id == Staff.role_id)
            .where(
                Staff.user_id == user_id,
                Staff.store_id == current_store_id(),
                Staff.status == ACTIVE,
            )
        )
    ).first()
    if row is None:
        return None
    staff, role = row
    if role.code == ROLE_MANAGER:
        perms = set(ALL_CODES)
    else:
        perms = set(
            await session.scalars(
                select(RolePermission.permission_code)
                .join(Permission, Permission.code == RolePermission.permission_code)
                .where(RolePermission.role_id == role.id, Permission.active)
            )
        )
    return StaffInfo(
        staff_id=staff.id,
        store_id=staff.store_id,
        display_name=staff.display_name,
        role_code=role.code,
        role_name=role.name,
        permissions=sorted(perms & ALL_CODES),
    )


async def issue_session(
    session: AsyncSession, user_id: uuid.UUID, kind: str
) -> tuple[str, datetime]:
    settings = get_settings()
    now = clock.now()
    ttl = (
        timedelta(days=settings.app_session_days)
        if kind == APP
        else timedelta(hours=settings.admin_session_hours)
    )
    token = new_token(32)
    session.add(
        AuthSession(
            id=new_id(),
            token_hash=hash_token(token),
            user_id=user_id,
            kind=kind,
            created_at=now,
            expires_at=now + ttl,
        )
    )
    await session.flush()
    return token, now + ttl


async def login_result(
    session: AsyncSession, user: AppUser, token: str, expires_at: datetime
) -> LoginOut:
    return LoginOut(
        token=token,
        expires_at=expires_at,
        user=MeOut.model_validate(user),
        staff=await _staff_info(session, user.id),
    )


CHANNEL_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,31}")
USER_REF_RE = re.compile(r"U\d{6,10}")


async def find_or_create_user(
    session: AsyncSession,
    openid: str,
    unionid: str | None,
    *,
    channel: str | None = None,
    ref: str | None = None,
) -> AppUser:
    """按微信身份找用户，找不到就建号。同一身份的并发首次登录用事务级 advisory lock 串行化。

    新建时把获客渠道编号放进 USER_REGISTERED（S13a，DAT 订阅后记来源）；已有用户忽略。
    邀请人编号（S18）存在且是有效用户时，把邀请人 id 放进 referrer_id（MBR 订阅后记邀请关系）。
    """
    app_id = get_settings().wechat_app_id
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"iam.login:{app_id}:{openid}"},
    )
    found = (
        await session.execute(
            select(AppUser)
            .join(WechatIdentity, WechatIdentity.user_id == AppUser.id)
            .where(WechatIdentity.app_id == app_id, WechatIdentity.openid == openid)
        )
    ).scalar_one_or_none()
    if found is not None:
        return found
    n = (await session.execute(select(USER_CODE_SEQ.next_value()))).scalar_one()
    user = AppUser(id=new_id(), code=user_code(n))
    session.add(user)
    await session.flush()
    session.add(
        WechatIdentity(id=new_id(), user_id=user.id, app_id=app_id, openid=openid, unionid=unionid)
    )
    await session.flush()
    await session.refresh(user)
    referrer = await _referrer(session, ref, user.id)
    await events.publish(
        session,
        "USER_REGISTERED",
        {"user_id": str(user.id), "channel": _channel(channel), "referrer_id": referrer},
        entity_refs={"user_id": str(user.id)},
        entity_key=f"user:{user.id}",
        actor=Principal(actor_type="USER", actor_id=str(user.id)),
    )
    return user


def _channel(code: str | None) -> str | None:
    """渠道编号只接受 2~32 位小写字母、数字、短横线；其他的当作没有。"""
    return code if code and CHANNEL_RE.fullmatch(code) else None


async def _referrer(session: AsyncSession, ref: str | None, new_id_: uuid.UUID) -> str | None:
    if not ref or not USER_REF_RE.fullmatch(ref.upper()):
        return None
    rid = await session.scalar(
        select(AppUser.id).where(AppUser.code == ref.upper(), AppUser.status == ACTIVE)
    )
    return str(rid) if rid and rid != new_id_ else None


async def wechat_openid(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    """用户在当前小程序的 openid（TXN 下单用）；没有微信身份返回空。不得写进日志和事件。"""
    return await session.scalar(
        select(WechatIdentity.openid).where(
            WechatIdentity.app_id == get_settings().wechat_app_id,
            WechatIdentity.user_id == user_id,
        )
    )


async def login_wechat(
    session: AsyncSession, code: str, channel: str | None = None, ref: str | None = None
) -> LoginOut:
    info = await get_wechat_auth().exchange_code(code)
    user = await find_or_create_user(session, info.openid, info.unionid, channel=channel, ref=ref)
    if user.status != ACTIVE:
        raise Forbidden("IAM_USER_DISABLED", "账户已停用，请联系门店")
    token, expires_at = await issue_session(session, user.id, APP)
    return await login_result(session, user, token, expires_at)


async def logout(session: AsyncSession, principal: Principal) -> None:
    if principal.session_id is None:
        return
    await session.execute(
        update(AuthSession)
        .where(AuthSession.id == principal.session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=clock.now())
    )


async def revoke_sessions(
    session: AsyncSession, user_id: uuid.UUID, kind: str | None = None
) -> None:
    stmt = (
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=clock.now())
    )
    if kind is not None:
        stmt = stmt.where(AuthSession.kind == kind)
    await session.execute(stmt)


async def resolve_token(session: AsyncSession, token: str) -> Principal | None:
    """令牌 → 当前身份。会话失效、用户停用，或后台会话但已不是在职员工，都返回 None（401）。"""
    row = (
        await session.execute(
            select(AuthSession, AppUser)
            .join(AppUser, AppUser.id == AuthSession.user_id)
            .where(
                AuthSession.token_hash == hash_token(token),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > clock.now(),
            )
        )
    ).first()
    if row is None:
        return None
    auth, user = row
    if user.status != ACTIVE:
        return None
    staff = await _staff_info(session, user.id)
    if auth.kind == ADMIN and staff is None:
        return None
    return Principal(
        actor_type="USER",
        actor_id=str(user.id),
        user_id=user.id,
        session_id=auth.id,
        session_kind=auth.kind,
        store_id=current_store_id(),
        staff_id=staff.staff_id if staff else None,
        role_code=staff.role_code if staff else None,
        permissions=frozenset(staff.permissions) if staff else frozenset(),
    )


async def session_info(session: AsyncSession, principal: Principal) -> SessionInfo:
    assert principal.user_id is not None
    user = await session.get(AppUser, principal.user_id)
    assert user is not None
    return SessionInfo(user=MeOut.model_validate(user), staff=await _staff_info(session, user.id))
