"""GAM 订阅其他模块的事件（S6）。

导入本模块即完成注册（app.main 导入一次；测试在 tests/gam 导入）。
"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.reasons import Reason
from app.gam.service import matches, ratings, rentals, wishlist
from app.gam.service.placements import on_table_released
from app.iam import service as iam
from app.plt.service.events import Event, subscribe


async def rental_open(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    if await rentals.has_open(session, user_id):
        return Reason("你租借的桌游还没归还，请先到前台归还再注销", "GAM_RENTAL_OPEN")
    return None


iam.register_deletion_check(rental_open)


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
    """注销：删除想玩清单、对局参与、评分（privacy.md）。"""
    await wishlist.delete_user(session, uuid.UUID(event.payload["user_id"]))
    await matches.delete_user(session, uuid.UUID(event.payload["user_id"]))
    await ratings.delete_user(session, uuid.UUID(event.payload["user_id"]))


@subscribe("gam.rental", "ORDER_PAID")
async def order_paid(session: AsyncSession, event: Event) -> None:
    """租借押金付清 → 租借生效（S12b spec §4.1）。"""
    if event.payload.get("source_type") != "RENTAL_DEPOSIT":
        return
    await rentals.on_deposit_paid(session, uuid.UUID(event.payload["source_id"]))
