"""数据导出（DAT-06，S9c spec §4）：CSV，UTF-8 带 BOM；不含个人资料；每次导出写审计。"""

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError
from app.gam import service as gam
from app.plt.service import audit
from app.plt.service import stats as plt_stats
from app.ses import service as ses
from app.str import service as str_service
from app.txn import service as txn

MAX_DAYS = 31

HEADERS: dict[str, tuple[str, ...]] = {
    "seats": (
        "营业日",
        "桌号",
        "玩家ID",
        "开始",
        "计费截止",
        "时长（分钟）",
        "状态",
        "是否绑定",
        "是否修正过",
    ),
    "orders": ("营业日", "订单号", "来源", "状态", "合计（元）", "已付（元）", "已退（元）"),
    "placements": ("桌位会话ID", "作品", "库存编号", "开始", "结束", "结束原因"),
    "events": ("事件ID", "类型", "发生时间", "关联对象", "投递状态", "内容"),
}


def yuan(fen: int) -> str:
    """整数分 → 元（两位小数），不用浮点。"""
    sign = "-" if fen < 0 else ""
    return f"{sign}{abs(fen) // 100}.{abs(fen) % 100:02d}"


def _csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buf = io.StringIO()
    buf.write("﻿")
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(header)
    w.writerows(rows)
    return buf.getvalue()


async def export(
    session: AsyncSession, kind: str, first: date, last: date, *, actor: Principal
) -> tuple[str, int]:
    """返回 (CSV 文本, 行数)。"""
    if kind not in HEADERS:
        raise AppError("DAT_EXPORT_KIND", "不支持的导出种类")
    if last < first or (last - first).days + 1 > MAX_DAYS:
        raise AppError("DAT_RANGE", f"日期范围要从早到晚，最长 {MAX_DAYS} 天")
    tz = ZoneInfo((await str_service.get_store(session)).timezone)

    def t(at: datetime | None) -> str:
        return at.astimezone(tz).strftime("%Y-%m-%d %H:%M:%S") if at else ""

    t0, t1 = await str_service.day_bounds(session, first, last)
    now = clock.now()
    rows: list[Sequence[object]]
    if kind == "seats":
        seats = await ses.stat_seats(session, first, last)
        sess = {x.id: x.table_id for x in await ses.stat_table_sessions(session, t0, t1)}
        codes = {x.id: x.code for x in await str_service.list_tables(session)}
        seats.sort(key=lambda s: (s.business_day, s.started_at))
        rows = [
            (
                s.business_day.isoformat(),
                codes.get(sess.get(s.table_session_id), ""),  # type: ignore[arg-type]
                str(s.id),
                t(s.started_at),
                t(s.end_at),
                round(((s.end_at or now) - s.started_at).total_seconds() / 60),
                s.status,
                "是" if s.user_ids else "否",
                "是" if s.corrected else "否",
            )
            for s in seats
        ]
    elif kind == "orders":
        rows = [
            (
                o.business_day.isoformat(),
                o.code,
                o.source_type,
                o.status,
                yuan(o.total_fen),
                yuan(o.paid_fen),
                yuan(o.refunded_fen),
            )
            for o in await txn.stat_orders(session, first, last)
        ]
    elif kind == "placements":
        rows = [
            (
                str(p.table_session_id),
                p.title_name,
                p.copy_code,
                t(p.placed_at),
                t(p.ended_at),
                p.end_reason or "",
            )
            for p in await gam.placement_export_rows(session, t0, t1)
        ]
    else:
        rows = [
            (
                str(e.id),
                e.event_type,
                t(e.occurred_at),
                e.entity_key or "",
                e.status,
                json.dumps(e.payload, ensure_ascii=False, sort_keys=True),
            )
            for e in await plt_stats.event_export_rows(session, t0, t1)
        ]
    await audit.record(
        session,
        actor=actor,
        action="dat.export",
        target_type="export",
        target_id=kind,
        after={"start": first.isoformat(), "end": last.isoformat(), "rows": len(rows)},
    )
    return _csv(HEADERS[kind], rows), len(rows)
