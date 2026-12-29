"""桌型、桌位、货架、桌位标签（STR-02~04）。"""

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.core.tokens import hash_token, new_token
from app.plt.service import audit, events
from app.str.domain import short_code
from app.str.models import (
    MAINTENANCE,
    TAG_ACTIVE,
    TAG_REVOKED,
    ShelfZone,
    StoreTable,
    TableTag,
    TableType,
)
from app.str.schemas import (
    ShelfIn,
    ShelfOut,
    TableIn,
    TableOut,
    TablePublic,
    TableServiceIn,
    TableTypeIn,
    TableTypeOut,
    TableUpdate,
    TagIssued,
)

# 停用桌位前的检查（S4 注册"有未关闭的桌位会话时不能停用"）。返回不能停用的原因，或 None。
MaintenanceCheck = Callable[[AsyncSession, uuid.UUID], Awaitable[str | None]]
_maintenance_checks: list[MaintenanceCheck] = []


# 给桌位换桌型前的检查（S44）。桌位不为空时是改桌型，为空时是新建桌位；不行时抛出冲突
TypeCheck = Callable[[AsyncSession, uuid.UUID | None, uuid.UUID], Awaitable[None]]
_type_checks: list[TypeCheck] = []


def register_type_check(check: TypeCheck) -> None:
    if check not in _type_checks:
        _type_checks.append(check)


def register_maintenance_check(check: MaintenanceCheck) -> None:
    if check not in _maintenance_checks:
        _maintenance_checks.append(check)


async def _flush_unique(session: AsyncSession, message: str) -> None:
    """flush，并把唯一约束冲突翻译成 409。"""
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise Conflict("STR_CODE_DUPLICATE", message) from exc


async def _audit(
    session: AsyncSession,
    actor: Principal,
    action: str,
    target_type: str,
    target_id: uuid.UUID,
    *,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before=before,
        after=after,
        reason=reason,
    )


# ---------- 桌型 ----------


async def list_table_types(session: AsyncSession) -> list[TableTypeOut]:
    rows = await session.scalars(
        select(TableType)
        .where(TableType.store_id == current_store_id())
        .order_by(TableType.sort, TableType.code)
    )
    return [TableTypeOut.model_validate(r) for r in rows]


async def create_table_type(
    session: AsyncSession, data: TableTypeIn, *, actor: Principal
) -> TableTypeOut:
    row = TableType(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(row)
    await _flush_unique(session, f"桌型编号 {data.code} 已存在")
    out = TableTypeOut.model_validate(row)
    await _audit(
        session,
        actor,
        "str.table_type.create",
        "table_type",
        row.id,
        after=out.model_dump(mode="json"),
    )
    return out


async def update_table_type(
    session: AsyncSession, type_id: uuid.UUID, data: TableTypeIn, *, actor: Principal
) -> TableTypeOut:
    row = await session.get(TableType, type_id, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("STR_TABLE_TYPE_NOT_FOUND", "桌型不存在")
    before = TableTypeOut.model_validate(row).model_dump(mode="json")
    row.code, row.name, row.sort = data.code, data.name, data.sort
    await _flush_unique(session, f"桌型编号 {data.code} 已存在")
    out = TableTypeOut.model_validate(row)
    await _audit(
        session,
        actor,
        "str.table_type.update",
        "table_type",
        row.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


async def _check_table_type(session: AsyncSession, type_id: uuid.UUID) -> None:
    row = await session.get(TableType, type_id)
    if row is None or row.store_id != current_store_id():
        raise AppError("STR_TABLE_TYPE_NOT_FOUND", "桌型不存在")


async def _check_type_use(
    session: AsyncSession, table_id: uuid.UUID | None, type_id: uuid.UUID
) -> None:
    for check in _type_checks:
        await check(session, table_id, type_id)


# ---------- 桌位 ----------


async def list_tables(session: AsyncSession) -> list[TableOut]:
    rows = await session.scalars(
        select(StoreTable)
        .where(StoreTable.store_id == current_store_id())
        .order_by(StoreTable.code)
    )
    return [TableOut.model_validate(r) for r in rows]


async def _load_table(
    session: AsyncSession, table_id: uuid.UUID, *, lock: bool = False
) -> StoreTable:
    row = await session.get(StoreTable, table_id, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("STR_TABLE_NOT_FOUND", "桌位不存在")
    return row


async def get_table(session: AsyncSession, table_id: uuid.UUID) -> TableOut:
    return TableOut.model_validate(await _load_table(session, table_id))


async def hold_table(session: AsyncSession, table_id: uuid.UUID) -> TableOut:
    """读桌位并加共享锁到事务结束：入桌、换桌期间不能改桌型或停用（S44）。"""
    row = await session.scalar(
        select(StoreTable)
        .where(StoreTable.id == table_id, StoreTable.store_id == current_store_id())
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if row is None:
        raise NotFound("STR_TABLE_NOT_FOUND", "桌位不存在")
    return TableOut.model_validate(row)


async def _check_short_code(
    session: AsyncSession, data: TableIn, exclude: uuid.UUID | None = None
) -> None:
    """简称（或去前导零后的编号）不能与同店其他桌撞车，否则访客编号会重复（R35）。"""
    mine = short_code(data.code, data.short_name)
    stmt = select(StoreTable.code, StoreTable.short_name).where(
        StoreTable.store_id == current_store_id()
    )
    if exclude is not None:
        stmt = stmt.where(StoreTable.id != exclude)
    rows = await session.execute(stmt)
    for code, short_name in rows:
        if code != data.code and short_code(code, short_name) == mine:
            raise Conflict("STR_SHORT_NAME_TAKEN", f"简称 {mine} 与桌位 {code} 重复，请换一个简称")


async def create_table(session: AsyncSession, data: TableIn, *, actor: Principal) -> TableOut:
    await _check_table_type(session, data.table_type_id)
    await _check_type_use(session, None, data.table_type_id)
    await _check_short_code(session, data)
    row = StoreTable(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(row)
    await _flush_unique(session, f"桌位编号 {data.code} 已存在")
    await session.refresh(row)
    out = TableOut.model_validate(row)
    await _audit(
        session, actor, "str.table.create", "table", row.id, after=out.model_dump(mode="json")
    )
    return out


async def update_table(
    session: AsyncSession, table_id: uuid.UUID, data: TableUpdate, *, actor: Principal
) -> TableOut:
    row = await _load_table(session, table_id, lock=True)
    if row.version != data.version:
        raise Conflict("STR_VERSION_CONFLICT", "桌位已被他人修改，请刷新后重试")
    await _check_table_type(session, data.table_type_id)
    if data.table_type_id != row.table_type_id:
        await _check_type_use(session, row.id, data.table_type_id)
    await _check_short_code(session, data, exclude=row.id)
    before = TableOut.model_validate(row).model_dump(mode="json")
    for field, value in data.model_dump(exclude={"version"}).items():
        setattr(row, field, value)
    row.version += 1
    await _flush_unique(session, f"桌位编号 {data.code} 已存在")
    out = TableOut.model_validate(row)
    await _audit(
        session,
        actor,
        "str.table.update",
        "table",
        row.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


async def set_table_service(
    session: AsyncSession, table_id: uuid.UUID, data: TableServiceIn, *, actor: Principal
) -> TableOut:
    """停用 / 恢复桌位（需原因，str.table.maintain）。"""
    row = await _load_table(session, table_id, lock=True)
    if row.version != data.version:
        raise Conflict("STR_VERSION_CONFLICT", "桌位已被他人修改，请刷新后重试")
    if row.service_status == data.service_status:
        return TableOut.model_validate(row)
    if data.service_status == MAINTENANCE:
        for check in _maintenance_checks:
            problem = await check(session, row.id)
            if problem:
                raise Conflict("STR_TABLE_IN_USE", problem)
    before = row.service_status
    row.service_status = data.service_status
    row.version += 1
    await session.flush()
    await _audit(
        session,
        actor,
        "str.table.service",
        "table",
        row.id,
        before={"service_status": before},
        after={"service_status": row.service_status},
        reason=data.reason,
    )
    await events.publish(
        session,
        "TABLE_SERVICE_CHANGED",
        {"table_id": str(row.id), "service_status": row.service_status, "reason": data.reason},
        entity_refs={"table_id": str(row.id)},
        entity_key=f"table:{row.id}",
        actor=actor,
        source_type="STAFF_REPORTED",
    )
    return TableOut.model_validate(row)


# ---------- 货架 ----------


async def get_shelf(session: AsyncSession, shelf_id: uuid.UUID) -> ShelfOut | None:
    """给其他模块用（GAM 校验归属货架层）：不存在或不属于本店时返回 None。"""
    row = await session.get(ShelfZone, shelf_id)
    if row is None or row.store_id != current_store_id():
        return None
    return ShelfOut.model_validate(row)


async def list_shelves(session: AsyncSession) -> list[ShelfOut]:
    rows = await session.scalars(
        select(ShelfZone).where(ShelfZone.store_id == current_store_id()).order_by(ShelfZone.code)
    )
    return [ShelfOut.model_validate(r) for r in rows]


async def _check_parent(
    session: AsyncSession, parent_id: uuid.UUID | None, self_id: uuid.UUID | None
) -> None:
    if parent_id is None:
        return
    parent = await session.get(ShelfZone, parent_id)
    if parent is None or parent.store_id != current_store_id():
        raise AppError("STR_SHELF_NOT_FOUND", "上级货架不存在")
    if parent.parent_id is not None or parent_id == self_id:
        raise AppError("STR_SHELF_LEVEL", "货架只有两级：货架 → 层")


async def create_shelf(session: AsyncSession, data: ShelfIn, *, actor: Principal) -> ShelfOut:
    await _check_parent(session, data.parent_id, None)
    row = ShelfZone(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(row)
    await _flush_unique(session, f"货架编号 {data.code} 已存在")
    out = ShelfOut.model_validate(row)
    await _audit(
        session, actor, "str.shelf.create", "shelf", row.id, after=out.model_dump(mode="json")
    )
    return out


async def update_shelf(
    session: AsyncSession, shelf_id: uuid.UUID, data: ShelfIn, *, actor: Principal
) -> ShelfOut:
    row = await session.get(ShelfZone, shelf_id, with_for_update=True)
    if row is None or row.store_id != current_store_id():
        raise NotFound("STR_SHELF_NOT_FOUND", "货架不存在")
    await _check_parent(session, data.parent_id, row.id)
    if data.parent_id is not None:
        has_children = (
            await session.execute(
                select(ShelfZone.id).where(ShelfZone.parent_id == row.id).limit(1)
            )
        ).first()
        if has_children:
            raise AppError("STR_SHELF_LEVEL", "货架只有两级：有下级的货架不能挂到别的货架下")
    before = ShelfOut.model_validate(row).model_dump(mode="json")
    row.code, row.name, row.parent_id = data.code, data.name, data.parent_id
    await _flush_unique(session, f"货架编号 {data.code} 已存在")
    out = ShelfOut.model_validate(row)
    await _audit(
        session,
        actor,
        "str.shelf.update",
        "shelf",
        row.id,
        before=before,
        after=out.model_dump(mode="json"),
    )
    return out


# ---------- 桌位标签 ----------


def tag_url(token: str, kind: str = "QR") -> str:
    """NFC 标签的链接带 ?via=nfc，用来区分扫码和碰 NFC（埋点 entry，tracking.md §3）。"""
    url = f"{get_settings().public_base_url.rstrip('/')}/t/{token}"
    return f"{url}?via=nfc" if kind == "NFC" else url


async def issue_tag(
    session: AsyncSession, table_id: uuid.UUID, kind: str, *, actor: Principal
) -> TagIssued:
    """发放或更换标签：同一张桌同一种标签只有一个有效，旧标签立即失效。"""
    row = await _load_table(session, table_id, lock=True)
    now = clock.now()
    revoked = await session.execute(
        update(TableTag)
        .where(TableTag.table_id == row.id, TableTag.kind == kind, TableTag.status == TAG_ACTIVE)
        .values(status=TAG_REVOKED, revoked_at=now)
        .returning(TableTag.id)
    )
    replaced = [str(r) for r in revoked.scalars()]
    token = new_token(16)
    session.add(
        TableTag(
            id=new_id(), table_id=row.id, kind=kind, token_hash=hash_token(token), issued_at=now
        )
    )
    await session.flush()
    await _audit(
        session,
        actor,
        "str.table_tag.issue",
        "table",
        row.id,
        after={"kind": kind, "replaced": len(replaced)},
    )
    await events.publish(
        session,
        "TABLE_TAG_ISSUED",
        {"table_id": str(row.id), "kind": kind},
        entity_refs={"table_id": str(row.id)},
        entity_key=f"table:{row.id}",
        actor=actor,
    )
    return TagIssued(table_id=row.id, kind=kind, token=token, url=tag_url(token, kind))


async def resolve_tag(session: AsyncSession, token: str) -> TablePublic:
    """标签令牌 → 桌位公开信息。已更换的旧标签返回 410，不泄露桌位信息。"""
    tag = (
        await session.execute(select(TableTag).where(TableTag.token_hash == hash_token(token)))
    ).scalar_one_or_none()
    if tag is None:
        raise NotFound("STR_TAG_NOT_FOUND", "无法识别的桌位标签")
    if tag.status != TAG_ACTIVE:
        raise AppError("STR_TAG_REVOKED", "标签已失效，请联系店员", status_code=410)
    table = await session.get(StoreTable, tag.table_id)
    assert table is not None
    table_type = await session.get(TableType, table.table_type_id)
    assert table_type is not None
    return TablePublic(
        id=table.id,
        code=table.code,
        name=table.name,
        table_type_name=table_type.name,
        capacity=table.capacity,
        service_status=table.service_status,
    )
