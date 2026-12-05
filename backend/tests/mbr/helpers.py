import uuid
from typing import Any

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.mbr.benefits import BenefitConfig, WalletSettings
from app.mbr.schemas import ProductIn
from app.mbr.service import products, wallet
from app.txn.schemas import OfflinePaymentIn, OrderOut, SeatQuoteItem
from app.txn.service import orders, sales
from tests.txn.helpers import CASHIER, MANAGER


def cfg(**kw: Any) -> BenefitConfig:
    """默认有效 30 天；time_rules 简写：holiday="FREE" / ("DISCOUNT", 80)。"""
    rules: dict[str, Any] = {}
    for day in ("workday", "holiday"):
        v = kw.pop(day, None)
        if v is None:
            continue
        mode, pct = (v, None) if isinstance(v, str) else v
        rules[day.upper()] = {"default": {"mode": mode, "rate_pct": pct}}
    return BenefitConfig.model_validate({"valid_days": 30, "time_rules": rules, **kw})


async def make_product(code: str, config: BenefitConfig, price: int = 10000):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await products.create_product(
            s,
            ProductIn(code=code, name=f"卡{code}", price_fen=price, benefit=config),
            actor=MANAGER,
        )


async def pay_offline(order_id: uuid.UUID, amount: int) -> OrderOut:
    async with UnitOfWork() as s:
        return await orders.record_offline_payment(
            s, order_id, OfflinePaymentIn(channel="CASH", amount_fen=amount), actor=CASHIER
        )


async def buy(user: Principal, product_id: uuid.UUID) -> OrderOut:
    """顾客下会员卡订单，店员线下收齐。"""
    async with UnitOfWork() as s:
        order = await sales.create_membership_order(s, product_id, user_id=None, actor=user)
    return await pay_offline(order.id, order.due_fen) if order.due_fen else order


async def set_wallet(**kw: Any) -> None:
    async with UnitOfWork() as s:
        await wallet.put_settings(s, WalletSettings.model_validate(kw), actor=MANAGER)


async def topup(user: Principal, amount: int) -> OrderOut:
    async with UnitOfWork() as s:
        order = await sales.create_topup_order(s, amount, user_id=None, actor=user)
    return await pay_offline(order.id, amount)


async def quote(*items: SeatQuoteItem, payer: uuid.UUID | None = None) -> OrderOut:
    async with UnitOfWork() as s:
        return await orders.quote(
            s, checkout_id=uuid.uuid4(), items=list(items), actor=CASHIER, payer_user_id=payer
        )


def reds(order: OrderOut) -> list[int]:
    return [-x.amount_fen for x in order.lines if x.kind == "REDEMPTION"]
