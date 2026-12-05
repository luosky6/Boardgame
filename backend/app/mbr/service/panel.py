"""会员面板：顾客自己（C-11）和店员扫码（S-07）、店长（M-07）看到的会员卡、余额、学生资格。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.iam import service as iam
from app.mbr.schemas import MemberPanel
from app.mbr.service import memberships, students, wallet
from app.str import service as str_service


async def member_panel(
    session: AsyncSession, user_id: uuid.UUID, *, include_expired: bool = False
) -> MemberPanel:
    brief = await iam.get_user_brief(session, user_id)
    if brief is None:
        raise NotFound("MBR_USER_NOT_FOUND", "用户不存在")
    today = await str_service.business_day(session)
    return MemberPanel(
        user_id=user_id,
        user_code=brief.code,
        nickname=brief.nickname,
        business_day=today,
        memberships=await memberships.list_for_user(
            session, user_id, today, include_expired=include_expired
        ),
        wallet=await wallet.balance(session, user_id),
        student=await students.status(session, user_id, today),
    )
