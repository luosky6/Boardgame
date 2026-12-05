"""只在 dev / test 环境注册的接口（生产环境不会注册）。

/_test/echo 用来验证：幂等、事务提交与回滚、事件发布、审计。
"""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.core.auth import CurrentPrincipal
from app.core.db import DbSession
from app.core.errors import AppError
from app.core.money import Fen
from app.plt.service import audit, events, idempotency

router = APIRouter(prefix="/_test", tags=["dev"], include_in_schema=False)


class EchoIn(BaseModel):
    value: str
    amount_fen: Fen = 0
    fail: bool = False
    delay_ms: int = 0


@router.post("/echo")
async def echo(
    body: EchoIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: Annotated[str, Depends(idempotency.require_key)],
) -> JSONResponse:
    async def do() -> idempotency.Result:
        audit_id = await audit.record(
            session, actor=principal, action="test.echo", target_type="test", target_id=body.value
        )
        event_id = await events.publish(
            session,
            "TEST_ECHOED",
            {"value": body.value, "amount_fen": body.amount_fen},
            entity_key=f"test:{body.value}",
            actor=principal,
            idempotency_key=key,
        )
        if body.delay_ms:
            await asyncio.sleep(body.delay_ms / 1000)
        if body.fail:
            raise AppError("PLT_TEST_FAILED", "按要求失败")
        return 201, {"value": body.value, "audit_id": str(audit_id), "event_id": str(event_id)}

    status, response = await idempotency.run(
        session, scope="test.echo", key=key, body=body.model_dump(), fn=do
    )
    return JSONResponse(status_code=status, content=response)
