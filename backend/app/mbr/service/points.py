"""积分（S18，MBR-12）：账本只追加；每笔获得一批（lot），使用时先扣最早过期的。

- 积分不是钱：不进储值账本、不计收入、不能提现转赠。
- 同一用户的积分变动用事务级 advisory lock 串行；余额 = 账本 delta 之和 = 各批 remaining 之和。
- 每条变动有唯一来源键，事件重放不重复发放。
- 到期未用完的部分：定时任务写"过期"行；查询、使用前也先处理本人已到期的批次。
"""

import calendar
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.reasons import Reason
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr.models import (
    PT_ADJUST,
    PT_EARN_RATING,
    PT_EARN_REFERRAL,
    PT_EARN_SPEND,
    PT_EARN_VISIT,
    PT_EXPIRE,
    PT_REDEEM,
    PT_REDEEM_RETURN,
    PT_REVERSE,
    RD_CANCELLED,
    RD_EXPIRED,
    RD_ISSUED,
    RD_PENDING,
    RD_USED,
    RW_COUPON,
    PointsLedger,
    PointsLot,
    PointsRedemption,
    PointsReferral,
    PointsReward,
)
from app.mbr.schemas import (
    PointsLedgerOut,
    PointsSettings,
    PointsSummary,
    RedemptionOut,
    RewardIn,
    RewardOut,
    StaffRedemptionOut,
)
from app.mbr.service.ports import services
from app.plt.service import audit, config
from app.str import service as store

SETTINGS_KEY = "mbr.points"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="mbr.points")
TZ = ZoneInfo("Asia/Shanghai")
LEDGER_MAX = 100


# ---------- 规则 ----------


async def get_settings(session: AsyncSession) -> PointsSettings:
    value = await config.get(session, SETTINGS_KEY)
    return PointsSettings.model_validate(value) if value else PointsSettings()


async def put_settings(
    session: AsyncSession, data: PointsSettings, *, actor: Principal
) -> PointsSettings:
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
        action="mbr.points.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


def expires_at(s: PointsSettings, at: datetime) -> datetime | None:
    """按获得时的规则算过期时刻（改规则只影响之后获得的积分）。"""
    if s.expiry_mode == "NEVER":
        return None
    local = at.astimezone(TZ)
    if s.expiry_mode == "YEAR_END":
        return datetime(local.year + 1, 1, 1, tzinfo=TZ).astimezone(UTC)
    m = local.month - 1 + s.expiry_months
    year, month = local.year + m // 12, m % 12 + 1
    day = min(local.day, _month_days(year, month))
    return local.replace(year=year, month=month, day=day).astimezone(UTC)


def _month_days(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


# ---------- 账本 ----------


async def _lock(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"mbr.points:{user_id}"},
    )


async def _balance(session: AsyncSession, user_id: uuid.UUID) -> int:
    return int(
        await session.scalar(
            select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
                PointsLedger.store_id == current_store_id(), PointsLedger.user_id == user_id
            )
        )
        or 0
    )


async def _seen(session: AsyncSession, source_key: str) -> bool:
    return (
        await session.scalar(select(PointsLedger.id).where(PointsLedger.source_key == source_key))
    ) is not None


def _row(
    user_id: uuid.UUID,
    kind: str,
    delta: int,
    balance_after: int,
    source_key: str,
    *,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
    note: str | None = None,
    actor: Principal | None = None,
) -> PointsLedger:
    return PointsLedger(
        id=new_id(),
        store_id=current_store_id(),
        user_id=user_id,
        kind=kind,
        delta=delta,
        balance_after=balance_after,
        source_key=source_key,
        ref_type=ref_type,
        ref_id=ref_id,
        note=note[:200] if note else None,
        created_by=(actor or SYSTEM).actor_id[:64],
        created_at=clock.now(),
    )


async def _expire_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """（已持锁）把本人已到期、没用完的批次写过期行。"""
    now = clock.now()
    lots = list(
        await session.scalars(
            select(PointsLot)
            .where(
                PointsLot.store_id == current_store_id(),
                PointsLot.user_id == user_id,
                PointsLot.remaining > 0,
                PointsLot.expires_at <= now,
            )
            .order_by(PointsLot.expires_at, PointsLot.created_at)
        )
    )
    if not lots:
        return
    bal = await _balance(session, user_id)
    for lot in lots:
        bal -= lot.remaining
        session.add(
            _row(
                user_id,
                PT_EXPIRE,
                -lot.remaining,
                bal,
                f"EXPIRE:{lot.id}",
                ref_type="LOT",
                ref_id=lot.id,
                note="积分到期",
            )
        )
        lot.remaining = 0
    await session.flush()


async def _credit(
    session: AsyncSession,
    user_id: uuid.UUID,
    kind: str,
    amount: int,
    source_key: str,
    s: PointsSettings,
    *,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
    note: str | None = None,
    actor: Principal | None = None,
) -> int:
    """（已持锁）加一批积分；来源键已存在时不重复发放，返回 0。"""
    if amount <= 0 or await _seen(session, source_key):
        return 0
    await _expire_user(session, user_id)
    now = clock.now()
    session.add(
        PointsLot(
            id=new_id(),
            store_id=current_store_id(),
            user_id=user_id,
            amount=amount,
            remaining=amount,
            expires_at=expires_at(s, now),
            source_key=source_key,
            created_at=now,
        )
    )
    bal = await _balance(session, user_id) + amount
    session.add(
        _row(
            user_id,
            kind,
            amount,
            bal,
            source_key,
            ref_type=ref_type,
            ref_id=ref_id,
            note=note,
            actor=actor,
        )
    )
    await session.flush()
    return amount


async def _debit(
    session: AsyncSession,
    user_id: uuid.UUID,
    kind: str,
    amount: int,
    source_key: str,
    *,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
    note: str | None = None,
    actor: Principal | None = None,
    partial: bool = False,
) -> int:
    """（已持锁）先扣最早过期的批次。余额不够时：partial 收到 0，否则拒绝。返回实扣数。"""
    if amount <= 0 or await _seen(session, source_key):
        return 0
    await _expire_user(session, user_id)
    bal = await _balance(session, user_id)
    take = min(amount, bal)
    if take < amount and not partial:
        raise Conflict("MBR_POINTS_INSUFFICIENT", f"积分不够，还差 {amount - bal} 分")
    if take <= 0:
        return 0
    lots = await session.scalars(
        select(PointsLot)
        .where(
            PointsLot.store_id == current_store_id(),
            PointsLot.user_id == user_id,
            PointsLot.remaining > 0,
        )
        .order_by(PointsLot.expires_at.asc().nulls_last(), PointsLot.created_at, PointsLot.id)
    )
    left = take
    for lot in lots:
        use = min(left, lot.remaining)
        lot.remaining -= use
        left -= use
        if left == 0:
            break
    if take < amount:
        note = f"{note or ''}（应扣 {amount}，余额不足少扣 {amount - take}）".strip()
    session.add(
        _row(
            user_id,
            kind,
            -take,
            bal - take,
            source_key,
            ref_type=ref_type,
            ref_id=ref_id,
            note=note,
            actor=actor,
        )
    )
    await session.flush()
    return take


# ---------- 获得 ----------


async def earn_spend(session: AsyncSession, order_id: uuid.UUID) -> list[uuid.UUID]:
    """订单付清 → 消费积分；被邀请人首次得消费积分时给邀请人发带新人积分。返回得分用户。"""
    s = await get_settings(session)
    if not (s.enabled and s.spend_enabled):
        return []
    basis = await services().txn.points_basis(session, order_id)
    if basis is None:
        return []
    out = []
    for user_id, fen in sorted(basis.weights.items(), key=lambda kv: str(kv[0])):
        pts = fen // 100 * s.spend_per_yuan
        if pts <= 0:
            continue
        await _lock(session, user_id)
        got = await _credit(
            session,
            user_id,
            PT_EARN_SPEND,
            pts,
            f"SPEND:{order_id}:{user_id}",
            s,
            ref_type="ORDER",
            ref_id=order_id,
            note="消费得积分",
        )
        if got:
            out.append(user_id)
            await _reward_referrer(session, user_id, s)
    return out


async def _reward_referrer(session: AsyncSession, user_id: uuid.UUID, s: PointsSettings) -> None:
    if not s.referral_enabled:
        return
    ref = await session.scalar(
        select(PointsReferral)
        .where(PointsReferral.user_id == user_id, PointsReferral.rewarded_at.is_(None))
        .with_for_update()
    )
    if ref is None:
        return
    await _lock(session, ref.referrer_id)
    await _credit(
        session,
        ref.referrer_id,
        PT_EARN_REFERRAL,
        s.referral_points,
        f"REFERRAL:{user_id}",
        s,
        ref_type="USER",
        ref_id=user_id,
        note="邀请好友首次消费",
    )
    ref.rewarded_at = clock.now()
    await session.flush()


async def reverse_spend(
    session: AsyncSession, order_id: uuid.UUID, refund_id: uuid.UUID, amount_fen: int
) -> None:
    """退款 → 按"退款金额 ÷ 订单实付"收回该订单的消费积分；余额不够收到 0。"""
    earned = (
        await session.execute(
            select(PointsLedger.user_id, PointsLedger.delta).where(
                PointsLedger.kind == PT_EARN_SPEND,
                PointsLedger.ref_type == "ORDER",
                PointsLedger.ref_id == order_id,
            )
        )
    ).all()
    if not earned:
        return
    basis = await services().txn.points_basis(session, order_id)
    if basis is None or basis.paid_fen <= 0:
        return
    for user_id, got in earned:
        await _lock(session, user_id)
        done = -int(
            await session.scalar(
                select(func.coalesce(func.sum(PointsLedger.delta), 0)).where(
                    PointsLedger.user_id == user_id,
                    PointsLedger.kind == PT_REVERSE,
                    PointsLedger.ref_type == "ORDER",
                    PointsLedger.ref_id == order_id,
                )
            )
            or 0
        )
        want = min(got * amount_fen // basis.paid_fen, got - done)
        await _debit(
            session,
            user_id,
            PT_REVERSE,
            want,
            f"REVERSE:{refund_id}:{user_id}",
            ref_type="ORDER",
            ref_id=order_id,
            note="退款收回积分",
            partial=True,
        )


async def earn_visit(session: AsyncSession, user_id: uuid.UUID, at: datetime) -> bool:
    s = await get_settings(session)
    if not (s.enabled and s.visit_enabled):
        return False
    day = await store.business_day(session, at)
    await _lock(session, user_id)
    return bool(
        await _credit(
            session,
            user_id,
            PT_EARN_VISIT,
            s.visit_points,
            f"VISIT:{user_id}:{day.isoformat()}",
            s,
            note=f"{day.isoformat()} 到店",
        )
    )


async def earn_rating(
    session: AsyncSession, user_id: uuid.UUID, title_id: uuid.UUID, at: datetime
) -> bool:
    s = await get_settings(session)
    if not (s.enabled and s.rating_enabled):
        return False
    await _lock(session, user_id)
    key = f"RATE:{user_id}:{title_id}"
    if await _seen(session, key):
        return False
    start = await store.business_day_start(session, at)
    today = await session.scalar(
        select(func.count()).where(
            PointsLedger.user_id == user_id,
            PointsLedger.kind == PT_EARN_RATING,
            PointsLedger.created_at >= start,
        )
    )
    if (today or 0) >= s.rating_daily_limit:
        return False
    return bool(
        await _credit(
            session,
            user_id,
            PT_EARN_RATING,
            s.rating_points,
            key,
            s,
            ref_type="TITLE",
            ref_id=title_id,
            note="打分得积分",
        )
    )


async def record_referral(
    session: AsyncSession, user_id: uuid.UUID, referrer_id: uuid.UUID
) -> None:
    if user_id == referrer_id:
        return
    if await session.get(PointsReferral, user_id) is not None:
        return
    session.add(
        PointsReferral(
            user_id=user_id,
            store_id=current_store_id(),
            referrer_id=referrer_id,
            created_at=clock.now(),
            rewarded_at=None,
        )
    )
    await session.flush()


# ---------- 查询 ----------


async def _expiring(
    session: AsyncSession, user_id: uuid.UUID, days: int
) -> tuple[int, datetime | None]:
    now = clock.now()
    row = (
        await session.execute(
            select(
                func.coalesce(func.sum(PointsLot.remaining), 0), func.min(PointsLot.expires_at)
            ).where(
                PointsLot.store_id == current_store_id(),
                PointsLot.user_id == user_id,
                PointsLot.remaining > 0,
                PointsLot.expires_at > now,
                PointsLot.expires_at <= now + timedelta(days=days),
            )
        )
    ).one()
    nxt = await session.scalar(
        select(func.min(PointsLot.expires_at)).where(
            PointsLot.store_id == current_store_id(),
            PointsLot.user_id == user_id,
            PointsLot.remaining > 0,
            PointsLot.expires_at > now,
        )
    )
    return int(row[0]), nxt


async def summary(session: AsyncSession, user_id: uuid.UUID) -> PointsSummary:
    await _lock(session, user_id)
    await _expire_user(session, user_id)
    s = await get_settings(session)
    soon, nxt = await _expiring(session, user_id, s.expiring_days)
    me = await iam.get_user_brief(session, user_id)
    return PointsSummary(
        enabled=s.enabled,
        balance=await _balance(session, user_id),
        expiring_soon=soon,
        expiring_days=s.expiring_days,
        next_expire_at=nxt,
        invite_code=me.code if me else "",
        rules=s,
    )


async def ledger(session: AsyncSession, user_id: uuid.UUID) -> list[PointsLedgerOut]:
    rows = await session.scalars(
        select(PointsLedger)
        .where(PointsLedger.store_id == current_store_id(), PointsLedger.user_id == user_id)
        .order_by(PointsLedger.created_at.desc(), PointsLedger.balance_after)
        .limit(LEDGER_MAX)
    )
    return [PointsLedgerOut.model_validate(r) for r in rows]


async def balance(session: AsyncSession, user_id: uuid.UUID) -> int:
    return await _balance(session, user_id)


async def adjust(
    session: AsyncSession, user_id: uuid.UUID, delta: int, reason: str, *, actor: Principal
) -> int:
    """店长手工调整：调增新开一批（按当前过期规则），调减先扣最早过期的，不够则拒绝。"""
    if await iam.get_user_brief(session, user_id) is None:
        raise NotFound("IAM_USER_NOT_FOUND", "用户不存在")
    await _lock(session, user_id)
    before = await _balance(session, user_id)
    key = f"ADJUST:{new_id()}"
    if delta > 0:
        await _credit(
            session,
            user_id,
            PT_ADJUST,
            delta,
            key,
            await get_settings(session),
            note=reason,
            actor=actor,
        )
    else:
        await _debit(session, user_id, PT_ADJUST, -delta, key, note=reason, actor=actor)
    after = await _balance(session, user_id)
    await audit.record(
        session,
        actor=actor,
        action="mbr.points.adjust",
        target_type="user",
        target_id=str(user_id),
        before={"balance": before},
        after={"balance": after, "delta": delta},
        reason=reason,
    )
    return after


# ---------- 兑换项 ----------


async def _reward_out(session: AsyncSession, rows: list[PointsReward]) -> list[RewardOut]:
    coupons = await services().txn.coupon_template_names(
        session, [r.coupon_template_id for r in rows if r.coupon_template_id]
    )
    products = await services().txn.product_names(
        session, [r.product_id for r in rows if r.product_id]
    )
    out = []
    for r in rows:
        o = RewardOut.model_validate(r)
        o.target_name = (
            coupons.get(r.coupon_template_id)
            if r.coupon_template_id
            else (products.get(r.product_id) if r.product_id else None)
        )
        out.append(o)
    return out


async def list_rewards(session: AsyncSession, *, active_only: bool) -> list[RewardOut]:
    stmt = select(PointsReward).where(PointsReward.store_id == current_store_id())
    if active_only:
        stmt = stmt.where(PointsReward.active.is_(True))
    rows = list(await session.scalars(stmt.order_by(PointsReward.sort, PointsReward.cost)))
    return await _reward_out(session, rows)


async def _check_target(session: AsyncSession, data: RewardIn) -> None:
    if data.coupon_template_id and not await services().txn.coupon_template_exists(
        session, data.coupon_template_id
    ):
        raise NotFound("TXN_COUPON_TEMPLATE_NOT_FOUND", "券模板不存在")
    if data.product_id and data.product_id not in await services().txn.product_names(
        session, [data.product_id]
    ):
        raise NotFound("TXN_PRODUCT_NOT_FOUND", "商品不存在")


async def save_reward(
    session: AsyncSession, data: RewardIn, *, actor: Principal, reward_id: uuid.UUID | None = None
) -> RewardOut:
    await _check_target(session, data)
    now = clock.now()
    values = data.model_dump()
    if reward_id is None:
        r = PointsReward(
            id=new_id(),
            store_id=current_store_id(),
            version=1,
            created_at=now,
            updated_at=now,
            **values,
        )
        session.add(r)
        before = None
    else:
        r = await _reward(session, reward_id, lock=True)
        before = RewardIn.model_validate(r, from_attributes=True).model_dump(mode="json")
        for k, v in values.items():
            setattr(r, k, v)
        r.version += 1
        r.updated_at = now
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.points.reward",
        target_type="points_reward",
        target_id=str(r.id),
        before=before,
        after=data.model_dump(mode="json"),
    )
    return (await _reward_out(session, [r]))[0]


async def _reward(
    session: AsyncSession, reward_id: uuid.UUID, *, lock: bool = False
) -> PointsReward:
    stmt = select(PointsReward).where(
        PointsReward.id == reward_id, PointsReward.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    r = await session.scalar(stmt)
    if r is None:
        raise NotFound("MBR_REWARD_NOT_FOUND", "兑换项不存在")
    return r


# ---------- 兑换 ----------


async def _new_code(session: AsyncSession) -> str:
    for _ in range(20):
        code = f"{secrets.randbelow(1_000_000):06d}"
        taken = await session.scalar(
            select(PointsRedemption.id).where(
                PointsRedemption.store_id == current_store_id(),
                PointsRedemption.code == code,
                PointsRedemption.status == RD_PENDING,
            )
        )
        if taken is None:
            return code
    raise Conflict("MBR_REDEEM_CODE_BUSY", "兑换码生成失败，请重试")


async def redeem(
    session: AsyncSession, user_id: uuid.UUID, reward_id: uuid.UUID, *, actor: Principal
) -> RedemptionOut:
    s = await get_settings(session)
    if not s.enabled:
        raise Conflict("MBR_POINTS_DISABLED", "积分功能未开启")
    if await services().txn.has_outstanding_debt(session, user_id):
        raise Conflict("MBR_POINTS_DEBT", "有未结清的欠款，结清后才能兑换")
    r = await _reward(session, reward_id, lock=True)
    if not r.active:
        raise Conflict("MBR_REWARD_INACTIVE", "这个兑换项已下架")
    if r.stock is not None and r.stock <= 0:
        raise Conflict("MBR_REWARD_OUT_OF_STOCK", "已经兑完了")
    if r.per_user_limit is not None:
        used = await session.scalar(
            select(func.count()).where(
                PointsRedemption.reward_id == r.id,
                PointsRedemption.user_id == user_id,
                PointsRedemption.status.not_in((RD_CANCELLED, RD_EXPIRED)),
            )
        )
        if (used or 0) >= r.per_user_limit:
            raise Conflict("MBR_REWARD_LIMIT", f"每人最多兑换 {r.per_user_limit} 次")
    await _lock(session, user_id)
    rid = new_id()
    now = clock.now()
    await _debit(
        session,
        user_id,
        PT_REDEEM,
        r.cost,
        f"REDEEM:{rid}",
        ref_type="REDEMPTION",
        ref_id=rid,
        note=f"兑换：{r.name}",
        actor=actor,
    )
    if r.stock is not None:
        r.stock -= 1
    red = PointsRedemption(
        id=rid,
        store_id=current_store_id(),
        reward_id=r.id,
        user_id=user_id,
        name=r.name,
        kind=r.kind,
        cost=r.cost,
        code=None,
        status=RD_ISSUED,
        coupon_id=None,
        expires_at=None,
        created_at=now,
        closed_at=None,
        closed_by=None,
    )
    if r.kind == RW_COUPON:
        assert r.coupon_template_id is not None
        red.coupon_id = await services().txn.issue_coupon_system(
            session,
            r.coupon_template_id,
            user_id,
            Reason(f"积分兑换：{r.name}", "POINTS_REDEEM", name=r.name),
            actor=SYSTEM,
        )
        red.closed_at = now
    else:
        red.status = RD_PENDING
        red.code = await _new_code(session)
        red.expires_at = now + timedelta(days=s.redeem_hold_days)
    session.add(red)
    await session.flush()
    return RedemptionOut.model_validate(red)


async def my_redemptions(session: AsyncSession, user_id: uuid.UUID) -> list[RedemptionOut]:
    rows = await session.scalars(
        select(PointsRedemption)
        .where(PointsRedemption.store_id == current_store_id(), PointsRedemption.user_id == user_id)
        .order_by(PointsRedemption.created_at.desc())
        .limit(LEDGER_MAX)
    )
    return [RedemptionOut.model_validate(r) for r in rows]


async def _redemption(session: AsyncSession, rid: uuid.UUID) -> PointsRedemption:
    red = await session.scalar(
        select(PointsRedemption)
        .where(PointsRedemption.id == rid, PointsRedemption.store_id == current_store_id())
        .with_for_update()
    )
    if red is None:
        raise NotFound("MBR_REDEMPTION_NOT_FOUND", "兑换单不存在")
    return red


async def _close_back(
    session: AsyncSession, red: PointsRedemption, status: str, by: Principal
) -> None:
    """取消或作废：退回积分（按当前过期规则新开一批）、补回库存。"""
    red.status = status
    red.closed_at = clock.now()
    red.closed_by = by.actor_id[:64]
    r = await session.scalar(
        select(PointsReward).where(PointsReward.id == red.reward_id).with_for_update()
    )
    if r is not None and r.stock is not None:
        r.stock += 1
    await _lock(session, red.user_id)
    await _credit(
        session,
        red.user_id,
        PT_REDEEM_RETURN,
        red.cost,
        f"RETURN:{red.id}",
        await get_settings(session),
        ref_type="REDEMPTION",
        ref_id=red.id,
        note=f"{'取消' if status == RD_CANCELLED else '过期作废'}：{red.name}",
        actor=by,
    )


async def cancel(
    session: AsyncSession, user_id: uuid.UUID, rid: uuid.UUID, *, actor: Principal
) -> RedemptionOut:
    red = await _redemption(session, rid)
    if red.user_id != user_id:
        raise NotFound("MBR_REDEMPTION_NOT_FOUND", "兑换单不存在")
    if red.status != RD_PENDING:
        raise Conflict("MBR_REDEMPTION_CLOSED", "只能取消待核销的兑换单")
    await _close_back(session, red, RD_CANCELLED, actor)
    await session.flush()
    return RedemptionOut.model_validate(red)


async def _staff_out(session: AsyncSession, red: PointsRedemption) -> StaffRedemptionOut:
    out = StaffRedemptionOut.model_validate(red)
    u = await iam.get_user_brief(session, red.user_id)
    if u:
        out.user_code, out.user_nickname = u.code, u.nickname
    return out


async def find_by_code(session: AsyncSession, code: str) -> StaffRedemptionOut:
    red = await session.scalar(
        select(PointsRedemption).where(
            PointsRedemption.store_id == current_store_id(),
            PointsRedemption.code == code.strip(),
            PointsRedemption.status == RD_PENDING,
        )
    )
    if red is None:
        raise NotFound("MBR_REDEMPTION_NOT_FOUND", "没有这个待核销的兑换码")
    return await _staff_out(session, red)


async def use(session: AsyncSession, rid: uuid.UUID, *, actor: Principal) -> StaffRedemptionOut:
    red = await _redemption(session, rid)
    if red.status != RD_PENDING:
        raise Conflict("MBR_REDEMPTION_CLOSED", "这张兑换单已经处理过了")
    if red.expires_at and red.expires_at <= clock.now():
        raise Conflict("MBR_REDEMPTION_EXPIRED", "兑换单已过期")
    red.status = RD_USED
    red.closed_at = clock.now()
    red.closed_by = actor.actor_id[:64]
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.points.redeem_use",
        target_type="points_redemption",
        target_id=str(red.id),
        before={"status": RD_PENDING},
        after={"status": RD_USED},
    )
    return await _staff_out(session, red)


# ---------- 定时任务、注销 ----------


async def expire_due(session: AsyncSession) -> int:
    """到期积分写过期行；超时未核销的商品兑换单作废并退回积分。返回处理条数。"""
    now = clock.now()
    users = list(
        await session.scalars(
            select(PointsLot.user_id)
            .where(
                PointsLot.store_id == current_store_id(),
                PointsLot.remaining > 0,
                PointsLot.expires_at <= now,
            )
            .distinct()
        )
    )
    for uid in users:
        await _lock(session, uid)
        await _expire_user(session, uid)
    reds = list(
        await session.scalars(
            select(PointsRedemption)
            .where(
                PointsRedemption.store_id == current_store_id(),
                PointsRedemption.status == RD_PENDING,
                PointsRedemption.expires_at <= now,
            )
            .with_for_update(skip_locked=True)
        )
    )
    for red in reds:
        await _close_back(session, red, RD_EXPIRED, SYSTEM)
    await session.flush()
    return len(users) + len(reds)


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销：删除积分批次、账本、兑换单、邀请关系（privacy §3）。已发的券按优惠券规则处理。"""
    await session.execute(delete(PointsLedger).where(PointsLedger.user_id == user_id))
    await session.execute(delete(PointsLot).where(PointsLot.user_id == user_id))
    await session.execute(delete(PointsRedemption).where(PointsRedemption.user_id == user_id))
    await session.execute(
        delete(PointsReferral).where(
            or_(PointsReferral.user_id == user_id, PointsReferral.referrer_id == user_id)
        )
    )
