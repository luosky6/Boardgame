"""费用账本（store-assistant §6，ADR 0014）：预留 → 结算，只追加。

- 检查和预留在同一把行锁里：先锁全店行（不含店长），再锁本人行，顺序固定，避免死锁。
- 店长不设每日上限，也不计入全店上限；单轮上限对所有人都有效（TurnBudget）。
- RUL 的规则问答也走这里（实现 rul.service.CostLedger，由 hooks.py 注册）。
"""

import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.agt.models import (
    MANAGER,
    REF_AGT,
    REF_RUL,
    RESERVE,
    SETTLE,
    STAFF,
    STORE_KEY,
    AgtCostLedger,
    AgtDailyCost,
)
from app.agt.schemas import AgtSettings
from app.agt.service.settings import get_settings
from app.agt.service.subject import Subject, subject_of
from app.core import clock
from app.core.auth import Principal
from app.core.ids import new_id
from app.core.store import current_store_id
from app.rul.service import BudgetExceeded


@dataclass
class TurnBudget:
    """本轮的单轮上限。只在一轮的协程里使用，不跨请求。"""

    turn_id: uuid.UUID
    cap: int
    used: int = 0


current_turn: ContextVar[TurnBudget | None] = ContextVar("agt_current_turn", default=None)


def daily_cap(s: AgtSettings, kind: str) -> int | None:
    if kind == MANAGER:
        return None
    return s.staff_daily_micro if kind == STAFF else s.customer_daily_micro


def turn_cap(s: AgtSettings, kind: str) -> int:
    if kind == MANAGER:
        return s.manager_turn_micro
    return s.staff_turn_micro if kind == STAFF else s.customer_turn_micro


async def _lock(session: AsyncSession, day: date, key: str, kind: str) -> AgtDailyCost:
    ids = {"store_id": current_store_id(), "business_day": day, "subject_key": key}
    await session.execute(
        insert(AgtDailyCost).values(**ids, subject_kind=kind).on_conflict_do_nothing()
    )
    row = await session.scalar(
        select(AgtDailyCost)
        .where(
            AgtDailyCost.store_id == ids["store_id"],
            AgtDailyCost.business_day == day,
            AgtDailyCost.subject_key == key,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert row is not None
    return row


def _over(row: AgtDailyCost, amount: int, cap: int | None) -> bool:
    return cap is not None and row.reserved_micro + row.settled_micro + amount > cap


async def reserve(
    session: AsyncSession,
    who: Subject,
    *,
    ref_type: str,
    ref_id: uuid.UUID,
    amount: int,
    day: date,
) -> None:
    """超出本轮、全店或本人的上限时抛 BudgetExceeded，什么都不写。

    单轮上限只管循环里的模型调用（REF_AGT）；规则工具按规则问答自己的预留计入每日上限，
    不受单轮上限限制（整本规则书兜底时一次预留就可能超过顾客的单轮上限）。
    """
    s = await get_settings(session)
    turn = current_turn.get()
    if turn is not None and ref_type == REF_AGT and turn.used + amount > turn.cap:
        raise BudgetExceeded("TURN")
    store = None
    if who.kind != MANAGER:
        store = await _lock(session, day, STORE_KEY, "STORE")
        if _over(store, amount, s.store_daily_micro):
            raise BudgetExceeded("STORE")
    mine = await _lock(session, day, who.key, who.kind)
    if _over(mine, amount, daily_cap(s, who.kind)):
        raise BudgetExceeded("SUBJECT")
    for row in (store, mine):
        if row is not None:
            row.reserved_micro += amount
    session.add(
        AgtCostLedger(
            id=new_id(),
            store_id=current_store_id(),
            business_day=day,
            subject_kind=who.kind,
            subject_key=who.key,
            entry=RESERVE,
            amount_micro=amount,
            ref_type=ref_type,
            ref_id=ref_id,
            turn_id=turn.turn_id if turn else None,
            created_at=clock.now(),
        )
    )
    await session.flush()
    if turn is not None and ref_type == REF_AGT:
        turn.used += amount


async def _entry(
    session: AsyncSession, ref_type: str, ref_id: uuid.UUID, entry: str
) -> AgtCostLedger | None:
    return await session.scalar(
        select(AgtCostLedger).where(
            AgtCostLedger.ref_type == ref_type,
            AgtCostLedger.ref_id == ref_id,
            AgtCostLedger.entry == entry,
        )
    )


async def settle(session: AsyncSession, *, ref_type: str, ref_id: uuid.UUID, actual: int) -> int:
    """结算并释放预留，返回实际费用。没有预留或已经结算过的，不再记账。"""
    held = await _entry(session, ref_type, ref_id, RESERVE)
    if held is None:
        return 0
    store = None
    if held.subject_kind != MANAGER:
        store = await _lock(session, held.business_day, STORE_KEY, "STORE")
    mine = await _lock(session, held.business_day, held.subject_key, held.subject_kind)
    # 拿到锁再查：收尾和定时清理同时结算同一笔时，后到的看得到先到的（S30）
    if await _entry(session, ref_type, ref_id, SETTLE) is not None:
        return 0
    if store is not None:
        store.reserved_micro -= held.amount_micro
        store.settled_micro += actual
    mine.reserved_micro -= held.amount_micro
    mine.settled_micro += actual
    session.add(
        AgtCostLedger(
            id=new_id(),
            store_id=held.store_id,
            business_day=held.business_day,
            subject_kind=held.subject_kind,
            subject_key=held.subject_key,
            entry=SETTLE,
            amount_micro=actual,
            ref_type=ref_type,
            ref_id=ref_id,
            turn_id=held.turn_id,
            created_at=clock.now(),
        )
    )
    await session.flush()
    turn = current_turn.get()
    if turn is not None and ref_type == REF_AGT and held.turn_id == turn.turn_id:
        turn.used += actual - held.amount_micro
    return actual


async def settle_turn(session: AsyncSession, turn_id: uuid.UUID) -> None:
    """这一轮里还没结算的模型和搜索调用，按预留值结算（可能已经计费）。"""
    done = aliased(AgtCostLedger)
    held = await session.scalars(
        select(AgtCostLedger).where(
            AgtCostLedger.turn_id == turn_id,
            AgtCostLedger.ref_type == REF_AGT,
            AgtCostLedger.entry == RESERVE,
            ~exists().where(
                done.ref_type == AgtCostLedger.ref_type,
                done.ref_id == AgtCostLedger.ref_id,
                done.entry == SETTLE,
            ),
        )
    )
    for h in list(held):
        await settle(session, ref_type=REF_AGT, ref_id=h.ref_id, actual=h.amount_micro)


async def turn_cost(session: AsyncSession, turn_id: uuid.UUID) -> int:
    """这一轮已经结算的模型和搜索费用。"""
    total = await session.scalar(
        select(func.sum(AgtCostLedger.amount_micro)).where(
            AgtCostLedger.turn_id == turn_id,
            AgtCostLedger.ref_type == REF_AGT,
            AgtCostLedger.entry == SETTLE,
        )
    )
    return int(total or 0)


async def totals(session: AsyncSession, day: date) -> tuple[int, int]:
    """全店当天（含店长）的 (预留中, 已结算)。全店行不含店长，所以按人汇总。"""
    row = (
        await session.execute(
            select(
                func.coalesce(func.sum(AgtDailyCost.reserved_micro), 0),
                func.coalesce(func.sum(AgtDailyCost.settled_micro), 0),
            ).where(
                AgtDailyCost.store_id == current_store_id(),
                AgtDailyCost.business_day == day,
                AgtDailyCost.subject_key != STORE_KEY,
            )
        )
    ).one()
    # 迁移进来的旧费用只在全店行上
    migrated = await session.scalar(
        select(func.coalesce(func.sum(AgtCostLedger.amount_micro), 0)).where(
            AgtCostLedger.store_id == current_store_id(),
            AgtCostLedger.business_day == day,
            AgtCostLedger.ref_type == "RUL_MIGRATED",
        )
    )
    return int(row[0]), int(row[1]) + int(migrated or 0)


async def exhausted(session: AsyncSession, who: Subject, day: date) -> bool:
    """今天还能不能再用模型（不加锁，只用来提示）。"""
    s = await get_settings(session)
    ids = (current_store_id(), day)
    empty = AgtDailyCost(reserved_micro=0, settled_micro=0)
    if who.kind != MANAGER:
        store = await session.get(AgtDailyCost, (*ids, STORE_KEY)) or empty
        if _over(store, 1, s.store_daily_micro):
            return True
    mine = await session.get(AgtDailyCost, (*ids, who.key)) or empty
    return _over(mine, 1, daily_cap(s, who.kind))


class RulLedger:
    """给 RUL 规则问答用的账本实现。"""

    async def reserve(
        self,
        session: AsyncSession,
        principal: Principal,
        *,
        ref_id: uuid.UUID,
        amount: int,
        day: date,
    ) -> None:
        who = await subject_of(session, principal)
        await reserve(session, who, ref_type=REF_RUL, ref_id=ref_id, amount=amount, day=day)

    async def settle(self, session: AsyncSession, *, ref_id: uuid.UUID, actual: int) -> None:
        await settle(session, ref_type=REF_RUL, ref_id=ref_id, actual=actual)

    async def totals(self, session: AsyncSession, day: date) -> tuple[int, int]:
        return await totals(session, day)


__all__ = ["REF_AGT", "RulLedger", "TurnBudget", "current_turn", "reserve", "settle"]
