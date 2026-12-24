"""S24a 规则助手：提问、费用、权限、发布、清理。"""

import asyncio
import logging
import uuid

import pytest
from sqlalchemy import func, select

from app.agt.models import STORE_KEY, AgtDailyCost
from app.agt.schemas import AgtSettings
from app.agt.service import settings as agt_settings
from app.core import db
from app.core.config import Settings, get_settings
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.schemas import PlaceIn
from app.ops.models import ServiceTicket
from app.plt.dispatcher import Dispatcher
from app.plt.models import Outbox
from app.rul import hooks as _hooks  # noqa: F401 — 订阅 USER_DELETED
from app.rul.adapters import embedder
from app.rul.adapters.llm import LlmError, mock
from app.rul.models import QaMessage, QaSession, RuleKb
from app.rul.schemas import RuleFeedbackIn
from app.rul.service import ask as service
from app.rul.service import kb as kbs
from app.rul.service.retrieval import clear_cache, load_index
from tests.gam.helpers import MANAGER, make_copy
from tests.iam.helpers import login, make_staff
from tests.plt.helpers import client
from tests.rul.helpers import (
    STORM,
    ask,
    configure,
    draft,
    publish,
    reply,
    seat,
    setup,
)
from tests.ses.helpers import CLERK, customer, error, outcome
from tests.ses.helpers import advance as later


@pytest.fixture(autouse=True)
def _mock_embedder(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(get_settings(), "rules_embed_model_dir", "mock")
    clear_cache()
    yield
    mock.reset()


async def cost() -> tuple[int, int]:
    async with UnitOfWork() as s:
        row = (
            await s.scalars(select(AgtDailyCost).where(AgtDailyCost.subject_key == STORE_KEY))
        ).one()
        return row.reserved_micro, row.settled_micro


async def rows() -> list[QaMessage]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(QaMessage).order_by(QaMessage.created_at)))


NONE = {"reason": "NOT_IN_RULES", "answer": "不可以这样做", "cites": []}


# ---------- AC-01、12：入口与回答 ----------


async def test_ask_from_table():
    st = await setup()
    async with client(st.alice) as c:
        games = (await c.get("/api/v1/rul/games")).json()
        assert games["enabled"] and games["default_edition_id"] == str(st.edition.id)
        mock.replies = [STORM]
        r = await c.post(
            "/api/v1/rul/ask",
            json={"edition_id": str(st.edition.id), "question": "遇到风暴会怎样？"},
            headers={"Idempotency-Key": "k1"},
        )
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["result"] == "ANSWERED" and out["cites"] == ["规则书第 4 页"]
        assert out["suggest_ticket"] is None
        assert "quote" not in r.text and out["conclusion"] and out["details"] == []
        chat = (await c.get(f"/api/v1/rul/sessions/{out['session_id']}")).json()
        assert [m["id"] for m in chat["messages"]] == [out["id"]]


async def test_default_game():
    """桌上另有一款没有资料的（例如扩展）：默认仍是有资料的那款；两款都有资料就让人选。"""
    st = await setup()
    _, ed, other = await make_copy(st.world, "别的桌游")
    async with UnitOfWork() as s:
        await gam.place(s, other.id, PlaceIn(table_id=st.tables.ids["T001"]), actor=CLERK)
        out = await kbs.list_games(s, st.alice)
    assert out.default_edition_id == st.edition.id and out.missing == ["别的桌游"]
    await publish((await draft(ed.code, name="别的桌游")).id)
    async with UnitOfWork() as s:
        out = await kbs.list_games(s, st.alice)
    assert out.default_edition_id is None and out.missing == []
    assert [g.at_table for g in out.games] == [True, True]


async def test_staff_can_look_up_by_table():
    """店员不在桌：不带桌位时没有默认；带桌位时默认是那张桌的桌游。顾客传别的桌无效。"""
    st = await setup(assistant_name="小桌")
    _, staff = await make_staff("dave")
    async with UnitOfWork() as s:
        out = await kbs.list_games(s, staff)
        assert out.assistant_name == "小桌" and out.default_edition_id is None and out.games
        t1, t2 = st.tables.ids["T001"], st.tables.ids["T002"]
        assert (await kbs.list_games(s, staff, t1)).default_edition_id == st.edition.id
        assert (await kbs.list_games(s, st.alice, t2)).default_edition_id == st.edition.id


async def test_disabled_or_no_kb():
    st = await setup()
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, st.kb.id)
        kb.status = "RETIRED"
    async with UnitOfWork() as s:
        assert (await kbs.list_games(s, st.alice)).games == []
    assert (await error(ask(st, "风暴"))).code == "RUL_NO_KB"
    await configure(enabled=False)
    async with UnitOfWork() as s:
        assert not (await kbs.list_games(s, st.alice)).enabled
    assert (await error(ask(st, "风暴"))).code == "RUL_DISABLED"
    assert mock.calls == []


# ---------- AC-02：权限 ----------


async def test_access():
    st = await setup()
    mock.replies = [STORM, STORM]
    out = await ask(st, "风暴会怎样")
    bob = await customer("bob")
    assert (await error(ask(st, "风暴", by=bob))).code == "RUL_NOT_SEATED"
    carol = await seat("carol", st.tables)
    assert (
        await error(ask(st, "风暴", by=carol, session_id=out.session_id))
    ).code == "RUL_SESSION_NOT_FOUND"
    for path in (f"/api/v1/rul/sessions/{out.session_id}",):
        async with client(carol) as c:
            assert (await c.get(path)).status_code == 404
    async with client(carol) as c:
        r = await c.post(
            f"/api/v1/rul/messages/{out.id}/feedback",
            json={"helpful": False},
            headers={"Idempotency-Key": "f"},
        )
        assert r.status_code == 404
        assert (await c.get("/api/v1/rul/settings")).status_code == 403
    assert len(mock.calls) == 1
    # 店员不要求在桌，也不占桌位次数
    _, staff = await make_staff("dave")
    await ask(st, "风暴后退几格", by=staff)
    assert (await rows())[-1].table_id is None


# ---------- AC-03、04：资料、兜底、固定话术 ----------


async def test_material_contains_patch():
    st = await setup()
    await ask(st, "停靠费是多少")
    first = mock.calls[0][0]
    assert "停靠费改为 3 枚金币" in first and "这张卡还没有核对" not in first


async def test_fallback_and_fixed_text():
    st = await setup()
    mock.replies = [NONE, STORM]
    out = await ask(st, "风暴会怎样")
    assert out.result == "ANSWERED" and len(mock.calls) == 2
    assert (await rows())[0].fallback
    mock.reset()
    mock.replies = [NONE, NONE, STORM]
    out = await ask(st, "能不能拆掉灯塔")
    assert out.result == "NOT_IN_RULES" and len(mock.calls) == 2
    assert out.answer == service.FIXED["NOT_IN_RULES"] and "不可以" not in out.answer
    assert out.suggest_ticket == "RULES"


async def test_no_fallback_for_off_topic_and_teaching():
    st = await setup()
    mock.replies = [{"reason": "OFF_TOPIC", "answer": "可以退款"}]
    out = await ask(st, "桌费能退吗")
    assert out.result == "OFF_TOPIC" and "退款" not in out.answer and len(mock.calls) == 1
    out = await ask(st, "教我们玩吧")
    assert out.result == "TEACH" and out.suggest_ticket == "TEACH" and len(mock.calls) == 1


async def test_invalid_answers_never_shown():
    """AC-05"""
    st = await setup()
    mock.replies = [reply("会丢货物。", ("S04", "但会丢失货物")), "{残缺"]
    out = await ask(st, "风暴会怎样")
    assert out.result == "NOT_IN_RULES" and "丢货物" not in out.answer


async def test_follow_up_uses_history():
    st = await setup()
    mock.replies = [STORM, STORM]
    first = await ask(st, "风暴会怎样")
    await ask(st, "那货物呢", session_id=first.session_id)
    system, user = mock.calls[1]
    assert "风暴会怎样" in user and "[S04]" in system
    assert (await rows())[1].follow_up


# ---------- AC-19~21、23、24：对话体验 ----------


async def test_starters():
    """AC-19：易错点在前，最多 3 条；没有写常问问题的给空列表。"""
    st = await setup()
    async with UnitOfWork() as s:
        (game,) = (await kbs.list_games(s, st.alice)).games
    assert game.starters == ["停靠费是多少", "风暴会丢货物吗", "获胜条件是什么"]
    await publish((await draft(st.edition.code, questions=[])).id)
    async with UnitOfWork() as s:
        assert (await kbs.list_games(s, st.alice)).games[0].starters == []


async def test_related_skips_question_already_answered():
    """AC-20：引用了补丁卡，就不再推荐这张卡对应的问题"""
    st = await setup()
    async with UnitOfWork() as s:
        index = await load_index(s, await s.get_one(RuleKb, st.kb.id))
    assert "停靠费是多少" in index.related(["S03"], [], [])
    assert "停靠费是多少" not in index.related(["S03", "P01"], ["S03"], ["停靠要给多少钱"])
    # 前几轮答过的也不再推荐
    assert "停靠费是多少" not in index.related([], ["S03"], [], ["P01"])


async def test_related_questions_cost_nothing():
    """AC-20"""
    st = await setup()
    mock.replies = [STORM]
    out = await ask(st, "风暴后退几格？")
    assert out.related[0] == "风暴会丢货物吗" and len(out.related) <= 2
    assert "风暴后退几格" not in out.related and len(mock.calls) == 1
    # 复用旧回答时一样有
    assert (await ask(st, "风暴后退几格")).related == out.related
    mock.reset()
    mock.replies = [NONE, NONE]
    out = await ask(st, "停靠费能赊账吗")
    assert out.result == "NOT_IN_RULES" and "停靠费是多少" in out.related
    assert len(mock.calls) == 2
    mock.replies = [{"reason": "OFF_TOPIC"}]
    assert (await ask(st, "桌费能退吗")).related == []


async def test_feedback_reason():
    """AC-21"""
    st = await setup()
    mock.replies = [STORM]
    out = await ask(st, "风暴会怎样")
    url = f"/api/v1/rul/messages/{out.id}/feedback"
    async with client(st.alice) as c:

        async def send(key: str, **body: object):  # type: ignore[no-untyped-def]
            return await c.post(url, json=body, headers={"Idempotency-Key": key})

        assert (await send("1", helpful=False)).json()["feedback_reason"] is None
        r = await send("2", helpful=False, reason="MISMATCH")
        assert r.json()["feedback_reason"] == "MISMATCH"
        assert (await send("3", helpful=False)).json()["feedback_reason"] == "MISMATCH"
        assert (await send("4", helpful=True, reason="MISMATCH")).status_code == 422
        r = (await send("5", helpful=True)).json()
        assert r["helpful"] is True and r["feedback_reason"] is None


async def test_teaching_reply():
    """AC-23"""
    st = await setup()
    out = await ask(st, "教我们玩")
    assert out.suggest_ticket == "TEACH" and "准备" not in out.answer and mock.calls == []


async def test_entries():
    """AC-24：只能看自己回答引用的条目；依据标亮；勘误排在前面。"""
    st = await setup()
    mock.replies = [STORM, reply("付给码头主人。", ("P01", "停靠费改为 3 枚金币")), NONE, NONE]
    storm = await ask(st, "风暴会怎样")
    fee = await ask(st, "停靠费是多少")
    none = await ask(st, "能不能拆掉灯塔")
    carol = await seat("carol", st.tables)
    async with client(st.alice) as c:
        (e,) = (await c.get(f"/api/v1/rul/messages/{storm.id}/entries")).json()
        assert (e["label"], e["title"], e["notes"]) == ("规则书第 4 页", "风暴", [])
        assert e["original"] is None
        assert "".join(s["text"] for s in e["segments"]) == (
            "掷出风暴时，所有船只后退 4 格，但不会丢失货物。"
        )
        assert [s["text"] for s in e["segments"] if s["marked"]] == ["所有船只后退 4 格"]
        # 只引用了勘误：给出它挂靠的小节，勘误标为依据
        (e,) = (await c.get(f"/api/v1/rul/messages/{fee.id}/entries")).json()
        assert e["title"] == "停靠费"
        assert [(n["kind"], n["marked"]) for n in e["notes"]] == [("ERRATA", True)]
        assert (await c.get(f"/api/v1/rul/messages/{none.id}/entries")).json() == []
    async with client(carol) as c:
        assert (await c.get(f"/api/v1/rul/messages/{storm.id}/entries")).status_code == 404


# ---------- AC-07、09：费用 ----------


async def test_budget_allows_only_one_of_two():
    st = await setup()
    bob = await seat("bob", st.tables)
    mock.replies = [STORM]
    await ask(st, "风暴会怎样")
    reserve = (await rows())[0].reserved_micro
    _, spent = await cost()
    async with UnitOfWork() as s:
        await agt_settings.put_settings(
            s, AgtSettings(store_daily_micro=spent + reserve + reserve // 2), actor=MANAGER
        )
    gate = asyncio.Event()

    async def wait() -> None:
        await gate.wait()

    mock.reset()
    mock.on_call, mock.replies = wait, [STORM, STORM]
    a = asyncio.create_task(outcome(ask(st, "风暴后退几格")))
    b = asyncio.create_task(outcome(ask(st, "风暴丢货物吗", by=bob)))
    done, _ = await asyncio.wait({a, b}, return_when=asyncio.FIRST_COMPLETED, timeout=10)
    gate.set()
    await asyncio.gather(a, b)
    assert len(done) == 1 and len(mock.calls) == 1
    reserved, total = await cost()
    assert reserved == 0 and total <= spent + reserve + reserve // 2


async def test_failure_settles_cost_and_offers_staff():
    st = await setup()
    mock.replies = [LlmError("超时", billable=True)]
    out = await ask(st, "风暴会怎样")
    assert out.result == "ERROR" and out.suggest_ticket == "RULES" and len(mock.calls) == 1
    reserved, billed = await cost()
    assert reserved == 0 and 0 < billed <= (await rows())[0].reserved_micro
    mock.replies = [LlmError("402", billable=False)]
    await ask(st, "风暴后退几格")
    assert await cost() == (0, billed)
    # 失败的回答不会被复用
    mock.replies = [STORM]
    assert (await ask(st, "风暴会怎样")).result == "ANSWERED"


async def test_interrupted_question_is_swept(monkeypatch: pytest.MonkeyPatch):
    st = await setup()

    async def killed(_: uuid.UUID) -> None:
        """进程突然中断时来不及收尾（普通异常会马上收尾，S30-AC-07）。"""

    monkeypatch.setattr(service, "_abandon", killed)

    async def crash() -> None:
        raise RuntimeError("进程中断")

    mock.on_call = crash
    with pytest.raises(RuntimeError):
        await ask(st, "风暴会怎样", key="k")
    reserved, _ = await cost()
    assert reserved > 0
    assert (await error(ask(st, "风暴会怎样", key="k"))).code == "RUL_IN_PROGRESS"
    later(6)
    async with UnitOfWork() as s:
        assert await service.sweep(s) == 1
    assert await cost() == (0, reserved)
    assert (await ask(st, "风暴会怎样", key="k")).result == "ERROR"


async def test_rate_limits():
    st = await setup(per_user_10min=2, per_table_day=3)
    bob = await seat("bob", st.tables)
    await ask(st, "教我们玩")
    await ask(st, "教我们玩")
    assert (await error(ask(st, "教我们玩"))).code == "RUL_TOO_MANY"
    await ask(st, "教我们玩", by=bob)
    assert (await error(ask(st, "风暴后退几格", by=bob))).code == "RUL_TABLE_LIMIT"
    later(11)
    assert (await error(ask(st, "风暴后退几格"))).code == "RUL_TABLE_LIMIT"


async def test_connection_released_while_waiting():
    """等模型时不能占着数据库连接（含鉴权依赖用的那个）。"""
    st = await setup()
    seen = []

    async def look() -> None:
        seen.append(db.get_engine().pool.checkedout())  # type: ignore[attr-defined]

    mock.on_call, mock.replies = look, [STORM]
    async with client(None) as c:
        token = (await login("alice")).token
        r = await c.post(
            "/api/v1/rul/ask",
            json={"edition_id": str(st.edition.id), "question": "风暴会怎样"},
            headers={"Idempotency-Key": "k", "Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 200, r.text
    assert seen == [0]


# ---------- AC-08：幂等与复用 ----------


async def test_idempotent_and_reuse():
    st = await setup()
    mock.replies = [STORM]
    first = await ask(st, "风暴会怎样？", key="k")
    assert (await ask(st, "风暴会怎样？", key="k")).id == first.id
    assert (await error(ask(st, "别的问题", key="k"))).code == "PLT_IDEMPOTENCY_CONFLICT"
    again = await ask(st, "风暴 会怎样")
    assert again.id != first.id and again.answer == first.answer and len(mock.calls) == 1
    # 反馈"答得不对"后不再复用
    async with UnitOfWork() as s:
        await service.feedback(s, again.id, RuleFeedbackIn(helpful=False), principal=st.alice)
    mock.replies = [STORM]
    await ask(st, "风暴会怎样")
    assert len(mock.calls) == 2


async def test_no_reuse_across_versions():
    st = await setup()
    mock.replies = [STORM]
    await ask(st, "风暴会怎样")
    await publish((await draft(st.edition.code)).id)
    mock.replies = [STORM]
    await ask(st, "风暴会怎样")
    assert len(mock.calls) == 2


async def test_concurrent_same_key_calls_once():
    st = await setup()
    mock.replies = [STORM]
    got = await asyncio.gather(*(outcome(ask(st, "风暴会怎样", key="k")) for _ in range(4)))
    assert len(mock.calls) == 1 and len(await rows()) == 1, got


# ---------- AC-10：个人信息 ----------


async def test_no_personal_data_leaves(caplog: pytest.LogCaptureFixture):
    st = await setup()
    mock.replies = [STORM]
    with caplog.at_level(logging.DEBUG):
        await ask(st, "我是13800138000，风暴会怎样")
    sent = "".join(mock.calls[0])
    for secret in ("13800138000", str(st.alice.user_id), "T001", "alice"):
        assert secret not in sent
    async with UnitOfWork() as s:
        payloads = str(
            [
                (x.payload, x.envelope) if hasattr(x, "envelope") else x.payload
                for x in await s.scalars(select(Outbox).where(Outbox.event_type.like("RULES_%")))
            ]
        )
    assert payloads != "[]"
    for text in ("风暴", "后退", str(st.alice.user_id)):
        assert text not in payloads and text not in caplog.text


# ---------- AC-11：助手自己不建工单 ----------


async def test_never_creates_tickets():
    st = await setup()
    assert (await ask(st, "能不能拆掉灯塔")).suggest_ticket == "RULES"
    await Dispatcher(Settings()).drain()
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(ServiceTicket)) == 0


# ---------- AC-13：发布 ----------


async def test_publish_rules():
    st = await setup()
    bad = await draft(st.edition.code, passed=False)
    assert (await error(publish(bad.id))).code == "RUL_KB_NOT_TESTED"
    one, two = await draft(st.edition.code), await draft(st.edition.code)
    await asyncio.gather(publish(one.id), publish(two.id))
    async with UnitOfWork() as s:
        states = list(await s.scalars(select(RuleKb.status).order_by(RuleKb.version_no)))
    assert states.count("PUBLISHED") == 1
    assert (await error(publish(st.kb.id))).code == "RUL_KB_NOT_DRAFT"


def test_import_validation():
    from pydantic import ValidationError

    from tests.rul.helpers import kb_file

    ok = kb_file("X").model_dump()
    for change in (
        {"sections": ok["sections"] + [ok["sections"][0]]},
        {"patches": [ok["patches"][0] | {"sections": ["S99"]}]},
        {"patches": [ok["patches"][0] | {"supersedes": [{"section": "S03", "text": "没这句"}]}]},
        {"sources": [ok["sources"][0] | {"license_note": ""}]},
        {"unknown": 1},
        {"questions": [{"text": "没有这条", "refs": ["S99"]}]},
        {"questions": [{"text": "还没核对的卡", "refs": ["P03"]}]},
    ):
        with pytest.raises(ValidationError):
            kb_file("X", **change)


# ---------- AC-14：清理 ----------


async def test_user_deletion_and_retention():
    st = await setup(retention_days=30)
    bob = await seat("bob", st.tables)
    await ask(st, "教我们玩")
    await ask(st, "教我们玩", by=bob)
    async with UnitOfWork() as s:
        await service.delete_user(s, st.alice.user_id)
    assert {m.user_id for m in await rows()} == {bob.user_id}
    later(31 * 24 * 60)
    async with UnitOfWork() as s:
        await service.purge(s)
    assert await rows() == []
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(QaSession)) == 0


# ---------- 降级、设置 ----------


async def test_works_without_vector_model(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_settings(), "rules_embed_model_dir", "/没有这个目录")
    clear_cache()
    st = await setup()
    assert embedder.text_embedder() is None and st.kb.embed_model is None
    mock.replies = [STORM]
    assert (await ask(st, "风暴会怎样")).result == "ANSWERED"


async def test_settings_and_status():
    await setup()
    async with client(MANAGER) as c:
        body = (await c.get("/api/v1/rul/settings")).json() | {"per_user_10min": 5}
        r = await c.put("/api/v1/rul/settings", json=body, headers={"Idempotency-Key": "s"})
        assert r.status_code == 200 and r.json()["per_user_10min"] == 5
        st = (await c.get("/api/v1/rul/status")).json()
        assert st["llm"] == "mock" and st["vector_ready"] and st["published"] == 1
        assert st["days"] == []
