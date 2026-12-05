"""接口幂等（CLAUDE.md 硬性规则 5）。

写接口接受 `Idempotency-Key` 请求头：
- 同一个键、同样的请求体：直接返回第一次的结果，不再执行；
- 同一个键、不同的请求体：返回 409 PLT_IDEMPOTENCY_CONFLICT；
- 并发的两个相同请求：幂等记录和业务写入在同一个事务里，第二个请求的插入会等待第一个
  事务结束——第一个提交，则第二个读到结果直接返回；第一个回滚，则第二个正常执行。
"""

import hashlib
import json
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Header
from fastapi.responses import JSONResponse
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.plt.models import IdempotencyRecord

Result = tuple[int, dict[str, Any]]


def request_hash(body: Any) -> str:
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def require_key(
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=128)] = None,
) -> str:
    if not idempotency_key:
        raise AppError("PLT_IDEMPOTENCY_KEY_REQUIRED", "写操作必须携带 Idempotency-Key 请求头")
    return idempotency_key


async def run(
    session: AsyncSession,
    *,
    scope: str,
    key: str,
    body: Any,
    fn: Callable[[], Awaitable[Result]],
) -> Result:
    digest = request_hash(body)
    inserted = (
        await session.execute(
            insert(IdempotencyRecord)
            .values(id=new_id(), scope=scope, key=key, request_hash=digest)
            .on_conflict_do_nothing(index_elements=["scope", "key"])
            .returning(IdempotencyRecord.id)
        )
    ).scalar_one_or_none()

    if inserted is None:
        existing = (
            await session.execute(
                select(IdempotencyRecord).where(
                    IdempotencyRecord.scope == scope, IdempotencyRecord.key == key
                )
            )
        ).scalar_one()
        if existing.request_hash != digest:
            raise Conflict("PLT_IDEMPOTENCY_CONFLICT", "同一个幂等键对应了不同的请求内容")
        assert existing.response_status is not None and existing.response_body is not None
        return existing.response_status, existing.response_body

    status, response = await fn()
    await session.execute(
        update(IdempotencyRecord)
        .where(IdempotencyRecord.id == inserted)
        .values(response_status=status, response_body=response)
    )
    return status, response


async def respond(
    session: AsyncSession,
    *,
    scope: str,
    key: str,
    body: Any,
    fn: Callable[[], Awaitable[Result]],
) -> JSONResponse:
    """路由用：执行 run，并把结果包装成 JSONResponse（重放时返回第一次的状态码和内容）。"""
    status, response = await run(session, scope=scope, key=key, body=body, fn=fn)
    return JSONResponse(status_code=status, content=response)
