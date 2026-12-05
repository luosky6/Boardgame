"""储值账户与账本（MBR-05，S5b spec §4.3、§4.6、§4.7）。

- 余额只在账户行锁（FOR UPDATE）内修改；账本只追加，一次操作按本金 / 赠送最多两条，共用幂等键。
- 同一个幂等键第二次调用直接返回第一次的结果，不重复入账或扣款（AC-07）。
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.core.money import round_half_up
from app.core.store import current_store_id
from app.mbr.benefits import WalletSettings
from app.mbr.models import (
    BONUS,
    BONUS_BUCKET,
    PRINCIPAL,
    REVERSAL,
    SPEND,
    TOPUP,
    WalletAccount,
    WalletLedger,
)
from app.mbr.schemas import LedgerOut, TopupPlan, WalletOut
from app.plt.service import audit, config, events

SETTINGS_KEY = "mbr.wallet"


# ---------- 储值规则 ----------


async def get_settings(session: AsyncSession) -> WalletSettings:
    value = await config.get(session, SETTINGS_KEY)
    return WalletSettings.model_validate(value) if value else WalletSettings()


async def put_settings(
    session: AsyncSession, data: WalletSettings, *, actor: Principal
) -> WalletSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="mbr.wallet.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession, data: WalletSettings) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


async def prepare_topup(session: AsyncSession, amount_fen: int) -> TopupPlan:
    """充值金额校验：某个档位，或允许自定义时在范围内且为整元。"""
    s = await get_settings(session)
    for t in s.tiers:
        if t.amount_fen == amount_fen:
            return TopupPlan(principal_fen=amount_fen, bonus_fen=t.bonus_fen)
    if (
        s.allow_custom
        and s.custom_min_fen <= amount_fen <= s.custom_max_fen
        and amount_fen % 100 == 0
    ):
        return TopupPlan(principal_fen=amount_fen, bonus_fen=0)
    raise AppError("MBR_TOPUP_AMOUNT_INVALID", "请选择一个充值档位")


# ---------- 纯函数：储值支付与扣款顺序 ----------


@dataclass(frozen=True)
class PayPlan:
    covered_discountable_fen: int  # 被储值覆盖的可打折原价
    discount_fen: int  # 储值支付折扣
    covered_plain_fen: int  # 被储值覆盖的不打折部分
    debit_fen: int  # 实际扣储值


def plan_payment(balance: int, discountable: int, plain: int, pct: int) -> PayPlan:
    """余额 balance 支付：可打折部分按 pct% 扣，不打折部分按原价扣；不够时扣光余额（spec §4.6）。"""
    covered = min(discountable, balance * 100 // pct)
    d1 = min(balance, round_half_up(Fraction(covered * pct, 100)))
    plain_cover = min(plain, balance - d1)
    return PayPlan(covered, covered - d1, plain_cover, d1 + plain_cover)


def split_debit(amount: int, principal: int, bonus: int, order: str) -> tuple[int, int]:
    """扣款按顺序拆成（本金, 赠送）。PROPORTIONAL 按余额比例，本金部分四舍五入。"""
    if amount > principal + bonus:
        raise ValueError("扣款超过余额")
    if order == "PRINCIPAL_FIRST":
        p = min(amount, principal)
    elif order == "BONUS_FIRST":
        p = amount - min(amount, bonus)
    else:
        total = principal + bonus
        p = round_half_up(Fraction(amount * principal, total)) if total else 0
        p = max(min(p, principal), amount - bonus)
    return p, amount - p


# ---------- 账户与账本 ----------


async def _account(
    session: AsyncSession, user_id: uuid.UUID, *, lock: bool, create: bool
) -> WalletAccount | None:
    store = current_store_id()
    if create:
        await session.execute(
            insert(WalletAccount)
            .values(id=new_id(), store_id=store, user_id=user_id)
            .on_conflict_do_nothing(constraint="uq_wallet_account_user")
        )
    stmt = select(WalletAccount).where(
        WalletAccount.store_id == store, WalletAccount.user_id == user_id
    )
    if lock:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


def _wallet_out(a: WalletAccount | None) -> WalletOut:
    if a is None:
        return WalletOut(principal_fen=0, bonus_fen=0, total_fen=0)
    return WalletOut(
        principal_fen=a.principal_fen,
        bonus_fen=a.bonus_fen,
        total_fen=a.principal_fen + a.bonus_fen,
    )


async def balance(session: AsyncSession, user_id: uuid.UUID) -> WalletOut:
    return _wallet_out(await _account(session, user_id, lock=False, create=False))


async def _already(session: AsyncSession, key: str) -> list[WalletLedger]:
    rows = await session.execute(select(WalletLedger).where(WalletLedger.idempotency_key == key))
    return list(rows.scalars())


async def _post(
    session: AsyncSession,
    account: WalletAccount,
    entries: list[tuple[str, str, int]],
    *,
    key: str,
    ref_type: str | None,
    ref_id: uuid.UUID | None,
    reason: str | None,
    actor: Principal,
) -> None:
    """在账户锁内追加流水（type, bucket, 带符号金额），更新余额缓存。"""
    now = clock.now()
    for type_, bucket, amount in entries:
        if amount == 0:
            continue
        after = (account.principal_fen if bucket == PRINCIPAL else account.bonus_fen) + amount
        if after < 0:
            raise AppError("MBR_WALLET_NEGATIVE", "调整后余额不能小于 0")
        if bucket == PRINCIPAL:
            account.principal_fen = after
        else:
            account.bonus_fen = after
        session.add(
            WalletLedger(
                id=new_id(),
                account_id=account.id,
                type=type_,
                bucket=bucket,
                amount_fen=amount,
                balance_after_fen=after,
                ref_type=ref_type,
                ref_id=ref_id,
                idempotency_key=key,
                reason=reason,
                created_by=actor.staff_id,
                created_at=now,
            )
        )
        await events.publish(
            session,
            "WALLET_CHANGED",
            {
                "type": type_,
                "bucket": bucket,
                "amount_fen": amount,
                "ref_type": ref_type,
                "ref_id": str(ref_id) if ref_id else None,
            },
            entity_refs={"user_id": str(account.user_id)},
            entity_key=f"mbr.wallet:{account.id}",
            actor=actor,
        )
    account.version += 1
    await session.flush()


async def credit_topup(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    principal_fen: int,
    bonus_fen: int,
    actor: Principal,
) -> None:
    """充值订单付清：本金 TOPUP + 赠送 BONUS。同一订单只入账一次（S5b-AC-09）。"""
    account = await _account(session, user_id, lock=True, create=True)
    assert account is not None
    key = f"topup:{order_id}"
    if await _already(session, key):
        return
    await _post(
        session,
        account,
        [(TOPUP, PRINCIPAL, principal_fen), (BONUS, BONUS_BUCKET, bonus_fen)],
        key=key,
        ref_type="ORDER",
        ref_id=order_id,
        reason=None,
        actor=actor,
    )


@dataclass(frozen=True)
class WalletDebit:
    plan: PayPlan
    principal_fen: int
    bonus_fen: int


async def pay(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    discountable_fen: int,
    plain_fen: int,
    payment_id: uuid.UUID,
    actor: Principal,
) -> WalletDebit:
    """储值支付一笔订单：锁账户 → 按规则算折扣和扣款 → 写 SPEND 流水。

    余额为 0 时 409；同一 payment_id 只扣一次。
    """
    settings = await get_settings(session)
    account = await _account(session, user_id, lock=True, create=False)
    key = f"pay:{payment_id}"
    if account is None or account.principal_fen + account.bonus_fen == 0:
        raise Conflict("MBR_WALLET_INSUFFICIENT", "储值余额不足")
    done = await _already(session, key)
    if done:
        p = -sum(e.amount_fen for e in done if e.bucket == PRINCIPAL)
        b = -sum(e.amount_fen for e in done if e.bucket == BONUS_BUCKET)
        raise Conflict("MBR_WALLET_DUPLICATE", f"这笔支付已扣过储值（{p + b} 分）")
    plan = plan_payment(
        account.principal_fen + account.bonus_fen,
        discountable_fen,
        plain_fen,
        settings.pay_discount_pct,
    )
    if plan.debit_fen == 0:
        raise Conflict("MBR_WALLET_INSUFFICIENT", "储值余额不足")
    p, b = split_debit(
        plan.debit_fen, account.principal_fen, account.bonus_fen, settings.deduct_order
    )
    await _post(
        session,
        account,
        [(SPEND, PRINCIPAL, -p), (SPEND, BONUS_BUCKET, -b)],
        key=key,
        ref_type="PAYMENT",
        ref_id=payment_id,
        reason=None,
        actor=actor,
    )
    return WalletDebit(plan=plan, principal_fen=p, bonus_fen=b)


async def adjust(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    bucket: str,
    amount_fen: int,
    reason: str,
    actor: Principal,
) -> WalletOut:
    """店长调整储值（冲正，S5b spec §4.7）：追加 REVERSAL 流水，审计；余额不能小于 0。"""
    if amount_fen == 0:
        raise AppError("MBR_WALLET_ADJUST_ZERO", "调整金额不能为 0")
    account = await _account(session, user_id, lock=True, create=True)
    assert account is not None
    before = _wallet_out(account).model_dump()
    await _post(
        session,
        account,
        [(REVERSAL, bucket, amount_fen)],
        key=f"adjust:{new_id()}",
        ref_type=None,
        ref_id=None,
        reason=reason,
        actor=actor,
    )
    after = _wallet_out(account)
    await audit.record(
        session,
        actor=actor,
        action="mbr.wallet.adjust",
        target_type="wallet_account",
        target_id=account.id,
        reason=reason,
        before=before,
        after={**after.model_dump(), "bucket": bucket, "amount_fen": amount_fen},
    )
    return after


async def ledger(
    session: AsyncSession, user_id: uuid.UUID, *, before: datetime | None, limit: int
) -> list[LedgerOut]:
    account = await _account(session, user_id, lock=False, create=False)
    if account is None:
        return []
    stmt = select(WalletLedger).where(WalletLedger.account_id == account.id)
    if before is not None:
        stmt = stmt.where(WalletLedger.created_at < before)
    rows = await session.execute(
        stmt.order_by(WalletLedger.created_at.desc(), WalletLedger.id).limit(limit)
    )
    return [LedgerOut.model_validate(e) for e in rows.scalars()]
