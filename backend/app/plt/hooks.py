"""PLT 通知中心的事件订阅（S8a spec §5）：新工单、被指派、新异常 → 店员站内通知 / 群机器人；
相关事件 → 实时变化信号（平板刷新）。S8b 加交接班通知。
只按事件名和 payload 工作，不导入业务模块。"""

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import notify
from app.plt.service.events import Event, subscribe
from app.plt.service.realtime import broadcast_after_commit

TICKET_TEXT = {
    "CALL": "呼叫店员",
    "CHECKOUT_HELP": "结账协助",
    "ORDER": "点单",
    "TEACH": "教学",
    "RULES": "规则讲解",
    "CLEAN": "清理",
    "RESHELVE": "归位",
    "REPAIR": "维修",
    "OTHER": "其他",
}
EXCEPTION_TEXT = {
    "DEBT": "欠款",
    "BAD_DEBT": "坏账",
    "OVERTIME_SEAT": "超时未结账",
    "PAYMENT_MISMATCH": "支付金额不符",
    "PAID_ON_VOID": "作废后到账",
}
# 发群机器人的工单类型（需要人马上过去的）
BOT_TICKETS = {"CALL", "CHECKOUT_HELP", "TEACH", "RULES"}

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
    text = TICKET_TEXT.get(str(p.get("type")), "工单")
    data = {"ticket_id": p["ticket_id"], "type": p.get("type"), "table_code": p.get("table_code")}
    if event.event_type == "TICKET_CREATED":
        if p.get("type") == "RESHELVE":
            return  # 归位工单只刷新列表，不逐条提醒
        await notify.notify_staff(
            session,
            "TICKET_CREATED",
            f"{_where(p)}{text}",
            data,
            bot=p.get("type") in BOT_TICKETS,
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
    text = EXCEPTION_TEXT.get(str(p.get("type")), "异常")
    await notify.notify_staff(
        session,
        "EXCEPTION_RAISED",
        f"异常：{_where(p)}{text}",
        {"case_id": p["case_id"], "type": p.get("type"), "table_code": p.get("table_code")},
        bot=True,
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
    "TICKET_RELEASED",
    "TICKET_COMPLETED",
    "TICKET_CANCELLED",
    "EXCEPTION_RAISED",
    "EXCEPTION_RESOLVED",
    "HANDOVER_CREATED",
    "HANDOVER_ACKNOWLEDGED",
    "HANDOVER_CANCELLED",
    "WAITLIST_TAKEN",
    "WAITLIST_CALLED",
    "WAITLIST_SEATED",
    "WAITLIST_EXPIRED",
    "WAITLIST_CANCELLED",
)
async def on_signal(session: AsyncSession, event: Event) -> None:
    t = event.event_type
    if t.startswith("TICKET_"):
        broadcast_after_commit(session, "tickets")
    elif t.startswith("EXCEPTION_"):
        broadcast_after_commit(session, "exceptions")
    elif t.startswith("HANDOVER_"):
        broadcast_after_commit(session, "handover")
    elif t.startswith("WAITLIST_"):
        broadcast_after_commit(session, "waitlist")
    else:
        broadcast_after_commit(session, "board")
