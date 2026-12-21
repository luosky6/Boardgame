"""RUL 订阅的事件：用户注销 → 删除本人的问答（rules-assistant.md §8）。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service.events import Event, subscribe
from app.rul.service import ask


@subscribe("rul.privacy", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    await ask.delete_user(session, uuid.UUID(event.payload["user_id"]))
