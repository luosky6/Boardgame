"""资料、手机号、动态身份码、隐私设置与注销（IAM-02、IAM-05、IAM-07，privacy.md）。"""

import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.reasons import Reason
from app.core.store import current_store_id
from app.core.tokens import hash_token, new_token
from app.iam.adapters.wechat import get_wechat_auth
from app.iam.domain import PHONE_RE, encrypt_phone, mask_phone
from app.iam.models import (
    ACTIVE,
    DELETED,
    REVOKED,
    AppUser,
    IdentityCode,
    Staff,
    UserCredential,
    WechatIdentity,
)
from app.iam.schemas import IdentityCodeOut, MeOut, MeUpdate, UserBrief
from app.iam.service.auth import revoke_sessions
from app.plt.service import audit, events

IDENTITY_PREFIX = "bg:id:"
IDENTITY_TTL = timedelta(seconds=60)

# 注销前检查：各模块注册（S4 席位、S5 欠款、S6 储值和会员卡）。返回不能注销的原因，或 None。
DeletionCheck = Callable[[AsyncSession, uuid.UUID], Awaitable[str | None]]
_deletion_checks: list[DeletionCheck] = []


def register_deletion_check(check: DeletionCheck) -> None:
    if check not in _deletion_checks:
        _deletion_checks.append(check)


async def _me(session: AsyncSession, principal: Principal, *, lock: bool = False) -> AppUser:
    if principal.user_id is None:
        raise NotFound("IAM_USER_NOT_FOUND", "用户不存在")
    user = await session.get(AppUser, principal.user_id, with_for_update=lock)
    if user is None:
        raise NotFound("IAM_USER_NOT_FOUND", "用户不存在")
    return user


async def hold_user(session: AsyncSession, user_id: uuid.UUID) -> bool:
    """共享锁住用户记录到事务结束，和注销（独占锁）互斥；返回账号是否没有注销（S39 spec §3）。

    只会让注销等待，不影响其他人同时操作。已经收到的钱入账时用它，不因账号状态拒绝。
    """
    status = await session.scalar(
        select(AppUser.status).where(AppUser.id == user_id).with_for_update(read=True)
    )
    return status != DELETED


async def require_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """给用户新增订单、玩家、预约、租借之前调用：已注销就拒绝，没注销就拦住同时进行的注销。"""
    if not await hold_user(session, user_id):
        raise Conflict("IAM_USER_DELETED", "该账号已注销")


async def get_me(session: AsyncSession, principal: Principal) -> MeOut:
    return MeOut.model_validate(await _me(session, principal))


async def update_me(session: AsyncSession, data: MeUpdate, *, principal: Principal) -> MeOut:
    user = await _me(session, principal, lock=True)
    if user.version != data.version:
        raise Conflict("IAM_VERSION_CONFLICT", "资料已在别处修改，请刷新后重试")
    user.nickname, user.avatar_url = data.nickname, data.avatar_url
    user.show_in_companions = data.show_in_companions
    user.version += 1
    await session.flush()
    return MeOut.model_validate(user)


async def set_phone(session: AsyncSession, code: str, *, principal: Principal) -> MeOut:
    """用户主动授权手机号：加密保存原文，另存脱敏结果。原文不进日志、事件、审计。"""
    phone = await get_wechat_auth().exchange_phone_code(code)
    if not PHONE_RE.match(phone):
        raise AppError("IAM_PHONE_INVALID", "手机号格式不正确")
    user = await _me(session, principal, lock=True)
    if user.status == DELETED:  # 等锁期间注销了，不能把手机号写回去
        raise Conflict("IAM_USER_DELETED", "该账号已注销")
    user.phone_enc = encrypt_phone(phone, get_settings().app_secret)
    user.phone_masked = mask_phone(phone)
    user.version += 1
    await session.flush()
    return MeOut.model_validate(user)


async def get_user_brief(session: AsyncSession, user_id: uuid.UUID) -> UserBrief | None:
    """给其他模块用：只含编号、昵称、头像和脱敏手机号。"""
    user = await session.get(AppUser, user_id)
    return UserBrief.model_validate(user) if user else None


async def find_user_by_code(session: AsyncSession, code: str) -> UserBrief:
    user = (await session.execute(select(AppUser).where(AppUser.code == code))).scalar_one_or_none()
    if user is None or user.status == DELETED:
        raise NotFound("IAM_USER_NOT_FOUND", "用户不存在")
    return UserBrief.model_validate(user)


# ---------- 动态身份码 ----------


async def issue_identity_code(session: AsyncSession, *, principal: Principal) -> IdentityCodeOut:
    user = await _me(session, principal)
    token = new_token(18)
    expires_at = clock.now() + IDENTITY_TTL
    session.add(
        IdentityCode(
            id=new_id(), token_hash=hash_token(token), user_id=user.id, expires_at=expires_at
        )
    )
    await session.flush()
    return IdentityCodeOut(text=IDENTITY_PREFIX + token, expires_at=expires_at)


async def identify_by_code(session: AsyncSession, text: str) -> UserBrief:
    """店员扫顾客会员码 → 用户。只用于查询，不作废；要办事时用 consume_code。"""
    if not text.startswith(IDENTITY_PREFIX):
        raise AppError("IAM_IDENTITY_CODE_INVALID", "不是有效的身份码")
    row = (
        await session.execute(
            select(IdentityCode, AppUser)
            .join(AppUser, AppUser.id == IdentityCode.user_id)
            .where(IdentityCode.token_hash == hash_token(text.removeprefix(IDENTITY_PREFIX)))
            .with_for_update(read=True, of=AppUser)  # 识别后的操作和注销互斥（S39）
            .execution_options(populate_existing=True)
        )
    ).first()
    if row is None or row[0].expires_at <= clock.now() or row[1].status != ACTIVE:
        raise AppError("IAM_IDENTITY_CODE_EXPIRED", "会员码已过期或已经用过，请让顾客点一下换新码")
    return UserBrief.model_validate(row[1])


async def consume_code(session: AsyncSession, text: str) -> UserBrief:
    """用会员码办一件事：识别顾客并作废这个码（core-flow R16、S45）。

    作废和业务写在同一事务：没办成就一起撤销；同一个码同时办两件事，只有先提交的成功。
    先锁用户再删码，和注销的顺序一致；调用方要在锁会话、订单之前调用，避免互相等待。
    """
    user = await identify_by_code(session, text)
    used = await session.scalar(
        delete(IdentityCode)
        .where(IdentityCode.token_hash == hash_token(text.removeprefix(IDENTITY_PREFIX)))
        .returning(IdentityCode.id)
    )
    if used is None:
        raise AppError("IAM_IDENTITY_CODE_EXPIRED", "会员码已过期或已经用过，请让顾客点一下换新码")
    return user


async def purge_expired_codes(session: AsyncSession) -> int:
    result = await session.execute(
        delete(IdentityCode).where(IdentityCode.expires_at <= clock.now())
    )
    return result.rowcount or 0  # type: ignore[attr-defined]


# ---------- 注销 ----------


async def delete_account(session: AsyncSession, *, principal: Principal) -> list[str]:
    """注销：检查前置条件，全部通过后匿名化（privacy.md §3）。

    返回不能注销的原因；空列表表示已注销。
    """
    user = await _me(session, principal, lock=True)
    reasons: list[str] = []
    active_staff = (
        await session.execute(
            select(Staff.id).where(
                Staff.user_id == user.id,
                Staff.store_id == current_store_id(),
                Staff.status == ACTIVE,
            )
        )
    ).first()
    if active_staff:
        reasons.append(Reason("你还是门店员工，请先让店长解除员工身份", "IAM_STAFF_ACTIVE"))
    for check in _deletion_checks:
        problem = await check(session, user.id)
        if problem:
            reasons.append(problem)
    if reasons:
        return reasons

    now = clock.now()
    user.nickname = user.avatar_url = user.phone_enc = user.phone_masked = None
    user.show_in_companions = False
    user.status, user.deleted_at = DELETED, now
    user.version += 1
    await session.execute(delete(WechatIdentity).where(WechatIdentity.user_id == user.id))
    await session.execute(delete(IdentityCode).where(IdentityCode.user_id == user.id))
    await session.execute(
        UserCredential.__table__.update()
        .where(UserCredential.user_id == user.id, UserCredential.status == ACTIVE)
        .values(status=REVOKED, revoked_at=now)
    )
    await revoke_sessions(session, user.id)
    await session.flush()
    # 审计不记录被删除的内容
    await audit.record(
        session, actor=principal, action="iam.user.delete", target_type="user", target_id=user.id
    )
    await events.publish(
        session,
        "USER_DELETED",
        {"user_id": str(user.id)},
        entity_refs={"user_id": str(user.id)},
        entity_key=f"user:{user.id}",
        actor=principal,
    )
    return []
