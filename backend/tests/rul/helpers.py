"""规则助手测试数据：虚构桌游《星港商人》，规则为自编，与任何真实桌游无关。"""

import uuid
from typing import Any

import app.agt.hooks  # noqa: F401 — 规则问答的费用记在 AGT 的账本里
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.gam import service as gam
from app.gam.schemas import PlaceIn
from app.rul.adapters.llm import mock
from app.rul.models import RuleKb
from app.rul.schemas import EvalResult, KbFile, RuleAskIn, RuleMessageOut, RulSettings
from app.rul.service import ask as service
from app.rul.service import kb as kbs
from app.rul.service import settings
from tests.gam.helpers import MANAGER, World, make_copy, make_world
from tests.ses.helpers import CLERK, Tables, customer, identity_code, make_tables, register

SECTIONS: list[dict[str, Any]] = [
    {"code": "S01", "title": "目标", "text": "最先集齐 5 座灯塔的玩家获胜。"},
    {"code": "S02", "title": "装货", "text": "每回合最多装 3 箱货物。货舱满了就不能再装。"},
    {"code": "S03", "title": "停靠费", "text": "停靠在别人的码头时，支付 2 枚金币给码头主人。"},
    {"code": "S04", "title": "风暴", "text": "掷出风暴时，所有船只后退 4 格，但不会丢失货物。"},
    {"code": "S05", "title": "结束一", "text": "结束阶段先弃掉多余的手牌，最多留 6 张。"},
    {"code": "S06", "title": "结束二", "text": "然后补满市场的 8 个空位。"},
    {
        "code": "S07",
        "title": "结束阶段完整流程",
        "text": "结束阶段先弃掉多余的手牌，最多留 6 张。然后补满市场的 8 个空位。",
        "covers": ["S05", "S06"],
    },
]
PATCHES: list[dict[str, Any]] = [
    {
        "code": "P01",
        "kind": "ERRATA",
        "text": "停靠费改为 3 枚金币，规则书写的 2 枚已被勘误取代。",
        "basis": "官方勘误第 1 页",
        "sections": ["S03"],
        "supersedes": [{"section": "S03", "text": "支付 2 枚金币给码头主人"}],
    },
    {
        "code": "P02",
        "kind": "UNCLEAR",
        "text": "两人同时集齐灯塔时怎么算，规则没写清楚。",
        "basis": "规则书第 1 页",
        "sections": ["S01"],
        "status": "UNCLEAR",
    },
    {
        "code": "P03",
        "kind": "PITFALL",
        "text": "这张卡还没有核对，不能使用。",
        "basis": "待查",
        "sections": ["S02"],
        "status": "PENDING",
    },
]

QUESTIONS: list[dict[str, Any]] = [
    {"text": "获胜条件是什么", "refs": ["S01"]},
    {"text": "风暴后退几格", "refs": ["S04"]},
    {"text": "停靠费是多少", "kind": "PITFALL", "refs": ["P01"]},
    {"text": "风暴会丢货物吗", "kind": "PITFALL", "refs": ["S04"]},
]


def kb_file(edition_code: str, **kw: Any) -> KbFile:
    data = {
        "edition_code": edition_code,
        "name": "星港商人",
        "language": "中文",
        "rulebook_version": "1.0",
        "sources": [
            {"doc": "book", "name": "规则书", "origin": "测试自编", "license_note": "自编"}
        ],
        "sections": [
            {"doc": "book", "page": i + 1, "origin": "ORIGINAL", **s}
            for i, s in enumerate(SECTIONS)
        ],
        "patches": [{"source_level": "A", "status": "AUTO", **p} for p in PATCHES],
        "synonyms": [{"aliases": ["过路钱", "买路钱"], "term": "停靠费"}],
        "questions": QUESTIONS,
    }
    return KbFile.model_validate(data | kw)


async def draft(edition_code: str, *, passed: bool = True, **kw: Any) -> RuleKb:
    async with UnitOfWork() as s:
        kb = await kbs.import_kb(s, kb_file(edition_code, **kw), actor=MANAGER)
        await kbs.record_eval(
            s, kb.id, EvalResult(passed=passed, engine=service.engine_name(), counts={})
        )
        return kb


async def publish(kb_id: uuid.UUID) -> RuleKb:
    async with UnitOfWork() as s:
        return await kbs.publish(s, kb_id, actor=MANAGER)


async def configure(**kw: Any) -> None:
    async with UnitOfWork() as s:
        await settings.put_settings(s, RulSettings(**({"enabled": True} | kw)), actor=MANAGER)


class Setup:
    """T001 上有顾客 alice，桌上放着已发布资料的《星港商人》。"""

    tables: Tables
    world: World
    alice: Principal
    edition: Any
    copy: Any
    kb: RuleKb


async def setup(**config: Any) -> Setup:
    mock.reset()
    out = Setup()
    out.tables = await make_tables()
    out.world = await make_world()
    _, out.edition, out.copy = await make_copy(out.world, "星港商人")
    await configure(**config)
    out.kb = await publish((await draft(out.edition.code)).id)
    out.alice = await seat("alice", out.tables)
    async with UnitOfWork() as s:
        await gam.place(s, out.copy.id, PlaceIn(table_id=out.tables.ids["T001"]), actor=CLERK)
    return out


async def seat(name: str, tables: Tables, table: str = "T001") -> Principal:
    p = await customer(name)
    await register(tables.ids[table], 1, [await identity_code(p)])
    return p


async def ask(
    st: Setup,
    question: str,
    *,
    by: Principal | None = None,
    key: str | None = None,
    session_id: uuid.UUID | None = None,
) -> RuleMessageOut:
    return await service.ask(
        RuleAskIn(edition_id=st.edition.id, question=question, session_id=session_id),
        principal=by or st.alice,
        key=key or str(new_id()),
    )


def reply(answer: str, *cites: tuple[str, str], **kw: Any) -> dict[str, Any]:
    return {
        "reason": "ANSWERED",
        "conclusion": "结论如下",
        "answer": answer,
        "cites": [{"id": i, "quote": q} for i, q in cites],
    } | kw


STORM = reply("后退 4 格，货物不会丢。", ("S04", "所有船只后退 4 格"))
