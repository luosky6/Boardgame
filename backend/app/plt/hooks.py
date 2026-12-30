"""PLT 通知中心的事件订阅（S8a spec §5）：新工单、被指派、新异常 → 店员站内通知 / 群机器人；
相关事件 → 实时变化信号（平板刷新）。S8b 加交接班通知。
只按事件名和 payload 工作，不导入业务模块。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import dicts, idempotency, notify, notify_rules
from app.plt.service.events import Event, subscribe
from app.plt.service.realtime import broadcast_after_commit

BOARD_EVENTS = (
    "TABLE_LOCKED",
    "TABLE_RELEASED",
    "TABLE_SERVICE_CHANGED",
    "SEAT_ADDED",
    "SEAT_BOUND",
    "SEAT_UNBOUND",
    "SEAT_REMOVED",
    "SEAT_CLOSED",
    "SEATS_MOVED",
    "CHECKOUT_REQUESTED",
    "CHECKOUT_CANCELLED",
)


def _where(p: dict[str, object]) -> str:
    code = p.get("table_code")
    return f"{code} " if code else ""


@subscribe("plt.notify.ticket", "TICKET_CREATED", "TICKET_CLAIMED")
async def on_ticket(session: AsyncSession, event: Event) -> None:
    p = event.payload
    text = (await dicts.labels(session, "ops.ticket_type")).get(str(p.get("type")), "工单")
    data = {"ticket_id": p["ticket_id"], "type": p.get("type"), "table_code": p.get("table_code")}
    if event.event_type == "TICKET_CREATED":
        if p.get("type") == "RESHELVE":
            return  # 归位工单只刷新列表，不逐条提醒
        await notify.notify_staff(
            session,
            "TICKET_CREATED",
            f"{_where(p)}{text}",
            data,
            bot=(await notify_rules.get_rules(session)).ticket_to_bot(str(p.get("type"))),
        )
    elif p.get("by") == "ASSIGN" and p.get("assignee_staff_id"):
        await notify.notify_staff(
            session,
            "TICKET_ASSIGNED",
            f"指派给你：{_where(p)}{text}",
            data,
            staff_id=uuid.UUID(str(p["assignee_staff_id"])),
        )


@subscribe("plt.notify.exception", "EXCEPTION_RAISED")
async def on_exception(session: AsyncSession, event: Event) -> None:
    p = event.payload
    text = (await dicts.labels(session, "ops.exception_type")).get(str(p.get("type")), "异常")
    await notify.notify_staff(
        session,
        "EXCEPTION_RAISED",
        f"异常：{_where(p)}{text}",
        {"case_id": p["case_id"], "type": p.get("type"), "table_code": p.get("table_code")},
        bot=(await notify_rules.get_rules(session)).exception_to_bot(str(p.get("type"))),
    )


@subscribe("plt.notify.handover", "HANDOVER_CREATED", "HANDOVER_ACKNOWLEDGED")
async def on_handover(session: AsyncSession, event: Event) -> None:
    """S8b：交班 → 全体店员"等待接班"；接班 → 通知交班人。"""
    p = event.payload
    data = {"handover_id": p["handover_id"]}
    if event.event_type == "HANDOVER_CREATED":
        await notify.notify_staff(session, "HANDOVER_CREATED", "交班：等待接班", data)
    else:
        await notify.notify_staff(
            session,
            "HANDOVER_ACKNOWLEDGED",
            "已有人接班",
            data,
            staff_id=uuid.UUID(str(p["from_staff_id"])),
        )


@subscribe(
    "plt.signal",
    *BOARD_EVENTS,
    "TICKET_CREATED",
    "TICKET_CLAIMED",
    "TICKET_NOTED",
    "TICKET_RELEASED",
    "TICKET_COMPLETED",
    "TICKET_CANCELLED",
    "EXCEPTION_RAISED",
    "EXCEPTION_RESOLVED",
    "HANDOVER_CREATED",
    "HANDOVER_ACKNOWLEDGED",
    "HANDOVER_CANCELLED",
)
async def on_signal(session: AsyncSession, event: Event) -> None:
    t = event.event_type
    if t.startswith("TICKET_"):
        broadcast_after_commit(session, "tickets")
    elif t.startswith("EXCEPTION_"):
        broadcast_after_commit(session, "exceptions")
    elif t.startswith("HANDOVER_"):
        broadcast_after_commit(session, "handover")
    else:
        broadcast_after_commit(session, "board")


@subscribe("plt.privacy", "USER_DELETED")
async def on_user_deleted(session: AsyncSession, event: Event) -> None:
    """注销：清空本人写操作记录里的响应内容（privacy.md §3）。"""
    await idempotency.forget_user(session, uuid.UUID(event.payload["user_id"]))
