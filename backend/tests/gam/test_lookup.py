"""S19 从集石链接填表（GAM-17）：解析作品页、机制和推荐标签对到在用的词、错误提示、权限。"""

import pytest

from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam.adapters.gstone import MockProvider, game_id_from
from app.gam.service import aliases, lookup
from tests.gam.helpers import CLERK, MANAGER, make_world
from tests.plt.helpers import client


def test_link_formats():
    """S19-AC-01：电脑版、手机版链接和纯编号都认；别的网址不认。"""
    assert game_id_from("https://www.gstonegames.com/game/info-12345.html") == "12345"
    assert game_id_from(" www.gstonegames.com/game/info-7-2.html ") == "7"
    assert game_id_from("https://m.gstonegames.com/game/info-88.html?from=share") == "88"
    assert game_id_from("12345") == "12345"
    assert game_id_from("https://boardgamegeek.com/boardgame/13") is None


async def test_draft_fills_form():
    """S19-AC-02：草稿带名称、英文别名、人数、时长、难度、封面、简介；机制和推荐标签只选在用的词，对不上的模式列出来。"""
    w = await make_world()
    async with UnitOfWork() as s:
        await aliases.load_defaults(s, actor=MANAGER)
    async with UnitOfWork() as s:
        d = await lookup.draft_from_gstone(
            s, "https://www.gstonegames.com/game/info-1.html", MockProvider()
        )
    assert (d.name, d.aliases, d.min_players, d.max_players) == ("示例桌游", ["Sample Game"], 2, 5)
    assert set(d.best_players) <= set(range(2, 6)) and d.best_players and d.skip_players == []
    assert (d.duration_min, d.difficulty, d.publisher) == (60, 2, "示例出版社")
    assert d.cover_url == "https://oss.gstonegames.com/static/image/sample.jpg"
    assert d.rules_summary == "这是一款示例桌游。\n用来演示从集石填表。"
    assert set(d.term_ids) == {w.terms["合作"], w.terms["新手友好"]}
    assert d.unmatched_modes == ["骰子", "太空"]
    assert d.source_url == "https://www.gstonegames.com/game/info-1.html"


async def test_errors():
    """S19-AC-03：链接认不出、作品不存在时给出明确错误，不写库。"""
    await make_world()
    async with UnitOfWork() as s:
        with pytest.raises(AppError) as e:
            await lookup.draft_from_gstone(s, "https://example.com/x", MockProvider())
        assert e.value.code == "GAM_LOOKUP_LINK"
        with pytest.raises(AppError) as e:
            await lookup.draft_from_gstone(s, "404", MockProvider())
        assert e.value.code == "GAM_LOOKUP_NOT_FOUND"


async def test_http_permission(monkeypatch):
    """S19-AC-04：要 gam.catalog.manage；店员不能用。"""
    monkeypatch.setattr(get_settings(), "game_lookup_provider", "mock")
    await make_world()
    async with client(principal=MANAGER) as m:
        r = await m.post("/api/v1/gam/titles/draft-from-gstone", json={"link": "12345"})
        assert r.status_code == 200 and r.json()["name"] == "示例桌游"
    async with client(principal=CLERK) as c:
        r = await c.post("/api/v1/gam/titles/draft-from-gstone", json={"link": "12345"})
        assert r.status_code == 403
