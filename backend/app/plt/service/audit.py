"""审计日志（PLT-01）：只追加。before / after 中的个人资料字段会被脱敏后再写入。"""

import uuid
from typing import Any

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
        before=redact(before) if before is not None else None,
        after=redact(after) if after is not None else None,
        request_id=get_request_id(),
        occurred_at=clock.now(),
    )
    session.add(entry)
    await session.flush()
    return entry.id
