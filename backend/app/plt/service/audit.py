"""审计日志（PLT-01）：只追加。before / after 中的个人资料字段会被脱敏后再写入。"""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict
from pydantic_core import to_jsonable_python
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.ids import new_id
from app.core.logging import get_request_id, redact
from app.core.store import current_store_id
from app.plt.models import AuditLog


async def record(
    session: AsyncSession,
    *,
    actor: Principal,
    action: str,
    target_type: str,
    target_id: str | uuid.UUID,
    reason: str | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    store_id: uuid.UUID | None = None,
) -> uuid.UUID:
    entry = AuditLog(
        id=new_id(),
        store_id=store_id or current_store_id(),
        actor_type=actor.actor_type,
        actor_id=actor.actor_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        reason=reason,
        before=redact(to_jsonable_python(before)) if before is not None else None,
        after=redact(to_jsonable_python(after)) if after is not None else None,
        request_id=get_request_id(),
        occurred_at=clock.now(),
    )
    session.add(entry)
    await session.flush()
    return entry.id


class AuditEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    actor_type: str
    actor_id: str
    action: str
    target_type: str
    target_id: str
    reason: str | None
    before: dict[str, Any] | None
    after: dict[str, Any] | None
    request_id: str | None
    occurred_at: datetime


async def query(
    session: AsyncSession,
    *,
    actor_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    action_prefix: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = 50,
    before_id: uuid.UUID | None = None,
) -> list[AuditEntry]:
    """按操作人、对象、动作、时间筛选（S2-AC-10）。按时间倒序，用 before_id 翻页。"""
    stmt = select(AuditLog).where(AuditLog.store_id == current_store_id())
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    if target_type:
        stmt = stmt.where(AuditLog.target_type == target_type)
    if target_id:
        stmt = stmt.where(AuditLog.target_id == target_id)
    if action_prefix:
        stmt = stmt.where(AuditLog.action.startswith(action_prefix))
    if since:
        stmt = stmt.where(AuditLog.occurred_at >= clock.ensure_utc(since))
    if until:
        stmt = stmt.where(AuditLog.occurred_at < clock.ensure_utc(until))
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)  # UUIDv7 按时间递增
    rows = await session.scalars(stmt.order_by(AuditLog.id.desc()).limit(min(limit, 200)))
    return [AuditEntry.model_validate(r) for r in rows]
