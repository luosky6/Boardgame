"""基础查询（RUL-08，S26）：选桌游、空桌、价格、营业时间。查现有数据，不调用模型、不落库。"""

import re
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import Forbidden
from app.core.store import current_store_id
from app.gam import service as gam
from app.gam.service import TitleBrief
from app.plt.service import audit, config
from app.rul.schemas import (
    BasicGame,
    BasicGames,
    BasicHome,
    BasicHours,
    BasicOut,
    BasicPrices,
    BasicQueryIn,
    BasicSettings,
    BasicTables,
    Condition,
    RelaxOption,
    TablesBySize,
    TitleRules,
)
from app.rul.service import kb, limits
from app.rul.service.intent import Intent, parse
from app.rul.service.settings import get_settings
from app.ses import service as ses
from app.txn import service as txn

SETTINGS_KEY = "rul.basic"
# "一小时左右"不是硬上限，放宽四分之一
MINUTES_SLACK = 1.25


async def get_basic_settings(session: AsyncSession) -> BasicSettings:
    value = await config.get(session, SETTINGS_KEY)
    return BasicSettings.model_validate(value) if value else BasicSettings()


async def put_basic_settings(
    session: AsyncSession, data: BasicSettings, *, actor: Principal
) -> BasicSettings:
    before = await get_basic_settings(session)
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
        action="rul.basic",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def _seated(session: AsyncSession, principal: Principal | None) -> bool:
    if principal is None or principal.user_id is None:
        return False
    return await ses.get_active_seat(session, principal.user_id) is not None


async def _can_ask(session: AsyncSession, principal: Principal | None) -> bool:
    """能不能问规则：和 /rul/ask 同一套条件（开启、在桌或店员、有已发布的资料）。"""
    if principal is None:
        return False
    games = await kb.list_games(session, principal)
    return games.enabled and bool(games.games)


async def home(session: AsyncSession, principal: Principal | None) -> BasicHome:
    conf = await get_basic_settings(session)
    return BasicHome(
        assistant_name=(await get_settings(session)).assistant_name,
        topics=conf.topics,
        shortcuts=[t for t in conf.shortcuts if t in conf.topics],
        seated=await _seated(session, principal),
        can_ask=await _can_ask(session, principal),
    )


async def title_rules(
    session: AsyncSession, title_id: uuid.UUID, principal: Principal | None
) -> TitleRules:
    conf = await get_settings(session)
    if not conf.enabled:
        return TitleRules(
            enabled=False,
            assistant_name=conf.assistant_name,
            edition_id=None,
            has_lesson=False,
            can_ask=False,
        )
    found = await kb.for_title(session, title_id)
    # 有几个版本都有资料时，本桌登记的那个优先
    if len(found) > 1 and principal and principal.user_id:
        here = {g.edition_id for g in (await kb.list_games(session, principal)).games if g.at_table}
        found.sort(key=lambda x: x[0] not in here)
    return TitleRules(
        enabled=True,
        assistant_name=conf.assistant_name,
        edition_id=found[0][0] if found else None,
        has_lesson=bool(found) and found[0][1],
        can_ask=await _can_ask(session, principal),
    )


# ---------- 各类查询 ----------


def _game(t: TitleBrief) -> BasicGame:
    return BasicGame(
        title_id=t.id,
        name=t.name,
        cover_url=t.cover_url,
        min_players=t.min_players,
        max_players=t.max_players,
        best_players=t.best_players,
        skip_players=t.skip_players,
        duration_min=t.duration_min,
        available_count=t.available_count,
    )


def _fits(t: TitleBrief, want: Intent, conf: BasicSettings) -> bool:
    if want.players and (
        not t.min_players <= want.players <= t.max_players or want.players in t.skip_players
    ):
        return False
    if want.minutes and t.duration_min > want.minutes * MINUTES_SLACK:
        return False
    easy = conf.beginner_max
    if want.level == "BEGINNER":
        return t.difficulty <= easy
    if want.level == "MEDIUM":
        return t.difficulty == easy + 1
    if want.level == "HARD":
        return t.difficulty > easy + 1
    return True


async def _catalog(session: AsyncSession) -> list[TitleBrief]:
    return await gam.search_titles(session, kind="BASE", include_upcoming=False, limit=5000)


async def _pick(
    session: AsyncSession, want: Intent, conf: BasicSettings, offset: int
) -> BasicGames:
    titles = await _catalog(session)
    if conf.on_shelf_only:
        titles = [t for t in titles if t.available_count > 0]
    fit = [t for t in titles if _fits(t, want, conf)]
    # 在架的在前，其次是正好适合这个人数的
    fit.sort(
        key=lambda t: (
            t.available_count == 0,
            bool(want.players) and want.players not in t.best_players,
            not t.staff_tags,
            -(t.rating_avg or 0),
            t.code,
        )
    )
    relax: list[RelaxOption] = []
    if not fit:
        given: list[tuple[Condition, Intent]] = []
        if want.level:
            given.append(("level", Intent("GAMES", want.players, want.minutes, None)))
        if want.minutes:
            given.append(("minutes", Intent("GAMES", want.players, None, want.level)))
        if want.players:
            given.append(("players", Intent("GAMES", None, want.minutes, want.level)))
        for drop, wider in given:
            if n := sum(1 for t in titles if _fits(t, wider, conf)):
                relax.append(RelaxOption(drop=drop, count=n))
    start = offset if offset < len(fit) else 0
    return BasicGames(
        items=[_game(t) for t in fit[start : start + conf.pick_count]],
        total=len(fit),
        next_offset=(start + conf.pick_count) if start + conf.pick_count < len(fit) else 0,
        players=want.players,
        minutes=want.minutes,
        level=want.level,
        relax=relax,
    )


async def _tables(session: AsyncSession) -> BasicTables:
    floor = await gam.floor(session)
    sizes: dict[int, int] = {}
    for t in floor.tables:
        if t.status == "FREE":
            sizes[t.capacity] = sizes.get(t.capacity, 0) + 1
    return BasicTables(
        free=floor.free,
        total=floor.total,
        sizes=[TablesBySize(capacity=c, free=n) for c, n in sorted(sizes.items())],
    )


async def _hours(session: AsyncSession) -> BasicHours:
    s = (await gam.floor(session)).store
    return BasicHours(
        open_today=s.open_today, opens_at=s.opens_at, closes_at=s.closes_at, open_now=s.open_now
    )


async def _prices(session: AsyncSession, conf: BasicSettings) -> BasicPrices | None:
    """店长没勾选的项目不返回，而不是只在前端隐藏。"""
    p = await txn.public_prices(session)
    if p is None:
        return None
    show = set(conf.price_fields)
    for row in p.rows:
        for rate in (row.workday, row.holiday):
            if rate and "HOURLY" not in show:
                rate.hourly_fen = None
            if rate and "CAP" not in show:
                rate.cap_fen = None
    return BasicPrices(
        today=p.today,
        rows=p.rows,
        start_minutes=p.start_minutes if "START" in show and p.start_minutes else None,
        overtime=p.overtime if "OVERTIME" in show else None,
        note=conf.price_note or None,
    )


def _norm(s: str) -> str:
    return re.sub(r"[\s:：·・\-—()（）]+", "", s).lower()


async def _mentioned(session: AsyncSession, text: str) -> TitleBrief | None:
    """话里提到的桌游，取名字最长的一款；一个字的名字容易误认，不算。"""
    said = _norm(text)
    hit = [t for t in await _catalog(session) if len(_norm(t.name)) > 1 and _norm(t.name) in said]
    return max(hit, key=lambda t: len(t.name), default=None)


async def query(
    session: AsyncSession, data: BasicQueryIn, *, principal: Principal | None, network: str
) -> BasicOut:
    conf = await get_basic_settings(session)
    can_ask = await _can_ask(session, principal)
    if data.topic:
        want = Intent(data.topic, data.players, data.minutes, data.level)
    else:
        want = parse(data.text, strict=can_ask)
        if can_ask and (want.topic is None or want.topic not in conf.topics):
            return BasicOut(kind="ASK_RULES")  # 交给规则问答，由它自己限次数

    who = (
        f"user:{principal.user_id}"
        if principal and principal.user_id
        else f"visitor:{network}:{data.visitor or ''}"
    )
    limits.check({who: conf.per_user_minute, f"net:{network}": conf.per_network_minute})

    if want.topic and want.topic not in conf.topics:
        if data.topic:
            raise Forbidden("RUL_BASIC_OFF", "门店没有开放这项查询")
        return BasicOut(kind="UNKNOWN")
    if want.topic == "TABLES":
        return BasicOut(kind="TABLES", tables=await _tables(session))
    if want.topic == "HOURS":
        return BasicOut(kind="HOURS", hours=await _hours(session))
    if want.topic == "PRICES":
        return BasicOut(kind="PRICES", prices=await _prices(session, conf))
    if want.topic == "GAMES" and (want.filtered or data.browse):
        return BasicOut(kind="GAMES", games=await _pick(session, want, conf, data.offset))
    title = None if data.topic else await _mentioned(session, data.text)
    if want.about_rules or title:
        return BasicOut(
            kind="RULES_LOCKED" if want.about_rules else "TITLE",
            title=_game(title) if title else None,
            seated=await _seated(session, principal),
        )
    return BasicOut(kind="GAME_FORM" if want.topic == "GAMES" else "UNKNOWN")
