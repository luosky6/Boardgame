"""MBR 订阅的事件（S13b）：用户注销 → 删除画像和自动化执行记录（privacy.md §3）。

导入本模块即完成注册（app.main 导入一次；测试在 tests/mbr 导入）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.mbr.service import automation, segments
from app.plt.service.events import Event, subscribe


@subscribe("mbr.segments", "USER_DELETED")
async def user_deleted(session: AsyncSession, event: Event) -> None:
    uid = uuid.UUID(event.payload["user_id"])
    await segments.delete_user(session, uid)
    await automation.delete_user(session, uid)
