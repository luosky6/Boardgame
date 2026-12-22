"""S27b 待确认卡片（验收用例 S27b-AC-01~12）。只用模拟模型，不联网。

确认后的执行按真实流程走：用卡片编号作幂等键、请求编号带卡片编号，调用原接口。
"""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text, update

from app.agt.adapters.llm import ToolCall
from app.agt.adapters.llm import mock as agent
from app.agt.models import AgtCard, AgtTurn
from app.agt.schemas import AgtSettings, TurnIn, TurnOut
from app.agt.service import loop
from app.agt.service import settings as agt_settings
from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.ids import new_id
from app.ops.models import ServiceTicket
from app.plt.models import AuditLog, IdempotencyRecord
from tests.gam.helpers import CLERK, MANAGER, make_copy
from tests.plt.helpers import client
from tests.rul.helpers import Setup, setup
from tests.ses.helpers import customer

NET = "10.0.0.1"


@pytest.fixture
async def st() -> Setup:
    agent.reset()
    out = await setup()
    yield out
    agent.reset()


async def turn(text_: str, by: Principal | None, **kw: Any) -> TurnOut:
    return await loop.turn(TurnIn(text=text_, **kw), by, network=NET, key=str(new_id()))


def card_of(out: TurnOut, i: int = 0) -> dict[str, Any]:
    assert out.agent is not None
    confirms = [c for c in out.agent.cards if c.kind == "CONFIRM"]
    assert confirms, out.agent
    data = confirms[i].data
    assert data is not None
    return data


async def post(by: Principal, path: str, body: Any = None, **headers: str) -> Any:
    async with client(by) as c:
        return await c.post(path, json=body, headers=headers)


async def confirm(by: Principal, card_id: str) -> Any:
    return await post(by, f"/api/v1/agt/cards/{card_id}/confirm")


async def execute(by: Principal, card_id: str) -> Any:
    """客户端确认后的做法：用卡片编号作幂等键调用原接口，再上报结果。"""
    r = await confirm(by, card_id)
    assert r.status_code == 200, r.text
    d = r.json()
    head = {"Idempotency-Key": card_id, "X-Request-ID": f"agtcard-{card_id}"}
    p = d["params"]
    if d["action"] == "CALL_STAFF":
        res = await post(by, "/api/v1/ops/me/tickets", {"type": p["type"]}, **head)
    elif d["action"] == "CLAIM_TICKET":
        res = await post(by, f"/api/v1/ops/tickets/{p['ticket_id']}/claim", **head)
    elif d["action"] == "RESHELVE":
        res = await post(by, "/api/v1/gam/copies/reshelve", {"copy_ids": p["copy_ids"]}, **head)
    else:
        raise AssertionError(d["action"])
    code = None if res.is_success else res.json().get("code")
    rep = await post(
        by, f"/api/v1/agt/cards/{card_id}/result", {"ok": res.is_success, "code": code}
    )
    assert rep.status_code == 204
    return res


async def tickets() -> list[ServiceTicket]:
    async with UnitOfWork() as s:
        return list(await s.scalars(select(ServiceTicket)))


async def agt_config(**kw: Any) -> None:
    async with UnitOfWork() as s:
        await agt_settings.put_settings(s, AgtSettings(**kw), actor=MANAGER)


async def test_call_staff_card_executes_once(st: Setup):
    """AC-01、02、03、11"""
    agent.script = [ToolCall("c1", "propose_call_staff", {"type": "TEACH"}), "请点卡片上的确认。"]
    out = await turn("帮我叫个店员教一下", st.alice)
    card = card_of(out)
    assert card["action"] == "CALL_STAFF"
    assert card["display"] == {"type": "TEACH", "table": "T001"}
    assert await tickets() == []  # AC-01：只出卡片
    model_view = repr(agent.calls[-1][1][-1])  # 最后一条是交给模型的工具结果
    assert "待确认" in model_view and str(st.alice.user_id) not in model_view  # AC-11

    r = await execute(st.alice, card["card_id"])
    assert r.status_code == 200, r.text
    (t,) = await tickets()
    assert t.type == "TEACH"
    async with UnitOfWork() as s:
        c = await s.get(AgtCard, uuid.UUID(card["card_id"]))
        assert c is not None and c.status == "CONFIRMED" and c.result == "OK"
        turn_row = await s.get(AgtTurn, c.turn_id)
        assert turn_row is not None and turn_row.cards == 1

    again = await execute(st.alice, card["card_id"])  # AC-03
    assert again.status_code == 200 and again.json() == r.json()
    assert len(await tickets()) == 1


async def test_expired_cancelled_and_others_cards(st: Setup):
    """AC-04、05、09"""
    agent.script = [ToolCall("c1", "propose_call_staff", {}), "好的"]
    card = card_of(await turn("叫店员", st.alice))
    bob = await customer("bob")
    for path in ("confirm", "cancel"):
        r = await post(bob, f"/api/v1/agt/cards/{card['card_id']}/{path}")
        assert r.status_code == 404  # AC-05
    async with UnitOfWork() as s:
        await s.execute(update(AgtCard).values(expires_at=clock.now() - timedelta(seconds=1)))
    r = await confirm(st.alice, card["card_id"])
    assert r.status_code == 409 and r.json()["code"] == "AGT_CARD_EXPIRED"  # AC-04

    agent.script = [ToolCall("c1", "propose_call_staff", {}), "好的"]
    card = card_of(await turn("叫店员", st.alice))
    r = await post(st.alice, f"/api/v1/agt/cards/{card['card_id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    r = await confirm(st.alice, card["card_id"])
    assert r.status_code == 409 and r.json()["code"] == "AGT_CARD_CANCELLED"  # AC-09
    assert await tickets() == []


async def test_unseated_customer_gets_no_call_card(st: Setup):
    """AC-06"""
    await agt_config(visitor_free_form=True)
    bob = await customer("bob")
    agent.script = [ToolCall("c1", "propose_call_staff", {}), "好的"]
    out = await turn("帮我叫个店员", bob)
    assert out.agent is not None and not [c for c in out.agent.cards if c.kind == "CONFIRM"]
    async with UnitOfWork() as s:
        assert (await s.execute(select(func.count()).select_from(AgtCard))).scalar_one() == 0


async def test_staff_claims_ticket_through_card(st: Setup):
    """AC-07"""
    await post(st.alice, "/api/v1/ops/me/tickets", {"type": "CALL"}, **{"Idempotency-Key": "k1"})
    agent.script = [ToolCall("c1", "propose_claim_ticket", {"table": "t001"}), "请确认。"]
    card = card_of(await turn("领一下 1 号桌的工单", CLERK))
    assert card["action"] == "CLAIM_TICKET" and card["display"]["table"] == "T001"
    r = await execute(CLERK, card["card_id"])
    assert r.status_code == 200, r.text
    (t,) = await tickets()
    assert t.status == "IN_PROGRESS" and t.assignee_staff_id == CLERK.staff_id
    # 领取工单不写审计；执行记录在原接口的幂等记录里，按卡片编号可查
    async with UnitOfWork() as s:
        keys = list(await s.scalars(select(IdempotencyRecord.key)))
    assert card["card_id"] in keys


async def _to_reshelve(st: Setup) -> Any:
    _, _, copy = await make_copy(st.world, "璀璨宝石")
    async with UnitOfWork() as s:
        await s.execute(
            text("UPDATE gam.game_copy SET status = 'TO_RESHELVE' WHERE asset_id = :id"),
            {"id": copy.id},
        )
    return copy


async def test_reshelve_denied_after_permission_removed(st: Setup):
    """AC-08：生成卡片后被收回 gam.reshelve"""
    copy = await _to_reshelve(st)
    agent.script = [ToolCall("c1", "propose_reshelve", {"copies": [copy.code]}), "请确认。"]
    card = card_of(await turn(f"{copy.code} 归位", CLERK))
    assert card["display"]["copies"][0]["code"] == copy.code
    weaker = Principal(
        actor_type=CLERK.actor_type,
        actor_id=CLERK.actor_id,
        staff_id=CLERK.staff_id,
        role_code=CLERK.role_code,
        permissions=CLERK.permissions - {"gam.reshelve"},
    )
    r = await confirm(weaker, card["card_id"])
    assert r.status_code == 403 and r.json()["code"] == "AGT_CARD_DENIED"
    r = await execute(CLERK, card["card_id"])
    assert r.status_code == 200 and r.json() == {"reshelved": 1}
    async with UnitOfWork() as s:
        tagged = list(
            await s.scalars(
                select(AuditLog.action).where(AuditLog.request_id == f"agtcard-{card['card_id']}")
            )
        )
    assert tagged  # 原接口写审计的，请求编号带卡片编号（store-assistant §8）


async def test_disabled_action_rejects_old_cards(st: Setup):
    """AC-12"""
    copy = await _to_reshelve(st)
    agent.script = [ToolCall("c1", "propose_reshelve", {"copies": [copy.code]}), "请确认。"]
    card = card_of(await turn(f"{copy.code} 归位", CLERK))
    await agt_config(disabled_tools=["propose_reshelve"])
    r = await confirm(CLERK, card["card_id"])
    assert r.status_code == 403
    agent.script = ["好的"]
    await turn("把待归位的都归位", CLERK)
    assert "propose_reshelve" not in {t.name for t in agent.calls[-1][2]}


async def test_reserve_card_only_opens_page(st: Setup):
    """AC-10"""
    tomorrow = (clock.now().astimezone(clock.DISPLAY_TZ) + timedelta(days=1)).date()
    args = {"date": str(tomorrow), "time": "19:00", "party_size": 4}
    agent.script = [ToolCall("c1", "propose_reserve", args), "请点卡片去预约页。"]
    card = card_of(await turn("明天晚上 7 点 4 个人订桌", st.alice))
    assert card["action"] == "OPEN_RESERVE"
    assert card["display"] == {"date": str(tomorrow), "time": "19:00", "size": 4}
    r = await confirm(st.alice, card["card_id"])
    assert r.status_code == 200 and r.json()["params"]["size"] == 4


async def test_card_limit_per_turn(st: Setup):
    """一轮最多 turn_cards 张"""
    await agt_config(turn_cards=1)
    agent.script = [
        ToolCall("c1", "propose_call_staff", {}),
        ToolCall("c2", "propose_call_staff", {"type": "CLEAN"}),
        "好的",
    ]
    out = await turn("叫店员，再来收拾桌子", st.alice)
    assert out.agent is not None
    assert len([c for c in out.agent.cards if c.kind == "CONFIRM"]) == 1
