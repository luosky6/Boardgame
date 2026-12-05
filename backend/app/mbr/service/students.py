"""学生资格（MBR-07，S5b spec §4.2）：店员当面查看学生证后登记，不保存证件照片或号码。"""

import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr.models import StudentVerification
from app.mbr.schemas import StudentStatus
from app.plt.service import audit, events
from app.str import service as str_service

MAX_YEARS = 5


def default_valid_to(today: date) -> date:
    """默认有效到本学年结束：8 月 31 日（已过则次年）。"""
    end = date(today.year, 8, 31)
    return end if today <= end else date(today.year + 1, 8, 31)


async def _latest(session: AsyncSession, user_id: uuid.UUID) -> StudentVerification | None:
    return (
        await session.execute(
            select(StudentVerification)
            .where(
                StudentVerification.user_id == user_id,
                StudentVerification.store_id == current_store_id(),
                StudentVerification.revoked_at.is_(None),
            )
            .order_by(StudentVerification.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def status(session: AsyncSession, user_id: uuid.UUID, today: date) -> StudentStatus:
    v = await _latest(session, user_id)
    if v is None:
        return StudentStatus(id=None, valid=False, valid_to=None, verified_at=None)
    return StudentStatus(
        id=v.id, valid=v.valid_to >= today, valid_to=v.valid_to, verified_at=v.created_at
    )


async def is_student(session: AsyncSession, user_id: uuid.UUID) -> bool:
    today = await str_service.business_day(session)
    return (await status(session, user_id, today)).valid


async def verify(
    session: AsyncSession, user_id: uuid.UUID, valid_to: date, *, actor: Principal
) -> StudentStatus:
    today = await str_service.business_day(session)
    if valid_to < today or valid_to > today + timedelta(days=366 * MAX_YEARS):
        raise AppError("MBR_STUDENT_VALID_TO", f"有效期必须在今天到 {MAX_YEARS} 年之内")
    if await iam.get_user_brief(session, user_id) is None:
        raise NotFound("MBR_USER_NOT_FOUND", "用户不存在")
    v = StudentVerification(
        id=new_id(),
        store_id=current_store_id(),
        user_id=user_id,
        valid_to=valid_to,
        verified_by=actor.staff_id,
        created_at=clock.now(),
    )
    session.add(v)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.student.verify",
        target_type="student_verification",
        target_id=v.id,
        after={"user_id": str(user_id), "valid_to": valid_to.isoformat()},
    )
    await events.publish(
        session,
        "STUDENT_VERIFIED",
        {"verification_id": str(v.id), "valid_to": valid_to.isoformat()},
        entity_refs={"user_id": str(user_id)},
        actor=actor,
        source_type="STAFF_REPORTED",
    )
    return await status(session, user_id, today)


async def revoke(
    session: AsyncSession, verification_id: uuid.UUID, reason: str, *, actor: Principal
) -> StudentStatus:
    v = (
        await session.execute(
            select(StudentVerification)
            .where(
                StudentVerification.id == verification_id,
                StudentVerification.store_id == current_store_id(),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if v is None:
        raise NotFound("MBR_STUDENT_NOT_FOUND", "学生资格记录不存在")
    if v.revoked_at is not None:
        raise Conflict("MBR_STUDENT_REVOKED", "这条学生资格已撤销")
    v.revoked_at, v.revoked_by, v.revoke_reason = clock.now(), actor.staff_id, reason
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.student.revoke",
        target_type="student_verification",
        target_id=v.id,
        reason=reason,
    )
    await events.publish(
        session,
        "STUDENT_REVOKED",
        {"verification_id": str(v.id)},
        entity_refs={"user_id": str(v.user_id)},
        actor=actor,
        source_type="STAFF_REPORTED",
    )
    return await status(session, v.user_id, await str_service.business_day(session))
