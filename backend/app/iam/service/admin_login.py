"""后台扫码登录（S2 spec §4.3 Q1）。

后台申请票据 → 显示二维码 `bg:login:<qr>` → 员工用小程序扫码（只打开确认页，状态 SCANNED）
→ 在小程序点"确认登录"（CONFIRMED）→ 后台用 poll 密钥轮询，一次性领取后台令牌（CLAIMED）。
"""

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import ADMIN, Principal
from app.core.errors import AppError, Forbidden, NotFound
from app.core.ids import new_id
from app.core.tokens import hash_token, new_token
from app.iam.models import AdminLoginTicket, AppUser
from app.iam.schemas import TicketOut, TicketStatusOut
from app.iam.service.auth import issue_session, login_result
from app.plt.service import audit

QR_PREFIX = "bg:login:"
TICKET_TTL = timedelta(minutes=2)

PENDING, SCANNED, CONFIRMED, CLAIMED, REJECTED, EXPIRED = (
    "PENDING",
    "SCANNED",
    "CONFIRMED",
    "CLAIMED",
    "REJECTED",
    "EXPIRED",
)


async def create_ticket(session: AsyncSession) -> TicketOut:
    qr, poll = new_token(18), new_token(24)
    now = clock.now()
    ticket = AdminLoginTicket(
        id=new_id(),
        qr_hash=hash_token(qr),
        poll_hash=hash_token(poll),
        created_at=now,
        expires_at=now + TICKET_TTL,
    )
    session.add(ticket)
    await session.flush()
    return TicketOut(
        ticket_id=ticket.id, poll_secret=poll, qr_text=QR_PREFIX + qr, expires_at=ticket.expires_at
    )


def _expired(ticket: AdminLoginTicket) -> bool:
    return ticket.expires_at <= clock.now() and ticket.status in (PENDING, SCANNED, CONFIRMED)


async def _by_qr(session: AsyncSession, qr_text: str) -> AdminLoginTicket:
    if not qr_text.startswith(QR_PREFIX):
        raise AppError("IAM_LOGIN_QR_INVALID", "不是后台登录二维码")
    ticket = (
        await session.execute(
            select(AdminLoginTicket)
            .where(AdminLoginTicket.qr_hash == hash_token(qr_text.removeprefix(QR_PREFIX)))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if ticket is None:
        raise AppError("IAM_LOGIN_QR_INVALID", "不是后台登录二维码")
    if _expired(ticket):
        raise AppError("IAM_LOGIN_QR_EXPIRED", "二维码已过期，请在后台刷新")
    return ticket


async def scan(session: AsyncSession, qr_text: str, *, principal: Principal) -> TicketStatusOut:
    """扫码：只标记已扫描，打开确认页，不登录。"""
    ticket = await _by_qr(session, qr_text)
    if ticket.status == PENDING:
        ticket.status, ticket.user_id = SCANNED, principal.user_id
    elif ticket.user_id != principal.user_id or ticket.status != SCANNED:
        raise AppError("IAM_LOGIN_QR_USED", "二维码已被使用，请在后台刷新")
    await session.flush()
    return TicketStatusOut(status=ticket.status)  # type: ignore[arg-type]


async def decide(
    session: AsyncSession, qr_text: str, *, confirm: bool, principal: Principal
) -> TicketStatusOut:
    ticket = await _by_qr(session, qr_text)
    if ticket.status != SCANNED or ticket.user_id != principal.user_id:
        raise AppError("IAM_LOGIN_QR_USED", "请先扫码，或二维码已被使用")
    ticket.status = CONFIRMED if confirm else REJECTED
    await session.flush()
    return TicketStatusOut(status=ticket.status)  # type: ignore[arg-type]


async def poll(session: AsyncSession, ticket_id: uuid.UUID, poll_secret: str) -> TicketStatusOut:
    """后台轮询。确认后一次性领取后台令牌；领取时再次校验仍是在职员工。"""
    ticket = await session.get(AdminLoginTicket, ticket_id, with_for_update=True)
    if ticket is None or ticket.poll_hash != hash_token(poll_secret):
        raise NotFound("IAM_LOGIN_TICKET_NOT_FOUND", "登录二维码不存在")
    if _expired(ticket):
        return TicketStatusOut(status=EXPIRED)
    if ticket.status != CONFIRMED:
        return TicketStatusOut(status=ticket.status)  # type: ignore[arg-type]
    assert ticket.user_id is not None
    user = await session.get(AppUser, ticket.user_id)
    assert user is not None
    token, expires_at = await issue_session(session, user.id, ADMIN)
    login = await login_result(session, user, token, expires_at)
    if login.staff is None:
        raise Forbidden("CORE_STAFF_REQUIRED", "只有在职员工可以登录后台")
    ticket.status = CLAIMED
    await session.flush()
    await audit.record(
        session,
        actor=Principal(actor_type="USER", actor_id=str(user.id), user_id=user.id),
        action="iam.admin.login",
        target_type="user",
        target_id=user.id,
    )
    return TicketStatusOut(status=CLAIMED, login=login)
