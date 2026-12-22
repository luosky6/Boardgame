"""运行记录（store-assistant §8，AC-11）：不含提问、回答原文和使用者编号。"""

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import STORE_KEY, AgtCard, AgtDailyCost, AgtStep, AgtTurn
from app.agt.schemas import CostRow, RunRow, Runs
from app.agt.service import cards as card_service
from app.core.store import current_store_id
from app.str import service as str_service


async def list_runs(session: AsyncSession, day: date | None = None, limit: int = 200) -> Runs:
    day = day or await str_service.business_day(session)
    turns = list(
        await session.scalars(
            select(AgtTurn)
            .where(AgtTurn.store_id == current_store_id(), AgtTurn.business_day == day)
            .order_by(AgtTurn.started_at.desc())
            .limit(limit)
        )
    )
    steps: dict[object, list[AgtStep]] = defaultdict(list)
    cards: dict[object, list[AgtCard]] = defaultdict(list)
    if turns:
        for st in await session.scalars(
            select(AgtStep).where(AgtStep.turn_id.in_([t.id for t in turns])).order_by(AgtStep.seq)
        ):
            steps[st.turn_id].append(st)
        for card in await session.scalars(
            select(AgtCard).where(
                AgtCard.store_id == current_store_id(),
                AgtCard.turn_id.in_([t.id for t in turns]),
            )
        ):
            cards[card.turn_id].append(card)
    rows = [
        RunRow(
            started_at=t.started_at,
            subject_kind=t.subject_kind,
            route=t.route,
            status=t.status,
            stop_reason=t.stop_reason,
            steps=t.steps,
            tools=[s.tool for s in steps[t.id] if s.kind == "TOOL" and s.tool],
            denied=sum(1 for s in steps[t.id] if s.outcome in ("DENIED", "INVALID")),
            cost_micro=t.cost_micro,
            duration_ms=(
                int((t.finished_at - t.started_at).total_seconds() * 1000)
                if t.finished_at
                else None
            ),
            **card_service.summary(cards[t.id]),
        )
        for t in turns
    ]
    by_kind: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for c in await session.scalars(
        select(AgtDailyCost).where(
            AgtDailyCost.store_id == current_store_id(),
            AgtDailyCost.business_day == day,
            AgtDailyCost.subject_key != STORE_KEY,
        )
    ):
        by_kind[c.subject_kind][0] += c.settled_micro
        by_kind[c.subject_kind][1] += c.reserved_micro
    costs = [
        CostRow(subject_kind=k, settled_micro=v[0], reserved_micro=v[1])
        for k, v in sorted(by_kind.items())
    ]
    return Runs(day=day, costs=costs, rows=rows)
