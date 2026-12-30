"""S29 整本规则直接回答：核对、不一致、引文、费用、新旧并存。规则为自编。"""

import json
import logging
import uuid
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import select, update

from app.agt.models import STORE_KEY, AgtDailyCost
from app.agt.schemas import AgtSettings
from app.agt.service import settings as agt_settings
from app.core.db import UnitOfWork
from app.gam import service as gam
from app.gam.schemas import CopyIn, EditionIn, PlaceIn
from app.plt.service.llm_price import LlmPrice
from app.rul.adapters.llm import LlmError, LlmReply, mock
from app.rul.models import WHOLE, QaMessage, RuleBuild, RuleKb, RuleSection
from app.rul.schemas import EvalResult, PatchEdit, RulSettings
from app.rul.service import ask as service
from app.rul.service import build, lesson, library, whole
from app.rul.service import kb as kbs
from app.rul.service.answer import Turn
from app.rul.service.retrieval import Doc, KbIndex, clear_cache
from tests.gam.helpers import MANAGER, title_in
from tests.plt.helpers import client
from tests.rul.helpers import PATCHES, SECTIONS, Setup, ask, draft, kb_file, seat, setup
from tests.ses.helpers import CLERK, error

QUOTE = ("S04", "所有船只后退 4 格")
SAME, DIFF = {"same": True}, {"same": False}


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.setattr(whole, "BUSY_WAITS", (0, 0, 0))
    clear_cache()
    yield
    mock.reset()


def says(
    conclusion: str = "后退 4 格", *cites: tuple[str, str], check: Any = False, **kw: Any
) -> dict[str, Any]:
    return {
        "verdict": "ANSWERED",
        "check": check,
        "conclusion": conclusion,
        "answer": "货物不会丢。",
        "cites": [{"id": i, "quote": q} for i, q in cites or (QUOTE,)],
    } | kw


def shaky() -> dict[str, Any]:
    """有一条引文对不上原文，会触发核对。"""
    return says("后退 4 格", QUOTE, ("S01", "原文里没有这样一句话"))


NOTHING = {"verdict": "NOT_IN_RULES", "check": False, "answer": "资料没写", "cites": []}


async def new_format(**config: Any) -> Setup:
    """已发布的《星港商人》，顾客每日上限放宽到 5 元。"""
    st = await setup(**config)
    async with UnitOfWork() as s:
        await agt_settings.put_settings(
            s, AgtSettings(customer_daily_micro=5_000_000), actor=MANAGER
        )
    clear_cache()
    return st


async def last() -> QaMessage:
    async with UnitOfWork() as s:
        return (await s.scalars(select(QaMessage).order_by(QaMessage.id.desc()))).first()  # type: ignore[return-value]


async def reserved() -> int:
    async with UnitOfWork() as s:
        q = select(AgtDailyCost).where(AgtDailyCost.subject_key == STORE_KEY)
        return (await s.scalars(q)).one().reserved_micro


def index(*docs: Doc) -> KbIndex:
    return KbIndex(uuid.uuid4(), "测试", {d.code: d for d in docs}, [])


def read(data: Any, *docs: Doc) -> whole.Reading:
    raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    return whole.read(raw, index(*docs), "问题")


# ---------- AC-01、03：整份规则包；普通题不核对 ----------


async def test_ac01_ac03_plain_question_gets_whole_book_once():
    st = await new_format()
    mock.replies = [says()]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion, out.cites) == ("ANSWERED", "后退 4 格", ["规则书第 4 页"])
    assert mock.efforts == ["low"]
    system = mock.calls[0][0]
    assert all(f"[S0{i}]" in system for i in range(1, 7))
    assert "[P01] 勘误：" in system and "[P02] 规则没写清楚：" in system
    assert "P03" not in system  # 没核对的不放
    assert "过路钱、买路钱 → 停靠费" in system
    msg = await last()
    assert msg.review is None and msg.engine.endswith(whole.PROMPT_VERSION)
    assert (msg.tokens_in, msg.tokens_cached) == (1000, 0) and await reserved() == 0
    async with UnitOfWork() as s:
        entry = (await service.entries(s, msg.id, principal=st.alice))[0]
    assert [x.text for x in entry.segments if x.marked] == ["所有船只后退 4 格"]
    # 同样的问题直接用上次的回答
    assert (await ask(st, "风暴会怎样")).conclusion == "后退 4 格" and len(mock.calls) == 1


@pytest.mark.parametrize("doubt", [True, None, "false"])
async def test_s34_ac06_model_doubt_alone_needs_no_review(doubt: Any):
    st = await new_format()
    mock.replies = [says(check=doubt)]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion, len(mock.calls)) == ("ANSWERED", "后退 4 格", 1)
    assert (await last()).review is None


async def test_ac03_bad_quote_triggers_second_answer():
    st = await new_format()
    mock.replies = [shaky(), says("退 4 格"), SAME]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion) == ("ANSWERED", "退 4 格")  # 用第二次的
    assert mock.efforts == ["low", "low", None]
    assert mock.calls[0] == mock.calls[1]  # 独立再答，不告诉它第一次的答案
    assert "规则书" not in mock.calls[2][0]  # 比对时不带规则
    assert (await last()).review == "SAME"


def test_ac03_citing_pitfall_alone_needs_no_review():
    book = Doc("R1", "第 1 页", "", "每人最多拿三张牌。")
    pit = Doc("P1", "第 1 页", "", "最多三张，不是四张。", is_patch=True, kind="PITFALL")
    assert read(says("三张", ("R1", "每人最多拿三张牌")), book, pit).sure
    r = read(says("三张", ("P1", "最多三张，不是四张")), book, pit)
    assert r.quoted and r.sure
    # 说了结论又承认没写的，也要核对
    r = read(says("可以", ("R1", "每人最多拿三张牌"), answer="规则没有写不行。"), book)
    assert not r.sure


def test_inferred_numbers():
    """S24a-AC-06：推算出来的数字要标出来；问题里或原文里有的不算。"""
    fee = Doc("R1", "第 1 页", "", "停靠别人的码头时，付 3 枚金币。")
    quote = ("R1", "停靠别人的码头时")

    def inferred(question: str, answer: str) -> bool:
        raw = json.dumps(says("付钱", quote, answer=answer), ensure_ascii=False)
        return whole.read(raw, index(fee), question).checked.inferred

    assert inferred("停靠 4 次要多少？", "4 次一共 12 枚。")
    assert not inferred("停靠 4 次要多少？", "4 次，每次三枚。")


# ---------- AC-02：引用 ----------


async def test_ac02_bad_quote_is_not_shown_directly():
    st = await new_format()
    bad = says("后退 5 格", ("S04", "所有船只后退 5 格"))
    mock.replies = [bad, says(), SAME]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion) == ("ANSWERED", "后退 4 格")
    # 两次都对不上：即使说法一致也不显示
    mock.replies = [bad, bad, SAME]
    out = await ask(st, "风暴后退几格")
    assert (out.result, out.conclusion, out.cites) == ("UNSURE", "", [])


def test_ac02_wrong_code_needs_unique_verbatim_text():
    a = Doc("R10.2", "第 10 页", "", "10.2.4 只要有花园就由教派统治这块空地。")
    b = Doc("R11.1", "第 11 页", "", "每回合开始时先抽一张牌。")
    c = Doc("R11.2", "第 11 页", "", "每回合开始时先抽一张牌。然后行动。")
    text = "只要有花园就由教派统治这块空地"
    r = read(says("教派", ("R10.2.4", text)), a, b, c)
    assert r.sure and r.checked and r.checked.cites[0].code == "R10.2"
    for code, quote in (
        ("R99", "每回合开始时先抽一张牌"),  # 两处都有，不知道是哪一处
        ("R99", "只要有花园"),  # 太短
        ("R10.2", "只要有两个花园就由教派统治"),  # 改了字
        ("R10.2", ""),
    ):
        assert not read(says("教派", (code, quote)), a, b, c).quoted, (code, quote)
    assert not read(says("教派", cites=[]), a).quoted
    # 基础规则和扩展有相同的整句：按编号的上一级认，认不出来就不算
    same = Doc("B7.2", "第 7 页", "", a.text)
    for code, found in [
        ("R10.2.4", "R10.2"),
        ("10.2.4", "R10.2"),
        ("B7.2.1", "B7.2"),
        ("C10.2.4", None),
        ("R10", None),
    ]:
        r = read(says("教派", (code, text)), a, same)
        assert r.checked and [x.code for x in r.checked.cites] == ([found] if found else []), code
    # 有一条对不上就要核对，但对得上的仍留作依据
    r = read(says("教派", ("R10.2", text), ("R9", "没有这句话的内容")), a)
    assert not r.sure and r.checked and [x.code for x in r.checked.cites] == ["R10.2"]


def test_bad_output_has_no_conclusion():
    for raw in (
        "不是 JSON",
        "[]",
        "{}",
        {"verdict": "其他"},
        says(""),
        says("长" * 61),
        says(answer="长" * 401),
        says(answer=None),
    ):
        assert read(raw, Doc("S04", "x", "", "所有船只后退 4 格")).checked is None, raw


# ---------- AC-04：不一致、核对失败 ----------


async def test_ac04_disagreement_shows_only_sources():
    st = await new_format()
    mock.replies = [shaky(), says("后退 3 格", ("S01", "最先集齐 5 座灯塔")), DIFF]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion, out.suggest_ticket) == ("UNSURE", "", "RULES")
    assert "4 格" not in out.answer and "3 格" not in out.answer
    assert out.cites == ["规则书第 4 页", "规则书第 1 页"]
    msg = await last()
    assert msg.review == "DIFF" and msg.status == "DONE"
    async with UnitOfWork() as s:
        assert len(await service.entries(s, msg.id, principal=st.alice)) == 2
    # 不一致的不复用，下次重新问
    mock.replies = [says()]
    assert (await ask(st, "风暴会怎样")).result == "ANSWERED"
    # 店长看得到次数和费用，看不到问题
    async with client(MANAGER) as c:
        r = await c.get("/api/v1/rul/status")
    (day,) = r.json()["days"]
    want = {"asked": 2, "reviewed": 1, "differed": 1, "review_failed": 0, "failed": 0}
    assert want.items() <= day.items() and "风暴" not in r.text
    assert day["tokens_in"] > day["tokens_cached"] >= 0 and day["cost_micro"] > 0


async def test_entries_mark_foreign_original():
    """规格 §5 第 7 条：规则书是外文时，点开看到的原文标明是英文或其他外文。"""
    st = await new_format()
    mock.replies = [says(), says()]
    msg = await ask(st, "风暴会怎样")
    seen = []
    for text, language in [
        ("All ships move back 4 spaces.", "英文"),
        ("Alle Schiffe fahren 4 Felder zurück.", "德文"),
        ("嵐が出たら、すべての船は 4 マス後退します。", "日文"),
        ("所有船只后退 4 格。", "英文"),  # 语言填错时以文字为准
    ]:
        async with UnitOfWork() as s:
            kb = await s.get(RuleKb, st.kb.id)
            assert kb
            kb.language = language
            await s.execute(
                update(RuleSection).where(RuleSection.kb_id == kb.id).values(text=text, title="")
            )
        clear_cache()
        async with UnitOfWork() as s:
            (e,) = await service.entries(s, msg.id, principal=st.alice)
        seen.append(e.original)
    assert seen == ["EN", "OTHER", "OTHER", None]


@pytest.mark.parametrize(
    "rest",
    [
        [LlmError("超时", billable=True)],
        ["格式不对"],
        [says(), LlmError("超时", billable=True)],
        [says(), "格式不对"],
        [NOTHING],  # 一个说没写，一个给了答案
    ],
)
async def test_ac04_failed_review_never_shows_answer(rest: list[Any]):
    st = await new_format()
    mock.replies = [shaky(), *rest]
    out = await ask(st, "风暴会怎样")
    assert (out.result, out.conclusion, out.cites) == ("UNSURE", "", ["规则书第 4 页"])
    msg = await last()
    assert msg.review in ("FAILED", "DIFF")
    assert 0 < msg.cost_micro <= msg.reserved_micro and await reserved() == 0


async def test_unreadable_first_answer_is_not_trusted_alone():
    st = await new_format()
    mock.replies = ["格式不对", says()]
    assert (await ask(st, "风暴会怎样")).result == "UNSURE"
    assert (await last()).review == "FAILED"


# ---------- AC-05、06：没写、没写清楚、无关、本店约定 ----------


async def test_ac05_fixed_text():
    st = await new_format()
    unclear = NOTHING | {"cites": [{"id": "P02", "quote": "规则没写清楚"}]}
    for i, (reply, result) in enumerate(
        (
            (NOTHING, "NOT_IN_RULES"),
            (unclear, "UNCLEAR"),
            ({"verdict": "OFF_TOPIC", "answer": "闲聊"}, "OFF_TOPIC"),
            ({"verdict": "TEACH"}, "TEACH"),
        )
    ):
        mock.reset()
        mock.replies = [reply]
        out = await ask(st, f"问题{i}")
        assert out.result == result and out.answer == service.FIXED[result]
        assert len(mock.calls) == 1
    # 没把握的"没写"也不核对
    mock.reset()
    mock.replies = [NOTHING | {"check": True}]
    assert (await ask(st, "掉地上重掷吗")).result == "NOT_IN_RULES"
    assert len(mock.calls) == 1 and (await last()).review is None


def test_ac06_house_rule_is_labelled():
    d = Doc("H1", "本店约定", "", "骰子掉地上要重掷。", is_patch=True, kind="HOUSE")
    r = read(says("要重掷", ("H1", "骰子掉地上要重掷")), d)
    assert r.checked and r.checked.answer.endswith(whole.HOUSE_NOTE)
    assert "[H1] 本店的约定：" in whole.pack(index(d))


# ---------- AC-08：费用、失败、限流 ----------


async def test_ac08_budget_and_first_failure():
    st = await new_format()
    mock.replies = [LlmError("超时", billable=True)]
    out = await ask(st, "风暴会怎样")
    assert out.result == "ERROR" and len(mock.calls) == 1 and await reserved() == 0
    msg = await last()
    assert 0 < msg.cost_micro < msg.reserved_micro
    # 不够预留两次的费用就不调用
    async with UnitOfWork() as s:
        await agt_settings.put_settings(
            s,
            AgtSettings(customer_daily_micro=msg.cost_micro + msg.reserved_micro - 1),
            actor=MANAGER,
        )
    mock.reset()
    assert (await error(ask(st, "风暴会怎样"))).code == "RUL_BUDGET"
    assert not mock.calls and await reserved() == 0


async def test_busy_service_is_retried_without_cost():
    st = await new_format()
    busy = LlmError("429", billable=False, busy=True)
    mock.replies = [busy, busy, says()]
    assert (await ask(st, "风暴会怎样")).result == "ANSWERED"
    one = (await last()).cost_micro
    mock.replies = [says()]
    await ask(st, "风暴后退几格")
    assert (await last()).cost_micro == one
    mock.reset()
    mock.replies = [busy] * 5
    assert (await ask(st, "风暴丢货物吗")).result == "ERROR" and len(mock.calls) == 4
    assert (await last()).cost_micro == 0


async def test_total_time_limit(monkeypatch: pytest.MonkeyPatch):
    """第一次回答用掉了大半时间：不再核对，按不一致处理。"""
    now = [0.0]
    monkeypatch.setattr(whole.time, "monotonic", lambda: now[0])

    async def slow() -> None:
        now[0] += whole.TOTAL_SECONDS - 1

    mock.reset()
    mock.on_call, mock.replies = slow, [shaky(), says(), SAME]
    ix = index(Doc("S04", "第 4 页", "", "所有船只后退 4 格"))
    r = await whole.answer(mock, LlmPrice(), ix, "风暴", ())
    assert (r.checked.reason, r.review, len(mock.calls)) == ("UNSURE", "FAILED", 1)


# ---------- AC-13、15：版本、新旧并存 ----------


async def test_ac15_old_format_only_kept_for_reading():
    """旧格式的规则库只留着看：不能改、复制、发布，草稿可以删（T09）。"""
    st = await setup()
    kb = await draft(st.edition.code)
    async with UnitOfWork() as s:
        await s.execute(update(RuleKb).where(RuleKb.id == kb.id).values(format="CHUNK"))
    edit = PatchEdit(kind="PITFALL", text="改一下。", basis="规则书", sections=["S04"])
    for act in (
        lambda s: kbs.publish(s, kb.id, actor=MANAGER),
        lambda s: library.copy(s, kb.id, actor=MANAGER),
        lambda s: library.save_patch(s, kb.id, None, edit, actor=MANAGER),
        lambda s: build.start_test(s, kb.id, actor=MANAGER),
        lambda s: build.start_lesson(s, kb.id, actor=MANAGER),
        lambda s: lesson.own(s, kb.id),  # 改讲解的各个入口都先走这里
    ):
        async with UnitOfWork() as s:
            assert (await error(act(s))).code == "RUL_KB_OLD_FORMAT"
    async with UnitOfWork() as s:
        assert (await library.detail(s, kb.id)).format == "CHUNK"
        await library.drop(s, kb.id, actor=MANAGER)


async def test_ac13_new_prompt_voids_the_test():
    st = await setup()
    kb = await draft(st.edition.code)
    for engine, ok in (("mock/w1", False), (service.engine_name(), True)):
        async with UnitOfWork() as s:
            await kbs.record_eval(s, kb.id, EvalResult(passed=True, engine=engine, counts={}))
        async with UnitOfWork() as s:
            if ok:
                await kbs.publish(s, kb.id, actor=MANAGER)
            else:
                e = await error(kbs.publish(s, kb.id, actor=MANAGER))
                assert e.code == "RUL_KB_NOT_TESTED"


async def test_build_meter_separates_efforts():
    """建库测试按提示词复用已付费的回复；思考强度不同、或同样的话又问一遍，都不能拿到同一条。"""
    keys = []

    class Meter(build._Meter):
        async def _hold(self, key: str, amount: int) -> str:  # type: ignore[override]
            keys.append(key)
            return "{}"

    meter = Meter.__new__(Meter)
    build._Meter.__init__(meter, uuid.uuid4(), MANAGER, LlmPrice(), 1)
    for effort in (None, "low", "high", "low"):
        await meter.complete("s", "u", effort=effort)  # type: ignore[arg-type]
    assert len(set(keys)) == 4


async def test_s34_ac06_build_test_really_asks_twice():
    """建库测试里核对也要真的再答一次；中断后接着做，不重复付费。"""
    st = await new_format()
    bid = uuid.uuid4()
    async with UnitOfWork() as s:
        s.add(
            RuleBuild(
                id=bid,
                store_id=st.kb.store_id,
                kind="BUILD",
                title_id=st.kb.title_id,
                edition_id=st.edition.id,
                source_ids=[],
                created_by=MANAGER.staff_id,
                created_at=st.kb.created_at,
            )
        )
    meter = build._Meter(bid, MANAGER, LlmPrice(), 5_000_000)
    ix = index(Doc("S04", "第 4 页", "", "所有船只后退 4 格"))
    mock.reset()
    mock.replies = [shaky(), says("退 4 格"), SAME]
    for _ in range(2):  # 第二遍全部用存下的回复
        got, *_ = await service.answer_once(
            RulSettings(), LlmPrice(), ix, "风暴", meter.tagged("ask/1")
        )
        assert (got.reason, got.conclusion) == ("ANSWERED", "退 4 格") and len(mock.calls) == 3


async def test_s34_worst_case_never_exceeds_the_hold():
    """两次回答都没命中缓存、写满上限，比对超时：结算不超过预留。"""
    ix = index(Doc("S04", "第 4 页", "", "所有船只后退 4 格"))
    replies = [shaky(), says()]

    class Worst:
        name = "worst"

        async def complete(self, system: str, user: str, *, max_tokens: int, **_: Any) -> LlmReply:
            if system == whole.COMPARE:
                raise LlmError("超时", billable=True)
            size = whole.max_tokens_in(system, user)
            return LlmReply(json.dumps(replies.pop(0)), size, 0, max_tokens)

    r = await whole.answer(Worst(), LlmPrice(), ix, "风暴", ())
    hold = whole.max_cost(LlmPrice(), whole.system_prompt(ix), whole.user_prompt("风暴", ()))
    assert not replies and r.review == "FAILED"
    assert hold * 0.9 < r.cost <= hold


async def test_self_contradiction_is_answered_again():
    st = await new_format()
    mock.replies = [says("可以", answer="规则没有写不行。"), says(), SAME]
    assert (await ask(st, "风暴会怎样")).conclusion == "后退 4 格"
    assert len(mock.calls) == 3


def test_unsure_is_not_a_right_answer():
    def by(kind: str, *reasons: str) -> Any:
        got = build.by_rule(kind, [{"reason": r} for r in reasons])
        return got and got[0]

    assert by("NONE", "NOT_IN_RULES", "UNSURE") == "MISS"
    assert by("NONE", "ANSWERED", "UNSURE") == "WRONG"
    assert by("NONE", "NOT_IN_RULES", "UNCLEAR") == "RIGHT"
    assert by("PITFALL", "UNSURE", "UNSURE") == "MISS"


# ---------- AC-18：隐私；对话和缓存 ----------


async def test_ac18_no_content_in_logs(caplog: pytest.LogCaptureFixture):
    st = await new_format()
    mock.replies = [shaky(), says(), SAME]
    with caplog.at_level(logging.DEBUG, logger="app"):
        await ask(st, "风暴会怎样，我的手机 13800138000")
    assert "13800138000" not in str(mock.calls)
    for word in ("风暴会怎样", "后退 4 格", "所有船只"):
        assert word not in caplog.text


async def test_follow_up_and_stable_prefix():
    st = await new_format()
    mock.replies = [says(), says()]
    a = await ask(st, "风暴会怎样")
    await ask(st, "那货物呢", session_id=a.session_id)
    assert mock.calls[0][0] == mock.calls[1][0]  # 规则包一字不差才能用上缓存
    assert "风暴会怎样" in mock.calls[1][1] and "后退 4 格" in mock.calls[1][1]
    assert whole.user_prompt("问", (Turn("a", "b"),)).endswith("玩家现在问：问")


async def test_answer_once_uses_new_flow():
    ix = index(Doc("S04", "第 4 页", "", "所有船只后退 4 格"))
    mock.reset()
    mock.replies = [shaky(), says(), SAME]
    got, cost, failed = await service.answer_once(RulSettings(), LlmPrice(), ix, "风暴", mock)
    assert got.reason == "ANSWERED" and cost > 0 and not failed


# ---------- AC-06、07：本店约定、扩展（T03） ----------

HOUSE = {
    "code": "H01",
    "kind": "HOUSE",
    "text": "骰子掉到地上要重掷。",
    "basis": "本店约定",
    "sections": ["S04"],
    "status": "STAFF",
}


async def expansion(st: Setup, name: str, *, place: bool = True) -> Any:
    """给《星港商人》加一个扩展，默认放到 T001 上。"""
    async with UnitOfWork() as s:
        title = await gam.create_title(
            s, title_in(name, kind="EXPANSION", base_title_id=st.kb.title_id), actor=MANAGER
        )
        ed = await gam.create_edition(
            s, EditionIn(title_id=title.id, name="中文版", language="中文"), actor=MANAGER
        )
        shelf = st.world.shelves["R001-L01"]
        (copy,) = await gam.create_copies(
            s, CopyIn(edition_id=ed.id, home_shelf_zone_id=shelf), actor=MANAGER
        )
        if place:
            await gam.place(s, copy.id, PlaceIn(table_id=st.tables.ids["T001"]), actor=CLERK)
    return ed


async def with_expansions(st: Setup, *codes: tuple[str, str | None]) -> RuleKb:
    """发布一份新格式的规则；有扩展时 S05 属于第一个。另有一条本店约定。"""
    sections = [
        {"doc": "book", "page": i + 1, "origin": "ORIGINAL", **x}
        | ({"ext": "E0"} if codes and x["code"] == "S05" else {})
        for i, x in enumerate(SECTIONS)
        if not x.get("covers")
    ]
    patches = [{"source_level": "A", "status": "AUTO", **p} for p in (*PATCHES, HOUSE)]
    includes = [
        {"key": f"E{i}", "name": n, "edition_code": code} for i, (n, code) in enumerate(codes)
    ]
    file = kb_file(
        st.edition.code, format=WHOLE, sections=sections, patches=patches, includes=includes
    )
    async with UnitOfWork() as s:
        kb = await kbs.import_kb(s, file, actor=MANAGER)
        done = EvalResult(passed=True, engine=service.engine_name(), counts={})
        await kbs.record_eval(s, kb.id, done)
        await kbs.publish(s, kb.id, actor=MANAGER)
    return kb


async def test_ac07_expansions_on_table():
    st = await setup()
    storm = await expansion(st, "风暴海")
    await with_expansions(st, ("风暴海扩展", storm.code), ("远洋扩展", None))
    mock.reset()
    mock.replies = [says(), says(), says()]
    await ask(st, "风暴会怎样")
    system, user = mock.calls[0]
    assert "[S05]（扩展：风暴海扩展）" in system and "[S04] " in system
    assert "风暴海扩展、远洋扩展" in system
    assert "这桌在用的扩展：风暴海扩展。" in user and "没有的扩展" not in user
    # 规则里包含的扩展不算缺资料
    async with UnitOfWork() as s:
        games = await kbs.list_games(s, st.alice)
    assert games.missing == [] and games.default_edition_id == st.edition.id

    # 另一桌没有扩展：不能复用带扩展时的回答；规则包不变，缓存才有效
    bob = await seat("bob", st.tables, "T002")
    await ask(st, "风暴会怎样", by=bob)
    assert len(mock.calls) == 2 and mock.calls[1][0] == system
    assert "扩展" not in mock.calls[1][1]
    # 同样没有扩展的，可以复用
    await ask(st, "风暴会怎样", by=await seat("carol", st.tables, "T002"))
    assert len(mock.calls) == 2


async def test_ac07_expansion_without_rules():
    st = await setup()
    await expansion(st, "冰海")
    await expansion(st, "没上桌的", place=False)
    await with_expansions(st)
    mock.reset()
    mock.replies = [says()]
    await ask(st, "风暴会怎样")
    assert "资料里没有的扩展：冰海。" in mock.calls[0][1]
    async with UnitOfWork() as s:
        assert (await kbs.list_games(s, st.alice)).missing == ["冰海"]


async def test_ac06_house_rule_end_to_end():
    st = await setup()
    kb = await with_expansions(st, ("远洋扩展", None))
    mock.reset()
    mock.replies = [says("要重掷", ("H01", "骰子掉到地上要重掷"))]
    out = await ask(st, "骰子掉地上怎么办")
    assert out.result == "ANSWERED" and out.answer.endswith(whole.HOUSE_NOTE)
    edit = PatchEdit(kind="HOUSE", text="改成不重掷。", basis="本店约定", sections=["S04"])
    async with UnitOfWork() as s:
        (entry,) = await service.entries(s, out.id, principal=st.alice)
        assert [(n.kind, n.marked) for n in entry.notes] == [("HOUSE", True)]
        # 复制成草稿后仍带着格式和扩展，可以改本店约定
        new = await library.copy(s, kb.id, actor=MANAGER)
        await library.save_patch(s, new, "H01", edit, actor=MANAGER)
        got = await library.detail(s, new)
        assert got.format == WHOLE and [x.name for x in got.includes] == ["远洋扩展"]
        assert [x.code for x in got.sections if x.ext == "E0"] == ["S05"]
        assert ("H01", "HOUSE", "STAFF") in [(p.code, p.kind, p.status) for p in got.patches]


async def test_import_checks_expansions():
    st = await setup()
    ext = [{"key": "E0", "name": "扩展"}]
    plain = [{"doc": "book", "page": 1, **x} for x in SECTIONS if not x.get("covers")]
    for bad in (
        {"format": "CHUNK"},  # 旧格式不再支持
        {"sections": [plain[0], plain[1] | {"covers": [plain[0]["code"]]}]},
        {"format": WHOLE, "sections": plain, "includes": ext * 2},
        {"format": WHOLE, "sections": [plain[0] | {"ext": "E9"}, *plain[1:]]},
    ):
        with pytest.raises(ValidationError):
            kb_file(st.edition.code, **bad)
    file = kb_file(
        st.edition.code,
        format=WHOLE,
        sections=plain,
        includes=[{"key": "E0", "name": "扩展", "edition_code": "G9999-V01"}],
    )
    async with UnitOfWork() as s:
        assert (await error(kbs.import_kb(s, file, actor=MANAGER))).code == "RUL_EDITION_NOT_FOUND"


async def test_default_budget_is_enough_for_a_long_book():
    """最长的一款（约 18 万英文字符）按没命中缓存预留两次，不能超过顾客一天的默认上限。"""
    ix = index(Doc("R1", "第 1 页", "", "abcde " * 30_000))
    need = whole.max_cost(LlmPrice(), whole.system_prompt(ix), whole.user_prompt("问" * 200, ()))
    assert 200_000 < need < AgtSettings().customer_daily_micro == 1_000_000
