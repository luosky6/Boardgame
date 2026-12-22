"""待确认卡片的确认、取消、结果上报（S27b，store-assistant §4）。

卡片由提议工具生成（tools.py）。这里不执行业务：确认只核对"本人、未取消、未过期、现在仍有权限"，
然后把原接口要用的参数交还客户端；客户端用卡片编号作幂等键调用原接口。
"""

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import CANCELLED, CONFIRMED, PROPOSED, AgtCard
from app.agt.schemas import CardDecision, CardReport
from app.agt.service import tools, wbtools
from app.agt.service.settings import get_settings
from app.agt.service.subject import Subject, subject_of
from app.core import clock
from app.core.auth import Principal
from app.core.errors import Conflict, Forbidden, NotFound
from app.core.store import current_store_id

# 动作 → 生成它的提议工具（确认时按这个工具重新检查权限和开关）
TOOL_OF = {
    "CALL_STAFF": "propose_call_staff",
    "WISH": "propose_wish",
    "OPEN_RESERVE": "propose_reserve",
    "OPEN_GAME": "propose_open_game",
    "CLAIM_TICKET": "propose_claim_ticket",
    "RESHELVE": "propose_reshelve",
    **wbtools.TOOL_OF,  # S27d 工作台
}


async def _mine(session: AsyncSession, card_id: uuid.UUID, principal: Principal) -> AgtCard:
    card = await session.get(AgtCard, card_id, with_for_update=True)
    who = await subject_of(session, principal)
    if card is None or card.store_id != current_store_id() or card.subject_key != who.key:
        raise NotFound("AGT_CARD_NOT_FOUND", "没有这张卡片")
    return card


def _decision(card: AgtCard) -> CardDecision:
    return CardDecision(card_id=card.id, action=card.action, params=card.params, status=card.status)


async def confirm(session: AsyncSession, card_id: uuid.UUID, principal: Principal) -> CardDecision:
    card = await _mine(session, card_id, principal)
    if card.status == CANCELLED:
        raise Conflict("AGT_CARD_CANCELLED", "这张卡片已经取消")
    if card.status == CONFIRMED:
        return _decision(card)  # 再点一次：交还同样的参数，原接口按卡片编号幂等
    if card.expires_at <= clock.now():
        raise Conflict("AGT_CARD_EXPIRED", "卡片已过期，请重新问一次")
    name = TOOL_OF[card.action]
    s = await get_settings(session)
    who = await subject_of(session, principal)
    if name in s.disabled_tools or not tools.TOOLS[name].allowed(who):
        raise Forbidden("AGT_CARD_DENIED", "现在不能执行这张卡片")
    if card.action == "CONFIG":
        await _check_config(card, who)
    card.status = CONFIRMED
    card.decided_at = clock.now()
    return _decision(card)


async def _check_config(card: AgtCard, who: Subject) -> None:
    """改设置卡片（S27d）：原接口没有版本号，这里比较当前设置和卡片里的"改前"，
    期间被别处改过就拒绝，不覆盖别人的改动（AC-05）。"""
    target = str(card.params["target"])
    if not wbtools.may(who, wbtools.TARGETS[target].permission):
        raise Forbidden("AGT_CARD_DENIED", "现在不能执行这张卡片")
    if await wbtools.current_config(target) != card.params["before"]:
        raise Conflict("AGT_CARD_STALE", "设置在卡片生成后被改过，请重新问一次")


async def cancel(session: AsyncSession, card_id: uuid.UUID, principal: Principal) -> CardDecision:
    card = await _mine(session, card_id, principal)
    if card.status == CONFIRMED:
        raise Conflict("AGT_CARD_CONFIRMED", "这张卡片已经确认")
    if card.status == PROPOSED:
        card.status = CANCELLED
        card.decided_at = clock.now()
    return _decision(card)


async def report(
    session: AsyncSession, card_id: uuid.UUID, body: CardReport, principal: Principal
) -> None:
    """客户端报告原接口的结果，只用于运行记录；成功之前可以重报（S27e：失败后能再试）。"""
    card = await _mine(session, card_id, principal)
    if card.status != CONFIRMED:
        raise Conflict("AGT_CARD_NOT_CONFIRMED", "卡片还没确认")
    if card.result != "OK":
        card.result = "OK" if body.ok else (body.code or "ERROR")
        card.reported_at = clock.now()


def summary(cards: list[AgtCard]) -> dict[str, Any]:
    return {
        "cards": len(cards),
        "confirmed": sum(1 for c in cards if c.status == CONFIRMED),
        "executed": sum(1 for c in cards if c.result == "OK"),
    }
