"""定时清理和注销（store-assistant §8）。"""

import uuid
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import (
    FAILED,
    REF_AGT,
    RESERVE,
    RUNNING,
    SETTLE,
    AgtCostLedger,
    AgtMessage,
    AgtTurn,
)
from app.agt.service import files, hub, ledger
from app.core import clock
from app.core.store import current_store_id
from app.rul import service as rul

# 一轮最长 80 秒（设置上限），再留余量
STALE_AFTER = timedelta(minutes=5)


async def sweep(session: AsyncSession) -> int:
    """进程中断留下的 RUNNING 轮次：标为失败，没结算的模型调用按预留值结算（可能已计费）。"""
    before = clock.now() - STALE_AFTER
    turns = list(
        await session.scalars(
            select(AgtTurn)
            .where(
                AgtTurn.store_id == current_store_id(),
                AgtTurn.status == RUNNING,
                AgtTurn.started_at < before,
                AgtTurn.id.not_in(hub.running() or [uuid.UUID(int=0)]),  # 工作台还在跑的轮
            )
            .with_for_update(skip_locked=True)
        )
    )
    for t in turns:
        held = await session.scalars(
            select(AgtCostLedger).where(
                AgtCostLedger.turn_id == t.id,
                AgtCostLedger.ref_type == REF_AGT,
                AgtCostLedger.entry == RESERVE,
            )
        )
        for h in list(held):
            done = await session.scalar(
                select(AgtCostLedger.id).where(
                    AgtCostLedger.ref_type == REF_AGT,
                    AgtCostLedger.ref_id == h.ref_id,
                    AgtCostLedger.entry == SETTLE,
                )
            )
            if done is None:
                await ledger.settle(
                    session, ref_type=REF_AGT, ref_id=h.ref_id, actual=h.amount_micro
                )
        t.status = FAILED
        t.stop_reason = "INTERRUPTED"
        t.finished_at = clock.now()
    return len(turns)


async def purge(session: AsyncSession) -> None:
    """对话保留期同规则问答（rul.settings.retention_days）；运行记录不含原文，保留。"""
    days = (await rul.get_rul_settings(session)).retention_days
    before = clock.now() - timedelta(days=days)
    await session.execute(
        delete(AgtMessage).where(
            AgtMessage.store_id == current_store_id(), AgtMessage.created_at < before
        )
    )
    await files.purge(session)  # S27d 工作台：过了保留期的文件和会话


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(AgtMessage).where(AgtMessage.user_id == user_id))
