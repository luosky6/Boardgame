"""DAT 订阅的事件：用户注销 → 删除个人报告快照（S9b spec §4，privacy §3）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.dat.service.personal import delete_reports
from app.plt.service.events import Event, subscribe


@subscribe("dat.personal_report", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    await delete_reports(session, uuid.UUID(event.payload["user_id"]))
