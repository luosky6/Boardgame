"""GAM 订阅其他模块的事件（S6）。

导入本模块即完成注册（app.main 导入一次；测试在 tests/gam 导入）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.gam.service import wishlist
from app.gam.service.placements import on_table_released
from app.plt.service.events import Event, subscribe


@subscribe("gam.placement", "TABLE_RELEASED")
async def table_released(session: AsyncSession, event: Event) -> None:
    """桌位释放：桌上的桌游转待归位；整桌换桌时随桌移动（R20，S6 §4.2）。"""
    moved = event.payload.get("moved_to_table_id")
    await on_table_released(
        session,
        uuid.UUID(event.payload["table_session_id"]),
        uuid.UUID(moved) if moved else None,
    )


@subscribe("gam.wishlist", "USER_DELETED")
async def user_deleted(session: AsyncSession, event: Event) -> None:
    """注销：删除想玩清单（privacy.md）。"""
    await wishlist.delete_user(session, uuid.UUID(event.payload["user_id"]))
