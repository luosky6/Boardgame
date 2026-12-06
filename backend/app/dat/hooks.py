"""DAT 订阅的事件：用户注销 → 删除个人报告快照（S9b spec §4，privacy §3）和来源记录；
新用户注册 → 记获客来源（S13a，DAT-03）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.dat.service import channels
from app.dat.service.personal import delete_reports
from app.plt.service.events import Event, subscribe


@subscribe("dat.personal_report", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    await delete_reports(session, uuid.UUID(event.payload["user_id"]))


@subscribe("dat.acquisition", "USER_REGISTERED", "USER_DELETED")
async def on_user_acquisition(session: AsyncSession, event: Event) -> None:
    user_id = uuid.UUID(event.payload["user_id"])
    if event.event_type == "USER_REGISTERED":
        await channels.on_user_registered(
            session, user_id, event.payload.get("channel"), event.occurred_at
        )
    else:
        await channels.on_user_deleted(session, user_id)
