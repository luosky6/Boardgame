"""自动化运营（MBR-09，S13b spec §4）：顾客进入某阶段时按规则发券、发消息。

- 只在画像刷新检测到阶段变化时执行；新规则不补发。
- 唯一 (rule_id, user_id, run_day) 保证同一天重复刷新不重复执行；冷却期内执行过（DONE）的跳过。
- 发券走 TXN（系统身份，审计和事件同手工发券）；消息走 PLT 通知端口，事务提交后发送。
"""

import uuid
from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.db import on_commit
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.reasons import Reason
from app.core.store import current_store_id
from app.iam import service as iam
from app.mbr.models import (
    RUN_DONE,
    RUN_SKIPPED,
    AutomationRule,
    AutomationRun,
    CustomerProfile,
)
from app.mbr.schemas import (
    AutomationRuleIn,
    AutomationRuleOut,
    AutomationRuleUpdate,
    AutomationRunOut,
)
from app.mbr.service.ports import services
from app.plt.service import audit, notify

TEMPLATE = "MBR_AUTOMATION"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="mbr.automation")
RUNS_MAX = 200


def _matches(rule: AutomationRule, p: CustomerProfile) -> bool:
    if rule.stage != p.stage or p.m < rule.min_m:
        return False
    if rule.member_filter == "MEMBER":
        return p.is_member
    if rule.member_filter == "NON_MEMBER":
        return not p.is_member
    return True


# ---------- 规则 ----------


async def _audience(session: AsyncSession, rule: AutomationRule) -> int:
    stmt = select(func.count()).where(
        CustomerProfile.store_id == current_store_id(),
        CustomerProfile.stage == rule.stage,
        CustomerProfile.m >= rule.min_m,
    )
    if rule.member_filter != "ALL":
        stmt = stmt.where(CustomerProfile.is_member.is_(rule.member_filter == "MEMBER"))
    return await session.scalar(stmt) or 0


async def _out(session: AsyncSession, rule: AutomationRule) -> AutomationRuleOut:
    out = AutomationRuleOut.model_validate(rule)
    out.audience = await _audience(session, rule)
    return out


async def list_rules(session: AsyncSession) -> list[AutomationRuleOut]:
    rows = await session.scalars(
        select(AutomationRule)
        .where(AutomationRule.store_id == current_store_id())
        .order_by(AutomationRule.active.desc(), AutomationRule.created_at)
    )
    return [await _out(session, r) for r in rows]


def _fields(data: AutomationRuleIn) -> dict[str, object]:
    return {
        "name": data.name,
        "stage": data.stage,
        "member_filter": data.member_filter,
        "min_m": data.min_m,
        "coupon_template_id": data.coupon_template_id,
        "message": data.message or None,
        "cooldown_days": data.cooldown_days,
    }


async def _check_template(session: AsyncSession, template_id: uuid.UUID | None) -> None:
    if template_id is not None and not await services().txn.coupon_template_exists(
        session, template_id
    ):
        raise NotFound("MBR_COUPON_TEMPLATE_NOT_FOUND", "券模板不存在")


async def create_rule(
    session: AsyncSession, data: AutomationRuleIn, *, actor: Principal
) -> AutomationRuleOut:
    await _check_template(session, data.coupon_template_id)
    rule = AutomationRule(
        id=new_id(),
        store_id=current_store_id(),
        active=True,
        created_at=clock.now(),
        version=1,
        **_fields(data),
    )
    session.add(rule)
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.automation.create",
        target_type="automation_rule",
        target_id=rule.id,
        after=data.model_dump(mode="json"),
    )
    return await _out(session, rule)


async def update_rule(
    session: AsyncSession, rule_id: uuid.UUID, data: AutomationRuleUpdate, *, actor: Principal
) -> AutomationRuleOut:
    rule = await session.scalar(
        select(AutomationRule)
        .where(AutomationRule.id == rule_id, AutomationRule.store_id == current_store_id())
        .with_for_update()
    )
    if rule is None:
        raise NotFound("MBR_AUTOMATION_NOT_FOUND", "自动化规则不存在")
    if rule.version != data.version:
        raise Conflict("MBR_VERSION_CONFLICT", "规则已在别处修改，请刷新后重试")
    await _check_template(session, data.coupon_template_id)
    before = AutomationRuleOut.model_validate(rule).model_dump(
        mode="json", exclude={"audience", "created_at", "version", "id"}
    )
    for k, v in _fields(data).items():
        setattr(rule, k, v)
    rule.active = data.active
    rule.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.automation.update",
        target_type="automation_rule",
        target_id=rule.id,
        before=before,
        after=data.model_dump(mode="json", exclude={"version"}),
    )
    return await _out(session, rule)


# ---------- 执行 ----------


async def run_for(session: AsyncSession, entered: list[CustomerProfile], today: date) -> int:
    """对刚进入阶段的顾客执行匹配的启用规则，返回写入的执行记录数。"""
    rules = list(
        await session.scalars(
            select(AutomationRule).where(
                AutomationRule.store_id == current_store_id(), AutomationRule.active
            )
        )
    )
    if not rules:
        return 0
    count = 0
    for p in entered:
        for rule in rules:
            if not _matches(rule, p):
                continue
            recent = await session.scalar(
                select(func.count()).where(
                    AutomationRun.rule_id == rule.id,
                    AutomationRun.user_id == p.user_id,
                    AutomationRun.status == RUN_DONE,
                    AutomationRun.run_day > today - timedelta(days=rule.cooldown_days),
                )
            )
            if recent:
                continue
            if await _execute(session, rule, p, today):
                count += 1
    return count


async def _execute(
    session: AsyncSession, rule: AutomationRule, p: CustomerProfile, today: date
) -> bool:
    run_id = await session.scalar(
        insert(AutomationRun)
        .values(
            id=new_id(),
            store_id=current_store_id(),
            rule_id=rule.id,
            user_id=p.user_id,
            stage=p.stage,
            run_day=today,
            status=RUN_DONE,
            notified=False,
            created_at=clock.now(),
        )
        .on_conflict_do_nothing(constraint="uq_automation_run")
        .returning(AutomationRun.id)
    )
    if run_id is None:  # 同一天已执行过
        return False
    run = await session.get(AutomationRun, run_id)
    assert run is not None
    if rule.coupon_template_id is not None:
        try:
            async with session.begin_nested():
                run.coupon_id = await services().txn.issue_coupon_system(
                    session,
                    rule.coupon_template_id,
                    p.user_id,
                    Reason(f"自动化：{rule.name}", "AUTOMATION", name=rule.name),
                    actor=SYSTEM,
                )
        except AppError as e:
            run.status, run.reason = RUN_SKIPPED, e.message[:100]
            run.reason_code = e.code[:48]
            await session.flush()
            return True
    if rule.message:
        data = {"rule_id": str(rule.id), "message": rule.message}
        users = [p.user_id]
        on_commit(session, lambda: notify.send(users, TEMPLATE, data))
        run.notified = True
    await session.flush()
    return True


async def list_runs(
    session: AsyncSession, rule_id: uuid.UUID | None = None, limit: int = RUNS_MAX
) -> list[AutomationRunOut]:
    stmt = (
        select(AutomationRun, AutomationRule.name)
        .join(AutomationRule, AutomationRule.id == AutomationRun.rule_id)
        .where(AutomationRun.store_id == current_store_id())
    )
    if rule_id is not None:
        stmt = stmt.where(AutomationRun.rule_id == rule_id)
    rows = list(
        (
            await session.execute(
                stmt.order_by(AutomationRun.created_at.desc()).limit(min(limit, RUNS_MAX))
            )
        ).all()
    )
    labels = await iam.user_labels(session, [r.user_id for r, _ in rows])
    return [
        AutomationRunOut(
            id=r.id,
            rule_id=r.rule_id,
            rule_name=name,
            user_code=labels[r.user_id].code if r.user_id in labels else None,
            stage=r.stage,  # type: ignore[arg-type]
            run_day=r.run_day,
            status=r.status,  # type: ignore[arg-type]
            coupon_id=r.coupon_id,
            notified=r.notified,
            reason=r.reason,
            reason_code=r.reason_code,
            created_at=r.created_at,
        )
        for r, name in rows
    ]


async def delete_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """注销：删除执行记录（privacy.md）。"""
    await session.execute(delete(AutomationRun).where(AutomationRun.user_id == user_id))
