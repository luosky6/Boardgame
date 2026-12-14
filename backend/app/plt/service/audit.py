"""审计日志（PLT-01）：只追加。before / after 中的个人资料字段会被脱敏后再写入。"""

import csv
import io
import uuid
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from pydantic_core import to_jsonable_python
from sqlalchemy import Select, select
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
    before: dict[str, Any] | list[Any] | None = None,
    after: dict[str, Any] | list[Any] | None = None,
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
    # 多数是对象；整组替换（如设备天线端口）记成列表
    before: dict[str, Any] | list[Any] | None
    after: dict[str, Any] | list[Any] | None
    request_id: str | None
    occurred_at: datetime


def _filtered(
    *,
    actor_id: str | None,
    target_type: str | None,
    target_id: str | None,
    action_prefix: str | None,
    since: datetime | None,
    until: datetime | None,
) -> Select[tuple[AuditLog]]:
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
    return stmt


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
    stmt = _filtered(
        actor_id=actor_id,
        target_type=target_type,
        target_id=target_id,
        action_prefix=action_prefix,
        since=since,
        until=until,
    )
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)  # UUIDv7 按时间递增
    rows = await session.scalars(stmt.order_by(AuditLog.id.desc()).limit(min(limit, 200)))
    return [AuditEntry.model_validate(r) for r in rows]


EXPORT_MAX_ROWS = 5000
EXPORT_HEADER = ["时间", "动作", "操作人类型", "操作人", "对象类型", "对象", "原因", "请求 ID"]


async def export_csv(
    session: AsyncSession,
    *,
    actor: Principal,
    actor_id: str | None = None,
    target_type: str | None = None,
    target_id: str | None = None,
    action_prefix: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    tz: str = "Asia/Shanghai",
) -> str:
    """导出 CSV（S10b §5）：最多 5000 行，不含变更前后内容；导出本身也记审计。"""
    filters = {
        "actor_id": actor_id,
        "target_type": target_type,
        "target_id": target_id,
        "action_prefix": action_prefix,
        "since": since,
        "until": until,
    }
    stmt = _filtered(**filters)
    rows = list(await session.scalars(stmt.order_by(AuditLog.id.desc()).limit(EXPORT_MAX_ROWS)))
    zone = ZoneInfo(tz)
    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM：Excel 直接打开不乱码
    w = csv.writer(buf)
    w.writerow(EXPORT_HEADER)
    for r in rows:
        w.writerow(
            [
                r.occurred_at.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S"),
                r.action,
                r.actor_type,
                r.actor_id,
                r.target_type,
                r.target_id,
                r.reason or "",
                r.request_id or "",
            ]
        )
    await record(
        session,
        actor=actor,
        action="plt.audit.export",
        target_type="audit_log",
        target_id="-",
        after={**{k: v for k, v in filters.items() if v is not None}, "rows": len(rows)},
    )
    return buf.getvalue()
