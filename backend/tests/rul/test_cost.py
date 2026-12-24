"""S34 提问费用：预留按实际 token、按时段记价、常问问题复用和预先答好。"""

import asyncio
import uuid
from argparse import ArgumentTypeError
from datetime import datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, update

from app.agt.models import STORE_KEY, AgtDailyCost
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import NotFound
from app.core.store import current_store_id
from app.plt.service import config, llm_price
from app.plt.service.llm_price import LlmPrice
from app.rul.adapters.llm import LlmError, mock
from app.rul.models import QaMessage, RuleKb
from app.rul.schemas import RuleFeedbackIn
from app.rul.service import ask as service
from app.rul.service import build, prefill, whole
from app.rul.service.retrieval import load_index
from app.rul_prefill import yuan
from tests.rul.helpers import QUESTIONS, ask, seat, setup
from tests.rul.test_lesson import STEPS, add, ids, learn
from tests.rul.test_whole import DIFF, NOTHING, SAME, _clean, last, new_format, says  # noqa: F401
from tests.ses.helpers import CLERK

COMMON = "风暴后退几格"


async def test_ac01_reserve_uses_the_last_real_size():
    st = await new_format()
    mock.replies = [says(), says(), LlmError("超时", billable=True), says()]
    await ask(st, "风暴会怎样")
    first = await last()
    await ask(st, "货物会丢吗")
    second = await last()
    price = LlmPrice()
    user = whole.user_prompt("货物会丢吗", ())
    assert second.reserved_micro == whole.max_cost(price, "", user, 1000)
    # 自编规则只有几百字，比模拟模型固定返回的 1000 token 短；只确认确实换了算法
    assert first.reserved_micro != second.reserved_micro
    # 超时按同一个长度记最坏费用，不超过预留
    await ask(st, "几点关门")
    timed_out = await last()
    assert timed_out.result == "ERROR" and 0 < timed_out.cost_micro < timed_out.reserved_micro
    async with UnitOfWork() as s:
        assert await service.book_tokens(s, st.kb.id) == 1000


async def test_ac02_checked_twice_counts_half_and_broken_is_ignored():
    st = await new_format()
    mock.replies = [says(check=True), says(), SAME]
    await ask(st, "风暴会怎样")
    async with UnitOfWork() as s:
        assert await service.book_tokens(s, st.kb.id) == 1500  # 三次各 1000，取一半，只会偏大
    mock.replies = [says(check=True), LlmError("断开", billable=False)]
    await ask(st, "货物会丢吗")
    assert (await last()).review == whole.BROKEN
    async with UnitOfWork() as s:
        assert await service.book_tokens(s, st.kb.id) == 1500


def test_known_size_makes_long_english_books_cheaper_to_reserve():
    book = "The player moves four spaces. " * 5000
    price = LlmPrice()
    assert whole.max_cost(price, book, "问", 40_000) < whole.max_cost(price, book, "问")


@pytest.mark.real_peak
@pytest.mark.parametrize(
    ("at", "cost"),
    [
        ("2026-12-24T10:00", 2000),  # 周四上午
        ("2026-12-24T13:00", 1000),  # 两段高峰之间
        ("2026-12-24T19:00", 1000),
        ("2026-12-24T08:59", 1000),
        ("2026-12-24T09:00", 2000),
        ("2026-12-24T18:09", 2000),  # 刚过高峰
        ("2026-12-24T18:11", 1000),
        ("2026-12-26T10:00", 1000),  # 周六
    ],
)
def test_ac03_peak_hours(at: str, cost: int):
    now = datetime.fromisoformat(at).replace(tzinfo=clock.DISPLAY_TZ)
    clock.set_clock(clock.FrozenClock(now))
    assert LlmPrice().cost_micro(1000, 0, 0) == cost
    assert LlmPrice(off_peak_percent=100).cost_micro(1000, 0, 0) == 2000
    assert LlmPrice(peak_hours=[]).cost_micro(1000, 0, 0) == 1000


@pytest.mark.parametrize("span", ["9:00-12:00", "12:00-09:00", "09:00-24:00", "", "09:00"])
def test_ac03_bad_spans_are_rejected(span: str):
    with pytest.raises(ValidationError):
        LlmPrice(peak_hours=[span])


async def test_ac04_common_question_stands_alone():
    st = await new_format()
    mock.replies = [says(), says("后退 4 格"), says()]
    a = await ask(st, "风暴会怎样")
    b = await ask(st, f"{COMMON}？", session_id=a.session_id)
    assert "之前的对话" not in mock.calls[1][1]
    assert not (await last()).follow_up
    # 另一个人在自己的对话中途问，直接复用
    bob = await seat("bob", st.tables)
    c = await ask(st, "风暴会怎样", by=bob)
    d = await ask(st, COMMON, by=bob, session_id=c.session_id)
    msg = await last()
    assert d.conclusion == b.conclusion and msg.reused and msg.cost_micro == 0
    assert len(mock.calls) == 2
    # 普通追问仍带对话
    await ask(st, "那货物呢", session_id=a.session_id)
    assert "之前的对话" in mock.calls[2][1] and (await last()).follow_up


async def store_cost() -> int:
    async with UnitOfWork() as s:
        q = select(func.coalesce(func.sum(AgtDailyCost.settled_micro), 0))
        return int(await s.scalar(q.where(AgtDailyCost.subject_key == STORE_KEY)) or 0)


async def test_ac05_prefill(capsys: pytest.CaptureFixture[str]):
    st = await new_format()
    n = len(QUESTIONS)
    mock.replies = [says() for _ in range(n - 1)] + [NOTHING]
    spent = await prefill.run(st.kb.id, 5_000_000)
    assert spent > 0 and len(mock.calls) == n
    out = capsys.readouterr().out
    assert COMMON in out and "没有可用的回答：风暴会丢货物吗" in out
    assert await store_cost() == 0
    async with UnitOfWork() as s:  # 记在店长类主体名下，一分不少
        rows = list(await s.scalars(select(AgtDailyCost)))
    assert [(r.subject_kind, r.settled_micro, r.reserved_micro) for r in rows] == [
        ("MANAGER", spent, 0)
    ]
    got = await ask(st, COMMON)
    assert got.result == "ANSWERED" and (await last()).cost_micro == 0 and len(mock.calls) == n
    # 再跑一次只重答没有可用回答的
    mock.replies = [says()]
    await prefill.run(st.kb.id, 5_000_000)
    assert len(mock.calls) == n + 1
    # 有人反馈答得不对的：不再复用，也不再预先答
    async with UnitOfWork() as s:
        await service.feedback(s, got.id, RuleFeedbackIn(helpful=False), principal=st.alice)
    await prefill.run(st.kb.id, 5_000_000)
    assert len(mock.calls) == n + 1 and f"跳过：{COMMON}" in capsys.readouterr().out
    mock.replies = [says()]
    await ask(st, COMMON)
    assert len(mock.calls) == n + 2


@pytest.mark.parametrize("text", ["nan", "inf", "0", "-1", "abc"])
def test_ac05_bad_cap_is_rejected(text: str):
    assert yuan("0.3") == 300_000
    with pytest.raises(ArgumentTypeError):
        yuan(text)


async def test_ac04_common_question_while_learning():
    st = await new_format()
    of = ids(await add(st.kb.id, STEPS))
    mock.replies = [says(), says()]
    await learn(st, COMMON, of["装货"])
    msg = await last()
    assert "讲解《" not in mock.calls[0][1] and msg.unit_id and not msg.follow_up
    await ask(st, COMMON)
    assert (await last()).reused and len(mock.calls) == 1


async def test_ac04_not_reused_with_other_expansions():
    st = await new_format()
    mock.replies = [says(), says()]
    first = await ask(st, COMMON)
    async with UnitOfWork() as s:
        await s.execute(update(QaMessage).where(QaMessage.id == first.id).values(exts=["X"]))
    await ask(st, COMMON)
    assert len(mock.calls) == 2


async def test_ac02_disagreement_also_counts_half():
    st = await new_format()
    mock.replies = [says(check=True), says(), DIFF]
    await ask(st, "风暴会怎样")
    assert (await last()).review == "DIFF"
    async with UnitOfWork() as s:
        assert await service.book_tokens(s, st.kb.id) == 1500


def at(text: str) -> None:
    now = datetime.fromisoformat(text).replace(tzinfo=clock.DISPLAY_TZ)
    clock.set_clock(clock.FrozenClock(now))


@pytest.mark.real_peak
@pytest.mark.parametrize("start", ["08:49", "08:50", "08:54", "08:59", "13:55", "11:55", "17:59"])
def test_ac03_settlement_never_exceeds_the_reserve(start: str):
    """从预留起 10 分钟内的任何时刻结算，都不超过预留（以前 08:54 预留、08:55 结算会翻倍）。"""
    price = LlmPrice()
    at(f"2026-12-24T{start}:50")
    held, begin = price.hold_micro(1000, 100), clock.now()
    for seconds in range(0, 601, 5):
        clock.set_clock(clock.FrozenClock(begin + timedelta(seconds=seconds)))
        assert price.cost_micro(1000, 0, 100) <= held, seconds


@pytest.mark.real_peak
async def test_ac03_question_that_crosses_into_peak(monkeypatch: pytest.MonkeyPatch):
    st = await new_format()
    at("2026-12-24T08:54:50")
    inner = mock.complete

    async def slow(*a: Any, **kw: Any) -> Any:
        out = await inner(*a, **kw)
        at("2026-12-24T08:55:10")
        return out

    monkeypatch.setattr(mock, "complete", slow)
    mock.replies = [says()]
    await ask(st, "风暴会怎样")
    msg = await last()
    price, user = LlmPrice(), whole.user_prompt("风暴会怎样", ())
    async with UnitOfWork() as s:
        kb = await s.get(RuleKb, st.kb.id)
        assert kb is not None
        system = whole.system_prompt(await load_index(s, kb))
    assert msg.reserved_micro == whole.max_cost(price, system, user)  # 高峰价
    assert 0 < msg.cost_micro <= msg.reserved_micro
    assert msg.cost_micro == price.cost_micro(1000, 0, 100)  # 还没进高峰，按非高峰价


@pytest.mark.real_peak
async def test_ac03_old_format_timeout_settles_at_the_current_price(
    monkeypatch: pytest.MonkeyPatch,
):
    """旧流程超时按最坏情况结算，也只看现在的时段，不往后看。"""
    st = await setup()

    async def cost_at(start: str, end: str) -> tuple[int, int]:
        at(start)

        async def late(*a: Any, **kw: Any) -> Any:
            at(end)
            raise LlmError("超时", billable=True)

        monkeypatch.setattr(mock, "complete", late)
        await ask(st, "风暴会怎样")
        msg = await last()
        return msg.cost_micro, msg.reserved_micro

    plain = await cost_at("2026-12-24T08:00:00", "2026-12-24T08:00:15")
    crossing = await cost_at("2026-12-24T08:49:50", "2026-12-24T08:50:10")
    assert crossing == plain and 0 < plain[0] <= plain[1]


@pytest.mark.real_peak
async def test_ac03_build_reprices_after_waiting():
    """排队期间进入高峰的，按轮到它时的时段预留。"""
    held: list[int] = []

    class Meter(build._Meter):
        async def _hold(self, key: str, amount: int) -> str:  # type: ignore[override]
            held.append(amount)
            return "{}"

    meter = Meter.__new__(Meter)
    build._Meter.__init__(meter, uuid.uuid4(), CLERK, LlmPrice(), 1)
    at("2026-12-24T08:00")
    await meter.complete("s", "u")
    for _ in range(build.PARALLEL):
        await meter._slots.acquire()
    waiting = asyncio.create_task(meter.complete("s", "u2"))
    await asyncio.sleep(0)
    at("2026-12-24T09:30")
    meter._slots.release()
    await waiting
    assert held[1] >= 2 * held[0] - 1


async def test_ac03_prices_saved_before_s34_keep_one_price():
    old = {"price_in": 3000, "price_cached": 50, "price_out": 9000}
    async with UnitOfWork() as s:
        await config.publish(
            s,
            llm_price.SETTINGS_KEY,
            old,
            effective_from=clock.now(),
            store_id=current_store_id(),
        )
    async with UnitOfWork() as s:
        assert (await llm_price.get_price(s)).off_peak_percent == 100


async def test_ac05_prefill_stops_at_the_cap_and_needs_a_published_book():
    st = await new_format()
    assert await prefill.run(st.kb.id, 100) == 0 and not mock.calls
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(QaMessage)) == 0
    with pytest.raises(NotFound):
        await prefill.run(uuid.uuid4(), 1)
