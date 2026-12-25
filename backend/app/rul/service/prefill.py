"""常问问题预先答好（S34）：和顾客提问走同一套流程，之后点到同样的问题直接复用回答。"""

import uuid
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import select

from app.core import db
from app.core.auth import Principal
from app.core.errors import NotFound
from app.plt.service.llm_price import get_price
from app.rul.models import ANSWERED, PUBLISHED, WHOLE, RuleKb, RuleQuestion
from app.rul.schemas import RuleAskIn
from app.rul.service import ask, evaluate, whole
from app.rul.service.retrieval import load_index
from app.rul.service.texts import question_hash, redact

MICRO = 1_000_000


# 记在店长名下，不占顾客和全店的每日上限
ASKER = Principal(
    actor_type="SYSTEM",
    actor_id="rul-prefill",
    user_id=uuid.uuid5(uuid.NAMESPACE_URL, "rul-prefill"),
    role_code="manager",
    permissions=frozenset({"rul.ask"}),
)


async def run(kb_id: uuid.UUID, max_micro: int, tested: Sequence[Path] = ()) -> int:
    """逐题提问并打印，返回花费（微元），不超过 max_micro。

    tested：发布前测试的结果。判为答对的直接存成预答，没答对的不预答（S34 §6a）。

    已有回答的不花钱，所以中断后可以接着跑。
    """
    async with db.UnitOfWork() as s:
        kb = await s.get(RuleKb, kb_id)
        if kb is None or kb.status != PUBLISHED or kb.format != WHOLE:
            raise NotFound("RUL_KB_NOT_FOUND", "没有这份已发布的整本规则库")
        edition = kb.edition_id
        index = await load_index(s, kb)
        system = whole.system_prompt(index)
        q = select(RuleQuestion.text).where(RuleQuestion.kb_id == kb_id)
        texts = list(await s.scalars(q.order_by(RuleQuestion.position)))
    good, wrong = (
        evaluate.ready_answers(evaluate.merge(tested), index, ask.engine_name(kb.format))
        if tested
        else ({}, set())
    )
    spent, asked, kept = 0, 0, 0
    failed: list[str] = []
    bad: list[str] = []
    skipped: list[str] = []
    for text in texts:
        async with db.UnitOfWork() as s:
            if await ask.rejected(s, kb_id, text):
                skipped.append(text)
                continue
            digest = question_hash(redact(text))
            if digest in wrong:
                failed.append(text)
                continue
            worst = whole.max_cost(
                await get_price(s), system, text, await ask.book_tokens(s, kb_id)
            )
        if digest in good:
            await ask.keep(kb_id, text, good[digest], principal=ASKER)
            kept += 1
            continue
        if spent + worst > max_micro:
            print(f"接近 {max_micro / MICRO} 元上限，停在第 {asked + 1} 题")
            break
        body = RuleAskIn(edition_id=edition, question=text)
        out = await ask.ask(body, principal=ASKER, key=str(uuid.uuid4()))
        asked += 1
        cost = await ask.cost_of(out.id)
        spent += cost
        if out.result != ANSWERED:
            bad.append(text)
        print(f"{asked}. {text}\n   [{out.result}] {out.conclusion}｜{out.answer}")
    print(f"共 {len(texts)} 题，用测试结果 {kept} 题，处理 {asked} 题，记账 {spent / MICRO:.4f} 元")
    if bad:
        print("没有可用的回答：" + "、".join(bad))
    if failed:
        print("测试没答对，不预答：" + "、".join(failed))
    if skipped:
        print("有人反馈答得不对，跳过：" + "、".join(skipped))
    return spent
