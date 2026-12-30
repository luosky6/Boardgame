"""接口幂等（CLAUDE.md 硬性规则 5）。

写接口接受 `Idempotency-Key` 请求头：
- 同一个键、同样的请求体：直接返回第一次的结果，不再执行；
- 同一个键、不同的请求体：返回 409 PLT_IDEMPOTENCY_CONFLICT；
- 并发的两个相同请求：幂等记录和业务写入在同一个事务里，第二个请求的插入会等待第一个
  事务结束——第一个提交，则第二个读到结果直接返回；第一个回滚，则第二个正常执行。

记录一直保留（删了的话，很久以前的请求再发一次会重复执行），但里面的个人资料会清掉（S49）：
满 24 小时清昵称、头像和脱敏手机号；顾客注销时清空本人全部记录的内容。
"""

import hashlib
import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Annotated, Any

from fastapi import Header
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import AppError, Conflict
from app.core.ids import new_id
from app.plt.models import IdempotencyRecord

Result = tuple[int, dict[str, Any]]

# 接口响应里属于顾客资料的字段；新增这类字段要加进来（test_idempotency_privacy.py 会检查）
PERSONAL_FIELDS = frozenset(
    {"nickname", "user_nickname", "organizer_nickname", "avatar_url", "phone_masked"}
)
# 对局记录里一起玩的人（昵称列表）：保留人数，名字换成通用称呼
PERSONAL_LISTS = {"mates": "同桌顾客"}
PERSONAL_KEPT = timedelta(hours=24)
CLEAN_BATCH = 2000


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


def _strip(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _strip_field(k, v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip(v) for v in value]
    return value


def _strip_field(key: str, value: Any) -> Any:
    if key in PERSONAL_FIELDS:
        return None
    if key in PERSONAL_LISTS and isinstance(value, list):
        return [PERSONAL_LISTS[key] if isinstance(v, str) else _strip(v) for v in value]
    return _strip(value)


async def clean_personal(session: AsyncSession) -> int:
    """清掉满 24 小时的记录里的顾客资料，其他内容不变。返回处理的条数。"""
    rows = (
        await session.execute(
            select(IdempotencyRecord.id, IdempotencyRecord.response_body)
            .where(
                IdempotencyRecord.cleaned_at.is_(None),
                IdempotencyRecord.created_at < clock.now() - PERSONAL_KEPT,
            )
            .order_by(IdempotencyRecord.created_at)
            .limit(CLEAN_BATCH)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for rid, body in rows:
        stripped = _strip(body)
        if stripped != body:
            await session.execute(
                update(IdempotencyRecord)
                .where(IdempotencyRecord.id == rid)
                .values(response_body=stripped)
            )
    if rows:
        await session.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.id.in_([r.id for r in rows]))
            .values(cleaned_at=clock.now())
        )
    return len(rows)


async def forget_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    """顾客注销：清空本人发起的写操作记录的内容。范围名以操作人编号结尾；账号已不能登录，不会再重放。"""
    await session.execute(
        update(IdempotencyRecord)
        .where(func.right(IdempotencyRecord.scope, 37) == f":{user_id}")
        .values(response_body={}, request_hash="", cleaned_at=clock.now())
    )
