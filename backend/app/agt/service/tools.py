"""门店助手的工具（S27a spec §4、plan §5）。本切片全部只读。

每个工具声明：给模型看的名字和说明、参数（严格校验）、能用的身份类别、另需的权限点。
run 返回给界面的卡片和给模型的精简结果；给模型的结果由工具自己挑字段，
另外再统一过滤一遍个人信息字段（store-assistant §7，AC-14）。

"我的"类工具不接受任何用户编号参数，一律用当前登录人（AC-05）。
"""

import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import date as date_type
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.agt.models import MANAGER, PROPOSED, SEATED, STAFF, VISITOR, AgtCard
from app.agt.schemas import Card
from app.agt.service.subject import Subject
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.core.ids import new_id
from app.core.store import current_store_id
from app.dat import service as dat
from app.gam import service as gam
from app.mbr import service as mbr
from app.ops import service as ops
from app.plt.service import dicts
from app.rsv import service as rsv
from app.rul import service as rul
from app.ses import service as ses
from app.str import service as str_service

log = logging.getLogger(__name__)

ALL = frozenset({VISITOR, SEATED, STAFF, MANAGER})
WORKERS = frozenset({STAFF, MANAGER})

# 不管哪个工具，这些字段都不交给模型
PERSONAL_KEYS = frozenset(
    {
        "user_id",
        "user_code",
        "user_nickname",
        "nickname",
        "phone",
        "phone_masked",
        "member_no",
        "invite_code",
        "organizer_nickname",
        "payer_user_id",
        "assignee_staff_id",
        "assignee_name",
        "visitor",
    }
)


def scrub(value: Any) -> Any:
    """去掉个人信息字段；时间一律换成门店当地时间的文字（模型会把 UTC 当成当地时间读）。"""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if k not in PERSONAL_KEYS}
    if isinstance(value, list | tuple):
        return [scrub(v) for v in value]
    if isinstance(value, datetime):
        return value.astimezone(clock.DISPLAY_TZ).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date | uuid.UUID):
        return str(value)
    return value


@dataclass
class Ctx:
    who: Subject
    network: str
    visitor: str
    turn_id: uuid.UUID
    edition_id: uuid.UUID | None = None
    rule_session_id: uuid.UUID | None = None
    table_id: uuid.UUID | None = None
    calls: int = 0
    # S27b 待确认卡片
    card_minutes: int = 10
    card_limit: int = 3
    cards: list[uuid.UUID] = field(default_factory=list)
    # S27d 店长工作台
    session_id: uuid.UUID | None = None
    # S27f 找规则：这一轮查了几次、见过的网址（None = 还没读会话记录）、读过的文字、工具花的费用
    web_calls: int = 0
    web_seen: set[str] | None = None
    web_texts: list[str] = field(default_factory=list)
    spent: int = 0


@dataclass(frozen=True)
class Result:
    card: Card | None
    for_model: dict[str, Any]
    error: str | None = None  # 原因代码；不为空时告诉模型这一步失败了


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


Run = Callable[[Ctx, Any], Awaitable[Result]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    args: type[_Args]
    audience: frozenset[str]
    run: Run
    permission: str | None = None
    needs_login: bool = False
    mutates: bool = False
    workbench: bool = False  # S27d：只在店长工作台提供

    def schema(self) -> dict[str, Any]:
        out = self.args.model_json_schema()
        out.pop("title", None)
        for prop in out.get("properties", {}).values():
            prop.pop("title", None)
        return out

    def allowed(self, who: Subject) -> bool:
        if who.kind not in self.audience:
            return False
        if self.needs_login and who.user_id is None:
            return False
        if self.permission and who.kind != MANAGER:
            return who.principal is not None and who.principal.has(self.permission)
        return True


def _mins(since: datetime) -> int:
    return max(0, int((clock.now() - since).total_seconds() // 60))


# ---------- 基础查询（S26，原样调用）----------


class NoArgs(_Args):
    pass


class PickArgs(_Args):
    players: int | None = Field(default=None, ge=1, le=20, description="人数")
    minutes: int | None = Field(default=None, ge=1, le=1440, description="想玩多久（分钟）")
    level: rul.Level | None = Field(
        default=None, description="难度：BEGINNER 新手 / MEDIUM 中等 / HARD 烧脑"
    )


async def _basic(ctx: Ctx, **query: Any) -> rul.BasicOut:
    async with UnitOfWork() as s:
        return await rul.basic_query(
            s,
            rul.BasicQueryIn(visitor=ctx.visitor or None, **query),
            principal=ctx.who.principal,
            network=ctx.network,
        )


async def _pick(ctx: Ctx, a: PickArgs) -> Result:
    out = await _basic(ctx, topic="GAMES", browse=True, **a.model_dump(exclude_none=True))
    games = out.games.items if out.games else []
    return Result(
        Card(kind="BASIC", basic=out),
        {
            "games": [
                {
                    "name": g.name,
                    "players": f"{g.min_players}-{g.max_players}",
                    "best_players": g.best_players,
                    "not_players": g.skip_players,
                    "minutes": g.duration_min,
                    "on_shelf": g.available_count,
                }
                for g in games
            ],
            "relax": [r.model_dump() for r in out.games.relax] if out.games else [],
        },
    )


async def _tables(ctx: Ctx, _: NoArgs) -> Result:
    out = await _basic(ctx, topic="TABLES")
    t = out.tables
    data = (
        {"free": t.free, "total": t.total, "by_size": [s.model_dump() for s in t.sizes]}
        if t
        else {}
    )
    return Result(Card(kind="BASIC", basic=out), data)


async def _hours(ctx: Ctx, _: NoArgs) -> Result:
    out = await _basic(ctx, topic="HOURS")
    return Result(Card(kind="BASIC", basic=out), out.hours.model_dump() if out.hours else {})


async def _prices(ctx: Ctx, _: NoArgs) -> Result:
    out = await _basic(ctx, topic="PRICES")
    data = out.prices.model_dump() if out.prices else {"prices": "门店还没有设置价格"}
    data["note_for_model"] = "金额单位是分；以前台结账为准"
    return Result(Card(kind="BASIC", basic=out), data)


# ---------- 桌游 ----------


class NameArgs(_Args):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] = (
        Field(description="桌游的中文名；用户说的是外文名时，先换成常见的中文译名")
    )


async def _find_title(name: str) -> gam.TitleBrief | None:
    async with UnitOfWork() as s:
        found = await gam.search_titles(s, q=name, include_upcoming=False, limit=5)
    exact = [t for t in found if t.name == name]
    pick = exact or found
    return pick[0] if pick else None


async def _game_info(ctx: Ctx, a: NameArgs) -> Result:
    t = await _find_title(a.name)
    if t is None:
        return Result(None, {"found": False}, error="NOT_FOUND")
    data = {
        "title_id": str(t.id),
        "name": t.name,
        "players": f"{t.min_players}-{t.max_players}",
        "best_players": t.best_players,
        "not_players": t.skip_players,
        "minutes": t.duration_min,
        "difficulty": t.difficulty,
        "on_shelf": t.available_count,
        "on_table": t.on_table_count,
        "rating": t.rating_avg,
        "cover_url": t.cover_url,
    }
    return Result(Card(kind="GAME", data=data), {k: v for k, v in data.items() if k != "cover_url"})


# ---------- 规则问答（S24a，原样调用；回答由卡片原样显示）----------


class RulesArgs(_Args):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ] = Field(description="要问的规则问题，用用户的原话")
    game: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] | None = Field(
        default=None, description="桌游名称；不填时用用户正在问的那款"
    )


async def _edition(ctx: Ctx, game: str | None) -> uuid.UUID | None:
    if ctx.edition_id and not game:
        return ctx.edition_id
    assert ctx.who.principal is not None
    async with UnitOfWork() as s:
        games = await rul.list_games(s, ctx.who.principal, ctx.table_id)
    if game:
        hit = [g for g in games.games if game in g.name or g.name in game]
        return hit[0].edition_id if hit else None
    return games.default_edition_id


async def _rules(ctx: Ctx, a: RulesArgs) -> Result:
    edition = await _edition(ctx, a.game)
    if edition is None or ctx.who.principal is None:
        return Result(None, {"answered": False}, error="NO_GAME")
    ctx.calls += 1
    data = rul.RuleAskIn(
        edition_id=edition,
        question=a.question,
        session_id=ctx.rule_session_id if edition == ctx.edition_id else None,
    )
    try:
        msg = await rul.ask_rules(
            data, principal=ctx.who.principal, key=f"agt:{ctx.turn_id}:{ctx.calls}"
        )
    except AppError as e:
        return Result(None, {"answered": False}, error=e.code)
    return Result(
        Card(kind="RULE", rule=msg),
        {
            "shown_to_user": True,
            "result": msg.result,
            "conclusion": msg.conclusion,
            "instruction": "规则回答已经原样展示给用户，不要复述、改写或补充规则内容",
        },
    )


# ---------- 本人 ----------


async def _my_play(ctx: Ctx, _: NoArgs) -> Result:
    assert ctx.who.principal is not None and ctx.who.user_id is not None
    async with UnitOfWork() as s:
        seat = await ses.my_current(s, principal=ctx.who.principal)
        items = await ses.my_charges(s, ctx.who.user_id)
    if seat is None:
        return Result(None, {"seated": False}, error="NOT_SEATED")
    data = {
        "table_code": seat.table_code,
        "started_at": seat.started_at,
        "minutes": _mins(seat.started_at),
        "items": [
            {"name": c.name, "qty": c.qty, "unit_price_fen": c.unit_price_fen}
            for c in items
            if c.status != "CANCELLED"
        ],
    }
    model = {**data, "note_for_model": "桌费在结账时由前台计算，这里不给出金额估算"}
    return Result(Card(kind="MY_PLAY", data=data), model)


async def _my_reservations(ctx: Ctx, _: NoArgs) -> Result:
    assert ctx.who.user_id is not None
    async with UnitOfWork() as s:
        rows = await rsv.my_reservations(s, ctx.who.user_id)
        parties = await rsv.my_parties(s, ctx.who.user_id)
    now = clock.now()
    data = {
        "reservations": [
            {
                "start_at": r.start_at,
                "minutes": r.minutes,
                "party_size": r.party_size,
                "status": r.status,
                "table_code": r.held_table_code,
            }
            for r in rows
            if r.end_at > now and r.status in ("PENDING", "CONFIRMED")
        ],
        "parties": [
            {
                "title": p.title.name if p.title else None,
                "start_at": p.start_at,
                "members": f"{p.member_count}/{p.max_size}",
            }
            for p in parties
            if p.end_at > now
        ],
    }
    return Result(Card(kind="MY_RESERVATIONS", data=data), data)


async def _my_points(ctx: Ctx, _: NoArgs) -> Result:
    assert ctx.who.user_id is not None
    async with UnitOfWork() as s:
        p = await mbr.points_summary(s, ctx.who.user_id)
    data = {
        "enabled": p.enabled,
        "balance": p.balance,
        "expiring_soon": p.expiring_soon,
        "expiring_days": p.expiring_days,
        "next_expire_at": p.next_expire_at if p.next_expire_at else None,
    }
    return Result(Card(kind="MY_POINTS", data=data), data)


# ---------- 店员 ----------


async def _board(ctx: Ctx, _: NoArgs) -> Result:
    async with UnitOfWork() as s:
        board = await ses.board(s)
    busy = [t for t in board.tables if t.session_id is not None]
    data = {
        "free": len(
            [t for t in board.tables if t.session_id is None and t.service_status == "IN_SERVICE"]
        ),
        "total": len(board.tables),
        "busy": [
            {
                "table": t.code,
                "players": len(t.seats),
                "minutes": _mins(t.locked_at) if t.locked_at else None,
                "checking_out": any(x.status == "QUOTED" for x in t.seats),
            }
            for t in busy
        ],
    }
    return Result(Card(kind="BOARD", data=data), data)


async def _whereabouts(ctx: Ctx, a: NameArgs) -> Result:
    t = await _find_title(a.name)
    if t is None:
        return Result(None, {"found": False}, error="NOT_FOUND")
    async with UnitOfWork() as s:
        copies = await gam.list_copies(s, title_id=t.id, limit=50)
    data = {
        "name": t.name,
        "copies": [
            {"code": c.code, "status": c.status, "shelf": c.home_shelf_code, "table": c.table_code}
            for c in copies
        ],
    }
    return Result(Card(kind="WHEREABOUTS", data=data), data)


async def _tickets(ctx: Ctx, _: NoArgs) -> Result:
    assert ctx.who.principal is not None
    async with UnitOfWork() as s:
        rows = await ops.list_tickets(s, "open", viewer=ctx.who.principal)
    data = {
        "open": [
            {
                "type": r.type,
                "table": r.table_code,
                "copy": r.copy_label,
                "waiting_minutes": _mins(r.created_at),
                "priority": r.priority,
            }
            for r in rows
        ]
    }
    return Result(Card(kind="TICKETS", data=data), data)


async def _to_reshelve(ctx: Ctx, _: NoArgs) -> Result:
    async with UnitOfWork() as s:
        copies = await gam.list_copies(s, status="TO_RESHELVE", limit=100)
    data = {
        "copies": [
            {
                "code": c.code,
                "name": c.title_name,
                "from_table": c.table_code,
                "shelf": c.home_shelf_code,
            }
            for c in copies
        ]
    }
    return Result(Card(kind="RESHELVE", data=data), data)


# ---------- 待确认卡片（S27b，store-assistant §4）----------
# 提议工具只生成卡片，不执行；确认后由用户自己的客户端调用原接口（cards.py）。

CARD_NOTE = {
    "card": "已生成待确认卡片，等用户点卡片上的确认",
    "instruction": "不要说已经办好；告诉用户请点卡片上的确认",
}


async def _propose(
    ctx: Ctx, action: str, params: dict[str, Any], display: dict[str, Any]
) -> Result:
    if len(ctx.cards) >= ctx.card_limit:
        return Result(None, {"card": None}, error="TOO_MANY_CARDS")
    now = clock.now()
    card = AgtCard(
        id=new_id(),
        store_id=current_store_id(),
        turn_id=ctx.turn_id,
        subject_key=ctx.who.key,
        action=action,
        params=scrub(params),
        display=scrub(display),
        status=PROPOSED,
        expires_at=now + timedelta(minutes=ctx.card_minutes),
        created_at=now,
        session_id=ctx.session_id,
    )
    async with UnitOfWork() as s:
        s.add(card)
        # 给模型看中文名（真实模型只看到代码时会照抄 "CALL"）；卡片界面按代码自己翻译
        types = await dicts.labels(s, "ops.ticket_type")
    ctx.cards.append(card.id)
    data = {
        "card_id": str(card.id),
        "action": action,
        "display": card.display,
        "expires_at": card.expires_at,
    }
    model = dict(card.display)
    if "type" in model:
        model["type"] = types.get(str(model["type"]), model["type"])
    return Result(Card(kind="CONFIRM", data=scrub(data)), {**CARD_NOTE, "display": model})


TicketKind = Literal["CALL", "TEACH", "RULES", "CLEAN"]


class CallArgs(_Args):
    type: TicketKind = Field(
        default="CALL", description="CALL 叫店员 / TEACH 教学 / RULES 讲规则 / CLEAN 清理桌面"
    )


async def _propose_call(ctx: Ctx, a: CallArgs) -> Result:
    assert ctx.who.principal is not None
    async with UnitOfWork() as s:
        seat = await ses.my_current(s, principal=ctx.who.principal)
    if seat is None:
        return Result(None, {"seated": False}, error="NOT_SEATED")
    return await _propose(
        ctx, "CALL_STAFF", {"type": a.type}, {"type": a.type, "table": seat.table_code}
    )


async def _propose_wish(ctx: Ctx, a: NameArgs) -> Result:
    t = await _find_title(a.name)
    if t is None:
        return Result(None, {"found": False}, error="NOT_FOUND")
    return await _propose(
        ctx, "WISH", {"title_id": t.id}, {"game": t.name, "on_shelf": t.available_count}
    )


async def _propose_open_game(ctx: Ctx, a: NameArgs) -> Result:
    t = await _find_title(a.name)
    if t is None:
        return Result(None, {"found": False}, error="NOT_FOUND")
    return await _propose(ctx, "OPEN_GAME", {"title_id": t.id}, {"game": t.name})


class ReserveArgs(_Args):
    date: date_type | None = Field(default=None, description="日期，YYYY-MM-DD；用户没说就不填")
    time: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")] | None = Field(
        default=None, description="到店时间，HH:MM（24 小时制）；用户没说就不填"
    )
    party_size: int | None = Field(default=None, ge=1, le=30, description="人数；用户没说就不填")


async def _propose_reserve(ctx: Ctx, a: ReserveArgs) -> Result:
    if a.date is not None and a.date < clock.now().astimezone(clock.DISPLAY_TZ).date():
        return Result(None, {"date": "已经过去"}, error="PAST_DATE")
    params = {"date": a.date, "time": a.time, "size": a.party_size}
    return await _propose(ctx, "OPEN_RESERVE", params, params)


class ClaimArgs(_Args):
    table: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)] = (
        Field(description="桌号，例如 T003")
    )
    type: Literal["CALL", "TEACH", "RULES", "CLEAN", "RESHELVE", "OTHER"] | None = Field(
        default=None, description="工单类型；那张桌只有一张待领工单时可以不填"
    )


async def _propose_claim(ctx: Ctx, a: ClaimArgs) -> Result:
    assert ctx.who.principal is not None
    async with UnitOfWork() as s:
        rows = await ops.list_tickets(s, "open", viewer=ctx.who.principal)
    want = a.table.upper()
    hits = [
        r
        for r in rows
        if r.status == "OPEN"
        and (r.table_code or "").upper() == want
        and (a.type is None or r.type == a.type)
    ]
    if not hits:
        return Result(None, {"found": False}, error="NOT_FOUND")
    if len(hits) > 1:
        return Result(None, {"types": sorted({r.type for r in hits})}, error="AMBIGUOUS")
    r = hits[0]
    display = {"type": r.type, "table": r.table_code, "waiting_minutes": _mins(r.created_at)}
    return await _propose(ctx, "CLAIM_TICKET", {"ticket_id": r.id}, display)


class ReshelveArgs(_Args):
    copies: list[
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    ] = Field(min_length=1, max_length=20, description="待归位的盒子编号，可多个")


async def _propose_reshelve(ctx: Ctx, a: ReshelveArgs) -> Result:
    async with UnitOfWork() as s:
        pending = await gam.list_copies(s, status="TO_RESHELVE", limit=200)
    by_code = {c.code.upper(): c for c in pending}
    found = [by_code[c.upper()] for c in dict.fromkeys(a.copies) if c.upper() in by_code]
    missing = [c for c in a.copies if c.upper() not in by_code]
    if not found:
        return Result(None, {"not_waiting": missing}, error="NOT_FOUND")
    display = {
        "copies": [
            {"code": c.code, "game": c.title_name, "shelf": c.home_shelf_code} for c in found
        ],
        "not_waiting": missing,
    }
    return await _propose(ctx, "RESHELVE", {"copy_ids": [c.id for c in found]}, display)


# ---------- S27c 经营分析：只读后台已有报表，挑字段、截短后交给模型 ----------

REPORTS = "dat.report.view"
TOP = 5


class RangeArgs(_Args):
    start: date_type | None = Field(
        default=None, description="开始日期 YYYY-MM-DD；不填为最近 7 个营业日"
    )
    end: date_type | None = Field(default=None, description="结束日期 YYYY-MM-DD（含）；不填为昨天")


class ForecastArgs(_Args):
    days: int = Field(default=7, ge=1, le=14, description="预测未来几天")


ANALYSIS_NOTE = "数字来自后台报表；原因分析和建议请标明仅供参考"


async def _days(a: RangeArgs) -> tuple[date_type, date_type]:
    """没给日期：最近 7 个营业日（不含今天）；只给一个：就是那一天。"""
    if a.start is None and a.end is None:
        async with UnitOfWork() as s:
            today = await str_service.business_day(s)
        end = today - timedelta(days=1)
        return end - timedelta(days=6), end
    first = a.start or a.end
    last = a.end or a.start
    assert first is not None and last is not None
    return first, last


def _pct(value: float | None) -> str | None:
    """比率转百分数文字；没有数据（分母为 0）保持为空，不当作 0。"""
    return None if value is None else f"{value * 100:.1f}%"


def _ratio(r: Any) -> str | None:
    return _pct(r.value)


async def _analysis(
    report: str, data: dict[str, Any], first: date_type | None = None, last: date_type | None = None
) -> Result:
    card: dict[str, Any] = {"report": report}
    async with UnitOfWork() as s:
        name = await dicts.label(s, "agt.report_kind", report)
    head: dict[str, Any] = {"source": f"后台·{name}", "note_for_model": ANALYSIS_NOTE}
    if first is not None:
        card |= {"start": first, "end": last}
        head["range"] = f"{first} ~ {last}"
    return Result(Card(kind="ANALYSIS", data=scrub(card)), {**head, **data})


def _failed(e: AppError) -> Result:
    return Result(None, {"message": e.message, **(e.details or {})}, error=e.code)


def _change(now: float | int | None, before: float | int | None) -> str | None:
    if now is None or before is None:
        return None
    if before == 0:
        return None if now == 0 else "上期为 0"
    return f"{(now - before) / before * 100:+.1f}%"


def _period(p: Any, *, daily: bool) -> dict[str, Any]:
    r, t, g = p.money.report, p.traffic, p.games
    discounts = (
        r.member_discount_fen
        + r.promotion_discount_fen
        + r.wallet_discount_fen
        + r.adjustment_fen
        + r.wallet_bonus_fen
        + r.voucher_diff_fen
    )
    out: dict[str, Any] = {
        "revenue_fen": r.revenue_fen,
        "seat_time_fen": r.seat_time_fen,
        "product_fen": r.product_fen,
        "membership_fen": r.membership_fen,
        "rental_fen": r.rental_fen,
        "discounts_fen": discounts,
        "refund_fen": r.refund_fen,
        "visits": t.visits,
        "customers": t.customers,
        "new_customers": t.new_customers,
        "member_share": _pct(t.member_share),
        "stay_avg_minutes": None if t.stay_avg_minutes is None else round(t.stay_avg_minutes),
        "table_util": _pct(t.table_util),
        "seat_util": _pct(t.seat_util),
        "open_hours": round(t.open_hours, 1),
        "game_placements": g.placements,
        "turnover": None if g.turnover is None else round(g.turnover, 2),
        "top_games": [{"game": x.name, "times": x.placements} for x in g.top_titles[:TOP]],
        "idle_copies": g.idle_count,
    }
    if daily:
        out["daily_visits"] = [{"day": d.day, "visits": d.count} for d in t.daily_visits]
    return out


async def _an_overview(ctx: Ctx, a: RangeArgs) -> Result:
    first, last = await _days(a)
    try:
        async with UnitOfWork() as s:
            o = await dat.report_overview(s, first, last)
    except AppError as e:
        return _failed(e)
    daily = (last - first).days < 31
    cur, prev = _period(o.current, daily=daily), _period(o.previous, daily=False)
    keys = ("revenue_fen", "visits", "customers", "new_customers")
    data = {
        "current": cur,
        "previous": {"range": f"{o.previous.start} ~ {o.previous.end}", **prev},
        "vs_previous": {k: _change(cur[k], prev[k]) for k in keys},
    }
    return await _analysis("OVERVIEW", data, first, last)


async def _an_ops(ctx: Ctx, a: RangeArgs) -> Result:
    first, last = await _days(a)
    try:
        async with UnitOfWork() as s:
            r = await dat.report_ops(s, first, last)
            types = await dicts.labels(s, "ops.ticket_type")
    except AppError as e:
        return _failed(e)
    rv, pt, un = r.reservations, r.parties, r.unmet
    data = {
        "tickets": [
            {
                "type": types.get(x.type, x.type),
                "created": x.created,
                "done": x.done,
                "cancelled": x.cancelled,
                "wait_minutes": None if x.wait_minutes is None else round(x.wait_minutes, 1),
                "handle_minutes": None if x.handle_minutes is None else round(x.handle_minutes, 1),
            }
            for x in r.tickets
        ],
        "exceptions": [x.model_dump() for x in r.exceptions],
        "reservations": {
            "valid": rv.valid,
            "arrived": rv.arrived,
            "no_show": rv.no_show,
            "cancelled": rv.cancelled,
            "arrival_rate": _ratio(rv.arrival_rate),
        },
        "parties": {
            "created": pt.created,
            "formed": pt.formed,
            "arrived": pt.arrived,
            "form_rate": _ratio(pt.form_rate),
        },
        "unmet_needs": {"total": un.total, "by_kind": un.by_kind, "rate": _ratio(un.rate)},
        "rentals": r.rentals.model_dump(),
    }
    return await _analysis("OPS", data, first, last)


async def _an_channels(ctx: Ctx, a: RangeArgs) -> Result:
    first, last = await _days(a)
    try:
        async with UnitOfWork() as s:
            r = await dat.report_channels(s, first, last)
    except AppError as e:
        return _failed(e)
    rows = sorted(r.rows, key=lambda x: (-x.new_users, -x.opens))[:10]
    data = {
        "channels": [
            {
                "channel": x.name,
                "opens": x.opens,
                "new_users": x.new_users,
                "arrived": x.arrived,
                "arrival_rate": _ratio(x.arrival_rate),
            }
            for x in rows
        ],
        "total_new_users": r.total_new_users,
        "new_users_without_source": r.unattributed_new_users,
    }
    return await _analysis("CHANNELS", data, first, last)


async def _an_forecast(ctx: Ctx, a: ForecastArgs) -> Result:
    async with UnitOfWork() as s:
        f = await dat.report_forecast(s, a.days)
    days = [
        {"day": d.day, "open": d.open, "visits": d.visits, "revenue_fen": d.revenue_fen}
        for d in f.days
    ]
    data = {
        "days": days,
        "history_days": f.history_days,
        "avg_error_visits": f.mae_visits,
        "avg_error_revenue_fen": f.mae_revenue_fen,
        "note": "预测仅供参考；visits 为空表示历史数据不够",
    }
    first = f.days[0].day if f.days else None
    last = f.days[-1].day if f.days else None
    return await _analysis("FORECAST", data, first, last)


def _payback_row(x: Any) -> dict[str, Any]:
    return {
        "game": x.name,
        "copies": x.copies,
        "cost_fen": x.cost_fen,
        "income_fen": x.income_fen,
        "plays": x.plays,
        "payback": _pct(x.payback),
    }


async def _an_payback(ctx: Ctx, _: NoArgs) -> Result:
    async with UnitOfWork() as s:
        r = await dat.report_payback(s)
    known = sorted((x for x in r.titles if x.payback is not None), key=lambda x: -(x.payback or 0))
    data = {
        "range": "开业至今",
        "total_cost_fen": r.total_cost_fen,
        "total_income_fen": r.total_income_fen,
        "fee_without_game_fen": r.unattributed_fee_fen,
        "copies_without_price": r.unpriced_copies,
        "fastest": [_payback_row(x) for x in known[:TOP]],
        "slowest": [_payback_row(x) for x in known[::-1][:TOP]],
    }
    return await _analysis("PAYBACK", data)


async def _an_purchase(ctx: Ctx, _: NoArgs) -> Result:
    async with UnitOfWork() as s:
        r = await dat.report_purchase_advice(s)
    data = {
        "range": f"{r.window_first} ~ {r.window_last}",
        "restock": [
            {
                "game": x.name,
                "copies": x.copies,
                "plays": x.plays,
                "plays_per_copy": round(x.plays_per_copy, 1),
                "unmet": x.unmet,
                "wishes": x.wishes,
            }
            for x in r.restock[:TOP]
        ],
        "buy": [{"game": x.name, "wishes": x.wishes, "unmet": x.unmet} for x in r.buy[:TOP]],
        "idle": [
            {
                "copy": x.code,
                "game": x.name,
                "since": x.since,
                "last_played_at": x.last_played_at,
                "suggestion": x.suggestion,
            }
            for x in r.idle[:TOP]
        ],
    }
    return await _analysis("PURCHASE", data, r.window_first, r.window_last)


CUSTOMERS = frozenset({VISITOR, SEATED})

TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool("pick_games", "按人数、时长、难度推荐店里的桌游", PickArgs, ALL, _pick),
        Tool("free_tables", "现在有几张空桌，各人数桌型各空几张", NoArgs, ALL, _tables),
        Tool("opening_hours", "今天的营业时间、现在是否营业", NoArgs, ALL, _hours),
        Tool("prices", "公开的桌费单价和封顶（单位：分）", NoArgs, ALL, _prices),
        Tool("game_info", "某款桌游的人数、时长、难度、在架盒数", NameArgs, ALL, _game_info),
        Tool(
            "rules_answer",
            "回答桌游规则问题。凡是规则问题都必须用它，不能自己回答",
            RulesArgs,
            frozenset({SEATED, STAFF, MANAGER}),
            _rules,
        ),
        Tool(
            "my_play",
            "当前用户本人的计时和已点的商品",
            NoArgs,
            frozenset({SEATED}),
            _my_play,
            needs_login=True,
        ),
        Tool(
            "my_reservations",
            "当前用户本人接下来的预约和拼团",
            NoArgs,
            frozenset({VISITOR, SEATED}),
            _my_reservations,
            needs_login=True,
        ),
        Tool(
            "my_points",
            "当前用户本人的积分余额和即将过期的积分",
            NoArgs,
            frozenset({VISITOR, SEATED}),
            _my_points,
            needs_login=True,
        ),
        Tool("table_board", "全店桌况：空桌数、在用的桌、人数和已开多久", NoArgs, WORKERS, _board),
        Tool(
            "game_whereabouts",
            "某款桌游每一盒现在在哪（货架或桌号）",
            NameArgs,
            WORKERS,
            _whereabouts,
        ),
        Tool(
            "open_tickets",
            "待领取的服务工单",
            NoArgs,
            WORKERS,
            _tickets,
            permission="ops.ticket.handle",
        ),
        Tool(
            "to_reshelve", "待归位的桌游", NoArgs, WORKERS, _to_reshelve, permission="gam.reshelve"
        ),
        # S27b 提议工具：只出卡片，用户点确认后才执行
        Tool(
            "propose_call_staff",
            "出一张“叫店员到本桌”的待确认卡片（叫店员、教学、讲规则、清理桌面）",
            CallArgs,
            frozenset({SEATED}),
            _propose_call,
            needs_login=True,
            mutates=True,
        ),
        Tool(
            "propose_wish",
            "出一张“把某款桌游加入我的想玩清单”的待确认卡片",
            NameArgs,
            frozenset({SEATED}),
            _propose_wish,
            needs_login=True,
            mutates=True,
        ),
        Tool(
            "propose_reserve",
            "出一张“去预约页订桌”的卡片，预填用户说的日期、时间、人数；不会直接预约",
            ReserveArgs,
            CUSTOMERS,
            _propose_reserve,
            needs_login=True,
            mutates=True,
        ),
        Tool(
            "propose_open_game",
            "出一张“打开某款桌游详情页”的卡片",
            NameArgs,
            CUSTOMERS,
            _propose_open_game,
            needs_login=True,
            mutates=True,
        ),
        Tool(
            "propose_claim_ticket",
            "出一张“由我领取某张桌的服务工单”的待确认卡片",
            ClaimArgs,
            WORKERS,
            _propose_claim,
            permission="ops.ticket.handle",
            mutates=True,
        ),
        Tool(
            "propose_reshelve",
            "出一张“把这些盒子登记归位”的待确认卡片",
            ReshelveArgs,
            WORKERS,
            _propose_reshelve,
            permission="gam.reshelve",
            mutates=True,
        ),
        # S27c 经营分析：只读后台报表，与后台页面同一权限
        Tool(
            "analyze_overview",
            "经营概况：某段日期的经营收入及组成、人次、顾客、新客、桌位利用率、热门桌游，"
            "并和上一个同样长的时段比较",
            RangeArgs,
            WORKERS,
            _an_overview,
            permission=REPORTS,
        ),
        Tool(
            "analyze_ops",
            "运营情况：某段日期的服务工单（等待、处理时长）、异常、预约到店率、拼团、未满足需求、租借",
            RangeArgs,
            WORKERS,
            _an_ops,
            permission=REPORTS,
        ),
        Tool(
            "analyze_channels",
            "获客渠道：某段日期各渠道的打开次数、新用户、到店率",
            RangeArgs,
            WORKERS,
            _an_channels,
            permission=REPORTS,
        ),
        Tool(
            "analyze_forecast",
            "经营预测：未来几天每天的预测人次和经营收入（仅供参考）",
            ForecastArgs,
            WORKERS,
            _an_forecast,
            permission=REPORTS,
        ),
        Tool(
            "analyze_payback",
            "桌游回本：开业以来的采购成本、收入，回本最快和最慢的桌游",
            NoArgs,
            WORKERS,
            _an_payback,
            permission=REPORTS,
        ),
        Tool(
            "analyze_purchase",
            "采购建议：该补货、该新购、闲置可处理的桌游",
            NoArgs,
            WORKERS,
            _an_purchase,
            permission=REPORTS,
        ),
    )
}


@dataclass
class Outcome:
    result: Result | None
    outcome: str  # OK / DENIED / INVALID / ERROR
    reason: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # 参数哪里不对，交给模型改（S30）


def available(who: Subject, disabled: list[str], *, workbench: bool = False) -> list[Tool]:
    return [
        t
        for t in TOOLS.values()
        if t.name not in disabled and t.allowed(who) and (workbench or not t.workbench)
    ]


PROBLEMS_MAX = 5
# 这几类错误的说明里可能带着填错的内容，换成固定说法
_ECHOES = ("value_error", "assertion_error", "_parsing", "_invalid", "string_pattern_mismatch")
_ECHO_FREE = ("int_parsing", "float_parsing", "bool_parsing", "decimal_parsing")


def arg_problems(tool: Tool, args: dict[str, Any], e: ValidationError) -> list[str]:
    """告诉模型哪一项不对、允许什么；不回传填错的内容。"""
    if "__invalid__" in args:
        return ["参数不是完整的 JSON 对象，请重新发出"]
    out = []
    fields = tool.schema().get("properties", {})
    for x in e.errors(include_input=False, include_url=False)[:PROBLEMS_MAX]:
        where = ".".join(str(p)[:40] for p in x["loc"]) or "参数"
        kind = x["type"]
        if kind == "extra_forbidden":
            why = "不接受这个参数"
        elif kind == "missing":
            why = "必填，没有填"
        elif kind not in _ECHO_FREE and any(w in kind for w in _ECHOES):
            spec = fields.get(str(x["loc"][0]) if x["loc"] else "")
            want = f"，应为 {json.dumps(spec, ensure_ascii=False)[:300]}" if spec else ""
            why = f"格式或取值不符合要求{want}"
        else:
            why = x["msg"]
        out.append(f"{where}：{why}")
    return out


async def call(ctx: Ctx, name: str, args: dict[str, Any], disabled: list[str]) -> Outcome:
    """执行前按声明再检查一次（不信任模型）；参数不合法就拒绝，不猜。"""
    tool = TOOLS.get(name)
    if (
        tool is None
        or name in disabled
        or not tool.allowed(ctx.who)
        or (tool.workbench and ctx.session_id is None)
    ):
        return Outcome(None, "DENIED", "NO_SUCH_TOOL")
    try:
        parsed = tool.args.model_validate(args)
    except ValidationError as e:
        return Outcome(None, "INVALID", "BAD_ARGS", problems=arg_problems(tool, args, e))
    try:
        res = await tool.run(ctx, parsed)
        res = Result(res.card, scrub(res.for_model), res.error)
    except AppError as e:
        return Outcome(None, "ERROR", e.code)
    except Exception as e:
        # 一个工具出错不影响这一轮（S30）。错误正文可能带参数或资料，只记类型和位置
        tb = e.__traceback__
        while tb is not None and tb.tb_next is not None:
            tb = tb.tb_next
        where = f"{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}" if tb else ""
        log.error("agt_tool_crashed tool=%s error=%s at=%s", name, type(e).__name__, where)
        return Outcome(None, "ERROR", "INTERNAL")
    return Outcome(res, "OK" if res.error is None else "ERROR", res.error)


# S27d 工作台的工具在单独的文件里登记（放在最后：它要用到上面的定义）
from app.agt.service import wbtools  # noqa: E402, F401
