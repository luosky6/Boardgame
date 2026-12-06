"""通知端口（订阅消息等，硬性规则 6）。

- mock：只在日志里记录"模板 + 人数"（不含用户 ID 或任何个人资料），同时保存在内存里供测试检查。
- weapp：微信订阅消息的正式实现，由接手方完成。

通知是尽力而为：发送失败只记日志，不影响业务事务。调用方应在事件订阅者里发送，而不是在业务事务里。
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.config import get_settings
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.adapters.group_bot import BotMessage, group_bot
from app.plt.models import Notification, NotificationCursor
from app.plt.service.events import _check_no_personal_data
from app.plt.service.realtime import broadcast_after_commit

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Sent:
    template: str
    user_ids: tuple[uuid.UUID, ...]
    data: dict[str, Any] = field(default_factory=dict)


class Notifier(Protocol):
    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None: ...


class MockNotifier:
    def __init__(self) -> None:
        self.sent: list[Sent] = []

    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None:
        self.sent.append(Sent(template, tuple(user_ids), dict(data)))
        log.info("notify(mock) template=%s recipients=%d", template, len(user_ids))


class WeappNotifier:
    def send(self, user_ids: list[uuid.UUID], template: str, data: dict[str, Any]) -> None:
        raise NotImplementedError("微信订阅消息的正式实现由接手方完成")


_mock = MockNotifier()


def notifier() -> Notifier:
    if get_settings().notify_provider == "weapp":
        return WeappNotifier()
    return _mock


def mock_sent() -> list[Sent]:
    """测试用：模拟实现记录的发送。"""
    return _mock.sent


def send(user_ids: list[uuid.UUID], template: str, data: dict[str, Any] | None = None) -> None:
    ids = list(dict.fromkeys(user_ids))
    if not ids:
        return
    try:
        notifier().send(ids, template, data or {})
    except Exception:  # 通知失败不影响业务
        log.exception("notify failed template=%s recipients=%d", template, len(ids))


# ---------- 店员站内通知与群机器人（S8a，ADR 0008） ----------

STAFF_ALL = "STAFF_ALL"
STAFF = "STAFF"
IN_APP = "IN_APP"
GROUP_BOT = "GROUP_BOT"
RECENT_DAYS = 7


async def notify_staff(
    session: AsyncSession,
    template: str,
    title: str,
    payload: dict[str, Any],
    *,
    staff_id: uuid.UUID | None = None,
    bot: bool = False,
) -> None:
    """写一条店员站内通知（全体或某店员）；bot=True 时同时发群机器人。
    提交后广播 notifications 信号。"""
    _check_no_personal_data(payload)
    now = clock.now()
    base = dict(
        store_id=current_store_id(),
        recipient_type=STAFF if staff_id else STAFF_ALL,
        recipient_id=staff_id,
        template=template,
        title=title[:100],
        payload=payload,
        created_at=now,
    )
    session.add(Notification(id=new_id(), channel=IN_APP, status="SENT", **base))
    if bot:
        status = "SENT"
        try:
            await group_bot().send(BotMessage(template=template, text=title))
        except Exception:  # 推送失败不影响业务
            log.exception("group bot failed template=%s", template)
            status = "FAILED"
        session.add(Notification(id=new_id(), channel=GROUP_BOT, status=status, **base))
    await session.flush()
    broadcast_after_commit(session, "notifications")


def _visible(staff_id: uuid.UUID):  # type: ignore[no-untyped-def]

    return (
        Notification.store_id == current_store_id(),
        Notification.channel == IN_APP,
        or_(
            Notification.recipient_type == STAFF_ALL,
            (Notification.recipient_type == STAFF) & (Notification.recipient_id == staff_id),
        ),
        Notification.created_at >= clock.now() - timedelta(days=RECENT_DAYS),
    )


async def _read_at(session: AsyncSession, staff_id: uuid.UUID) -> datetime | None:

    row = await session.get(NotificationCursor, staff_id)
    return row.read_at if row else None


async def list_for_staff(
    session: AsyncSession, staff_id: uuid.UUID, limit: int = 50
) -> list[dict[str, Any]]:

    read_at = await _read_at(session, staff_id)
    rows = await session.scalars(
        select(Notification)
        .where(*_visible(staff_id))
        .order_by(Notification.created_at.desc())
        .limit(limit)
    )
    return [
        {
            "id": n.id,
            "template": n.template,
            "title": n.title,
            "payload": n.payload,
            "created_at": n.created_at,
            "read": read_at is not None and n.created_at <= read_at,
        }
        for n in rows
    ]


async def unread_count(session: AsyncSession, staff_id: uuid.UUID) -> int:

    stmt = select(func.count()).select_from(Notification).where(*_visible(staff_id))
    read_at = await _read_at(session, staff_id)
    if read_at is not None:
        stmt = stmt.where(Notification.created_at > read_at)
    return (await session.scalar(stmt)) or 0


async def mark_read(session: AsyncSession, staff_id: uuid.UUID) -> None:

    now = clock.now()
    await session.execute(
        insert(NotificationCursor)
        .values(staff_id=staff_id, read_at=now)
        .on_conflict_do_update(index_elements=["staff_id"], set_={"read_at": now})
    )
