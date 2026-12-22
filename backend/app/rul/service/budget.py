"""规则问答的费用账本协议（S27a，ADR 0014）。

费用记在门店助手（AGT）的账本里，但 RUL 不能依赖 AGT：这里只定义协议，
AGT 启动时通过 set_ledger 注册实现（app/agt/hooks.py）。同一次调用只有一条预留、一条结算。
"""

import uuid
from datetime import date
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal


class BudgetExceeded(Exception):
    """额度不够。scope：SUBJECT 本人当天、STORE 全店当天、TURN 本轮。"""

    def __init__(self, scope: str) -> None:
        super().__init__(scope)
        self.scope = scope


class CostLedger(Protocol):
    async def reserve(
        self,
        session: AsyncSession,
        principal: Principal,
        *,
        ref_id: uuid.UUID,
        amount: int,
        day: date,
    ) -> None:
        """按最大可能费用预留；超出任一上限时抛 BudgetExceeded，不写任何记录。"""
        ...

    async def settle(self, session: AsyncSession, *, ref_id: uuid.UUID, actual: int) -> None:
        """按实际费用结算并释放预留。重复调用不重复记账。"""
        ...

    async def totals(self, session: AsyncSession, day: date) -> tuple[int, int]:
        """全店当天（含店长）的 (预留中, 已结算)。"""
        ...


_ledger: CostLedger | None = None


def set_ledger(ledger: CostLedger | None) -> None:
    global _ledger
    _ledger = ledger


def ledger() -> CostLedger:
    if _ledger is None:
        raise RuntimeError("门店助手的费用账本没有注册（app.agt.hooks 没有导入）")
    return _ledger
