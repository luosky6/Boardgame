"""S26：基础查询接口（RUL-08）。"""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.agt.models import AgtCostLedger
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam import service as gam
from app.gam.schemas import CopyIn, EditionIn
from app.plt.models import AuditLog
from app.rul.adapters.llm import mock
from app.rul.models import QaMessage
from app.rul.schemas import BasicQueryIn, BasicSettings
from app.rul.service import basic, kb, limits
from app.ses import service as ses
from app.ses.schemas import RemoveIn
from app.txn.schemas import PricingVersionIn, PublishIn
from app.txn.service import pricing
from tests.gam.helpers import MANAGER, make_world, title_in
from tests.plt.helpers import client, count
from tests.rul.helpers import ask, configure, seat, setup
from tests.ses.helpers import CLERK, customer, make_tables
from tests.txn.helpers import config as price_config
from tests.txn.helpers import setup_pricing


@pytest.fixture(autouse=True)
def _limits():
    limits.reset()


async def q(text="", *, by: Principal | None = None, network="1.1.1.1", **kw):
    async with UnitOfWork() as s:
        return await basic.query(s, BasicQueryIn(text=text, **kw), principal=by, network=network)


async def conf(**kw):
    async with UnitOfWork() as s:
        await basic.put_basic_settings(s, BasicSettings(**kw), actor=MANAGER)


async def add(world, name, *, stock=True, **kw):
    """一款桌游；stock=False 时没有在架的盒子。"""
    async with UnitOfWork() as s:
        t = await gam.create_title(s, title_in(name, **kw), actor=MANAGER)
        if stock:
            ed = await gam.create_edition(
                s, EditionIn(title_id=t.id, name="中文版", language="中文"), actor=MANAGER
            )
            shelf = world.shelves["R001-L01"]
            await gam.create_copies(
                s, CopyIn(edition_id=ed.id, home_shelf_zone_id=shelf), actor=MANAGER
            )
    return t


async def test_home_without_login():
    """AC-01：没登录、没入桌能看到四类查询，不能问规则。"""
    await setup()
    async with client(principal=None) as c:
        r = await c.get("/api/v1/rul/basic")
        assert r.status_code == 200
        body = r.json()
        assert body["topics"] == ["GAMES", "TABLES", "PRICES", "HOURS"]
        assert body["shortcuts"] == ["GAMES", "TABLES", "PRICES"]
        assert not body["can_ask"] and not body["seated"]
        r = await c.post("/api/v1/rul/basic/query", json={"topic": "TABLES"})
        assert r.json()["tables"]["free"] == 1  # T001 有人
        assert (await c.post("/api/v1/rul/basic/query", json={})).status_code == 422


async def test_visitor_cannot_ask_rules():
    """AC-02、AC-03、AC-10：未入桌的人问不了规则，也不产生模型调用和问答记录。"""
    st = await setup()
    bob = await customer("bob")
    with pytest.raises(AppError) as e:
        await ask(st, "风暴后退几格", by=bob)
    assert e.value.code == "RUL_NOT_SEATED"
    out = await q("星港商人的规则怎么玩", by=bob)
    assert out.kind == "RULES_LOCKED" and out.title.name == "星港商人" and not out.seated
    assert (await q("星港商人", by=bob)).kind == "TITLE"
    assert (await q("今天天气怎么样", by=bob)).kind == "UNKNOWN"
    for text in ("推荐桌游", "4个人", "有空桌吗", "怎么收费", "几点关门"):
        await q(text)
    assert mock.calls == []
    assert await count(QaMessage) == 0 and await count(AgtCostLedger) == 0


async def test_seated_rule_question_goes_to_rules():
    """AC-08：在桌的人带人数、多久的句子交给规则问答；明显的门店问题直接回答。"""
    st = await setup()
    async with UnitOfWork() as s:
        assert (await basic.home(s, st.alice)).can_ask
    assert (await q("4 个人时一局要多久", by=st.alice)).kind == "ASK_RULES"
    assert (await q("还有空桌吗", by=st.alice)).kind == "TABLES"
    assert (await q("4 个人时一局要多久", by=await customer("bob"))).kind == "GAMES"


async def test_disabled_rules_keep_basic():
    """规则问答停用时基础查询照常；在桌的人问规则也不会被转去问答。"""
    st = await setup()
    await configure(enabled=False)
    async with UnitOfWork() as s:
        home = await basic.home(s, st.alice)
    assert home.topics and home.seated and not home.can_ask
    out = await q("风暴规则怎么算", by=st.alice)
    assert out.kind == "RULES_LOCKED" and out.seated


async def test_pick_games():
    """AC-04：按人数、时长、难度找；在架的在前；换一批；只列基础版。"""
    await make_tables()
    w = await make_world()
    base = {"min_players": 2, "max_players": 5, "duration_min": 60, "difficulty": 2}
    await add(w, "不在架", stock=False, **base)
    await add(w, "合适甲", **base)
    await add(w, "合适乙", **base | {"duration_min": 75})
    await add(w, "太长", **base | {"duration_min": 120})
    await add(w, "太难", **base | {"difficulty": 4})
    await add(w, "人不够", **base | {"max_players": 3})
    out = (await q("4 个人，一小时左右，有新手")).games
    assert [g.name for g in out.items] == ["合适甲", "合适乙", "不在架"]
    assert (out.players, out.minutes, out.level, out.total) == (4, 60, "BEGINNER", 3)
    assert out.items[2].available_count == 0 and out.next_offset == 0
    await conf(pick_count=1, on_shelf_only=True)
    out = (await q(topic="GAMES", players=4, minutes=60, level="BEGINNER")).games
    assert [g.name for g in out.items] == ["合适甲"] and out.total == 2 and out.next_offset == 1
    out = (await q(topic="GAMES", players=4, minutes=60, level="BEGINNER", offset=1)).games
    assert [g.name for g in out.items] == ["合适乙"] and out.next_offset == 0
    assert (await q(topic="GAMES")).kind == "GAME_FORM"
    assert (await q(topic="GAMES", browse=True)).games.total == 5


async def test_pick_nothing_says_what_to_relax():
    """AC-05：没有结果时只说放宽哪一项会有，不列不符合的。"""
    await make_tables()
    w = await make_world()
    await add(w, "短而难", min_players=2, max_players=4, duration_min=30, difficulty=5)
    out = (await q(topic="GAMES", players=4, minutes=30, level="BEGINNER")).games
    assert out.items == [] and out.total == 0
    assert [(r.drop, r.count) for r in out.relax] == [("level", 1)]


async def test_tables_and_hours_match_floor():
    """AC-06"""
    st = await setup()
    async with UnitOfWork() as s:
        floor = await gam.floor(s)
    t = (await q("有空桌吗", by=st.alice)).tables
    assert (t.free, t.total) == (floor.free, floor.total)
    assert sum(x.free for x in t.sizes) == floor.free
    h = (await q("几点关门", by=st.alice)).hours
    assert (h.opens_at, h.closes_at, h.open_now) == (
        floor.store.opens_at,
        floor.store.closes_at,
        floor.store.open_now,
    )


async def test_prices_follow_published_version_and_settings():
    """AC-07、AC-12：价格来自当前生效版本；没勾选的项目不返回。"""
    await setup_pricing()
    p = (await q("怎么收费")).prices
    assert len(p.rows) == 1
    assert (p.rows[0].workday.hourly_fen, p.rows[0].workday.cap_fen) == (1000, 5000)
    assert p.rows[0].holiday.cap_fen == 6000
    assert p.start_minutes is None and p.overtime is None and p.note is None
    await conf(price_fields=["HOURLY", "START", "OVERTIME"], price_note="会员优惠以前台为准")
    p = (await q("怎么收费")).prices
    assert p.rows[0].workday.cap_fen is None and p.rows[0].workday.hourly_fen == 1000
    assert p.start_minutes == 60 and (p.overtime.mode, p.overtime.fen) == ("HOURLY", 3000)
    assert p.note == "会员优惠以前台为准"
    # 换一个价格版本，立即跟着变
    async with UnitOfWork() as s:
        (row,) = await pricing.list_versions(s)
        type_id = next(iter(row.config.rates["WORKDAY"]))
        new = price_config(type_id)
        new.rates["WORKDAY"][type_id].hourly_fen = 1500
        v = await pricing.create_version(
            s, PricingVersionIn(name="新价格", config=new), actor=MANAGER
        )
        await pricing.publish_version(
            s, v.id, PublishIn(effective_from=clock.now(), version=v.version), actor=MANAGER
        )
    assert (await q("怎么收费")).prices.rows[0].workday.hourly_fen == 1500


async def test_no_price_version():
    await make_tables()
    out = await q("怎么收费")
    assert out.kind == "PRICES" and out.prices is None


async def test_left_table_keeps_basic_only():
    """AC-09：没有在桌的顾客（离桌后也是）只剩基础查询。"""
    st = await setup()
    async with UnitOfWork() as s:
        mine = await ses.get_active_seat(s, st.alice.user_id)
        await ses.remove_seats(s, RemoveIn(seat_ids=[mine.seat_id], reason="测试离桌"), actor=CLERK)
    with pytest.raises(AppError):
        await ask(st, "风暴后退几格")
    assert (await q("还有空桌吗", by=st.alice)).kind == "TABLES"
    async with UnitOfWork() as s:
        assert not (await basic.home(s, st.alice)).can_ask


async def test_limits():
    """AC-11：每人、同一网络两层上限；规则提问不受影响；一分钟后恢复。"""
    st = await setup()
    await conf(per_user_minute=2, per_network_minute=10)
    for _ in range(2):
        await q(topic="HOURS", by=st.alice)
    with pytest.raises(AppError) as e:
        await q(topic="HOURS", by=st.alice)
    assert (e.value.code, e.value.status_code) == ("RUL_BASIC_TOO_MANY", 429)
    assert (await q("风暴后退几格", by=st.alice)).kind == "ASK_RULES"
    assert (await ask(st, "风暴后退几格")).id  # 走到了规则问答，没被基础查询的上限挡住
    for i in range(8):  # 换访客编号绕不过同一网络的上限
        await q(topic="HOURS", visitor=f"v{i}")
    with pytest.raises(AppError):
        await q(topic="HOURS", visitor="v9")
    await q(topic="HOURS", visitor="v9", network="2.2.2.2")
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=1)))
    await q(topic="HOURS", by=st.alice)


async def test_network_ignores_forged_forwarded_for():
    """客户端自己填的 X-Forwarded-For 不能绕过上限：只认 Nginx 加在最后的那个。"""
    await make_tables()
    await conf(per_network_minute=10)
    async with client(principal=None) as c:
        codes = [
            (
                await c.post(
                    "/api/v1/rul/basic/query",
                    json={"topic": "HOURS", "visitor": f"v{i}"},
                    headers={"X-Forwarded-For": f"9.9.9.{i}, 3.3.3.3"},
                )
            ).status_code
            for i in range(11)
        ]
    assert codes == [200] * 10 + [429]


async def test_topic_off_and_audit():
    """AC-12：关闭的类别不出现，直接调用也不回答；写审计。"""
    await make_tables()
    await conf(topics=["TABLES"], shortcuts=["TABLES"])
    async with UnitOfWork() as s:
        assert (await basic.home(s, None)).topics == ["TABLES"]
        log = await s.scalar(select(AuditLog).where(AuditLog.action == "rul.basic"))
        assert log is not None and log.after["topics"] == ["TABLES"]
    with pytest.raises(AppError) as e:
        await q(topic="PRICES")
    assert e.value.code == "RUL_BASIC_OFF"
    assert (await q("怎么收费")).kind == "UNKNOWN"


async def test_settings_need_permission_and_validate():
    st = await setup()
    body = BasicSettings().model_dump(mode="json")
    h = {"Idempotency-Key": "k1"}
    url = "/api/v1/rul/basic/settings"
    async with client(principal=st.alice) as c:
        assert (await c.get(url)).status_code == 403
        assert (await c.put(url, json=body, headers=h)).status_code == 403
    async with client(principal=MANAGER) as c:
        assert (await c.put(url, json=body, headers=h)).status_code == 200
        bad = body | {"topics": ["TABLES"], "shortcuts": ["PRICES"]}
        assert (await c.put(url, json=bad, headers={"Idempotency-Key": "k2"})).status_code == 422


async def test_other_table_can_ask():
    """另一桌的顾客同样能问规则（can_ask 不看桌上有没有登记桌游）。"""
    st = await setup()
    carol = await seat("carol", st.tables, "T002")
    async with UnitOfWork() as s:
        assert (await basic.home(s, carol)).can_ask


async def test_pick_by_best_and_missing_counts():
    """GAM-01：不支持这个人数的不列；同样在架时，最佳人数对得上的在前。"""
    await make_tables()
    w = await make_world()
    base = {"min_players": 2, "max_players": 5, "duration_min": 60, "difficulty": 2}
    await add(w, "也能玩", **base)
    await add(w, "四人最好", **base | {"best_players": [4]})
    await add(w, "不能四人", **base | {"skip_players": [4]})
    out = (await q(topic="GAMES", players=4, minutes=60, level="BEGINNER")).games
    assert [g.name for g in out.items] == ["四人最好", "也能玩"]


async def test_title_rules_for_detail_page():
    """桌游详情：没登录也知道有没有规则；没资料、没入桌、停用各有说法。"""
    st = await setup()
    async with UnitOfWork() as s:
        game = (await kb.list_games(s, st.alice)).games[0]
    other = uuid.uuid4()
    async with client(principal=None) as c:
        r = await c.get(f"/api/v1/rul/basic/titles/{game.title_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["enabled"] and body["edition_id"] == str(game.edition_id)
        assert body["has_lesson"] == game.has_lesson and not body["can_ask"]
        none = (await c.get(f"/api/v1/rul/basic/titles/{other}")).json()
        assert none["edition_id"] is None and not none["has_lesson"]
    async with UnitOfWork() as s:
        assert (await basic.title_rules(s, game.title_id, st.alice)).can_ask
    await configure(enabled=False)
    async with UnitOfWork() as s:
        off = await basic.title_rules(s, game.title_id, st.alice)
    assert not off.enabled and off.edition_id is None and not off.can_ask
