"""S34 提问费用：预留按实际 token、按时段记价、常问问题复用和预先答好。"""

import uuid
from datetime import datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.agt.models import STORE_KEY, AgtDailyCost
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import NotFound
from app.plt.service.llm_price import LlmPrice
from app.rul.adapters.llm import LlmError, mock
from app.rul.models import QaMessage
from app.rul.service import ask as service
from app.rul.service import prefill, whole
from tests.rul.helpers import QUESTIONS, ask, seat
from tests.rul.test_whole import NOTHING, SAME, _clean, last, new_format, says  # noqa: F401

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
        ("2026-12-24T08:54", 1000),
        ("2026-12-24T08:55", 2000),  # 快到高峰
        ("2026-12-24T18:04", 2000),  # 刚过高峰
        ("2026-12-24T18:06", 1000),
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
    assert await prefill.run(st.kb.id, 5) > 0 and len(mock.calls) == n
    out = capsys.readouterr().out
    assert COMMON in out and "没有可用的回答：风暴会丢货物吗" in out
    assert await store_cost() == 0
    got = await ask(st, COMMON)
    assert got.result == "ANSWERED" and (await last()).cost_micro == 0 and len(mock.calls) == n
    # 再跑一次只重答没有可用回答的
    mock.replies = [says()]
    await prefill.run(st.kb.id, 5)
    assert len(mock.calls) == n + 1


async def test_ac05_prefill_stops_at_the_cap_and_needs_a_published_book():
    st = await new_format()
    assert await prefill.run(st.kb.id, 0.0001) == 0 and not mock.calls
    async with UnitOfWork() as s:
        assert await s.scalar(select(func.count()).select_from(QaMessage)) == 0
    with pytest.raises(NotFound):
        await prefill.run(uuid.uuid4(), 1)
