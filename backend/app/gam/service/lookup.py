"""从集石链接生成作品草稿（GAM-17，S19）：只读一款作品的详情页，不写库；店长在后台确认后按普通新增作品保存。

- 模式按对照表（gam.mechanic_alias，S28d）对到本店机制，推荐标签按人数、时长、难度、类别推断，
  大类按集石类别对应（S54），都只选在用的词；  对不上的集石模式原样返回给店长参考。
- 封面用集石 CDN 链接，简介照抄（用户 2026-12-09 确认已获授权）。
- 读取失败（网络、页面结构变化）时返回明确的错误，不影响手工填写。
"""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFound
from app.gam.adapters.gstone import (
    SITE,
    GstoneProvider,
    difficulty,
    game_id_from,
    gstone_provider,
    parse_page,
    tags,
)
from app.gam.category_defaults import GSTONE_CATEGORIES
from app.gam.models import CATEGORY, STAFF_TAG
from app.gam.schemas import TitleDraft
from app.gam.service.aliases import active_mechanics
from app.gam.service.catalog import list_terms


async def draft_from_gstone(
    session: AsyncSession, link: str, provider: GstoneProvider | None = None
) -> TitleDraft:
    game_id = game_id_from(link)
    if not game_id:
        raise AppError(
            "GAM_LOOKUP_LINK",
            "认不出集石链接：请粘贴形如 gstonegames.com/game/info-12345.html 的作品页链接",
        )
    try:
        page = await (provider or gstone_provider()).page(game_id)
    except httpx.HTTPError as exc:
        raise AppError("GAM_LOOKUP_UNAVAILABLE", "暂时连不上集石，请稍后再试或手工填写") from exc
    if page is None:
        raise NotFound("GAM_LOOKUP_NOT_FOUND", "集石上没有这款作品")
    g = parse_page(page, game_id)
    if not g:
        raise AppError("GAM_LOOKUP_PARSE", "集石页面读不出作品信息（页面可能改版了），请手工填写")
    diff = difficulty(g["level"])
    terms = [t for t in await list_terms(session) if t.active]
    mechanics = await active_mechanics(session, g["modes"])
    matched = set(mechanics.values())
    named = {STAFF_TAG: set(tags(g, diff))}
    named[CATEGORY] = {GSTONE_CATEGORIES[c] for c in g["categories"] if c in GSTONE_CATEGORIES}
    return TitleDraft(
        source_url=f"{SITE}/game/info-{game_id}.html",
        name=g["name"],
        aliases=[g["alias"]] if g["alias"] else [],
        min_players=g["min"],
        max_players=g["max"],
        best_players=g["best"],
        skip_players=g["skip"],
        duration_min=g["duration"],
        difficulty=diff,
        cover_url=g["cover"] or None,
        rules_summary=g["summary"] or None,
        publisher=g["publisher"] or None,
        term_ids=[t.id for t in terms if t.id in matched or t.name in named.get(t.kind, set())],
        unmatched_modes=[m for m in g["modes"] if m not in mechanics],
    )
