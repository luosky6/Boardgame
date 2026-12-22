"""商品目录与团购券类型的后台维护（S5c spec §4.1、§4.5）。改价只影响之后的点单。"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit, dicts
from app.txn.models import (
    FIXED_AMOUNT,
    ON_SALE,
    Product,
    ProductCategory,
    VoucherType,
)
from app.txn.schemas import (
    CatalogCategory,
    CatalogOut,
    CatalogProductIn,
    CatalogProductOut,
    CatalogProductUpdate,
    CategoryIn,
    CategoryOut,
    CategoryUpdate,
    VoucherTypeIn,
    VoucherTypeOut,
    VoucherTypeUpdate,
)
from app.txn.service.settings import get_settings


async def _load[M: (ProductCategory, Product, VoucherType)](
    session: AsyncSession, model: type[M], id_: uuid.UUID, *, lock: bool = False, what: str
) -> M:
    stmt = select(model).where(model.id == id_, model.store_id == current_store_id())
    if lock:
        stmt = stmt.with_for_update()
    row = (await session.execute(stmt)).scalar_one_or_none()
    if row is None:
        raise NotFound(f"TXN_{what}_NOT_FOUND", "记录不存在")
    return row


async def _record(
    session: AsyncSession,
    actor: Principal,
    action: str,
    target_type: str,
    target_id: uuid.UUID,
    before: dict[str, Any] | None,
    after: dict[str, Any],
) -> None:
    await audit.record(
        session,
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        before=before,
        after=after,
    )


# ---------- 分类 ----------


async def list_categories(session: AsyncSession) -> list[CategoryOut]:
    rows = await session.execute(
        select(ProductCategory)
        .where(ProductCategory.store_id == current_store_id())
        .order_by(ProductCategory.sort, ProductCategory.name)
    )
    return [CategoryOut.model_validate(x) for x in rows.scalars()]


async def create_category(
    session: AsyncSession, data: CategoryIn, *, actor: Principal
) -> CategoryOut:
    c = ProductCategory(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(c)
    await session.flush()
    out = CategoryOut.model_validate(c)
    await _record(
        session, actor, "txn.category.create", "product_category", c.id, None, data.model_dump()
    )
    return out


async def update_category(
    session: AsyncSession, category_id: uuid.UUID, data: CategoryUpdate, *, actor: Principal
) -> CategoryOut:
    c = await _load(session, ProductCategory, category_id, lock=True, what="CATEGORY")
    if c.version != data.version:
        raise Conflict("TXN_STALE", "已被别人修改，请刷新")
    before = CategoryOut.model_validate(c).model_dump(mode="json")
    for k, v in data.model_dump(exclude={"version"}).items():
        setattr(c, k, v)
    c.version += 1
    await session.flush()
    out = CategoryOut.model_validate(c)
    await _record(
        session,
        actor,
        "txn.category.update",
        "product_category",
        c.id,
        before,
        out.model_dump(mode="json"),
    )
    return out


# ---------- 商品 ----------


async def list_products(session: AsyncSession) -> list[CatalogProductOut]:
    rows = await session.execute(
        select(Product)
        .where(Product.store_id == current_store_id())
        .order_by(Product.sort, Product.code)
    )
    return [CatalogProductOut.model_validate(x) for x in rows.scalars()]


async def _check_category(session: AsyncSession, category_id: uuid.UUID) -> None:
    await _load(session, ProductCategory, category_id, what="CATEGORY")


async def create_product(
    session: AsyncSession, data: CatalogProductIn, *, actor: Principal
) -> CatalogProductOut:
    await _check_category(session, data.category_id)
    p = Product(id=new_id(), store_id=current_store_id(), **data.model_dump())
    session.add(p)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:
        raise Conflict("TXN_PRODUCT_CODE_TAKEN", "商品编号已存在") from e
    out = CatalogProductOut.model_validate(p)
    await _record(
        session, actor, "txn.product.create", "product", p.id, None, out.model_dump(mode="json")
    )
    return out


async def update_product(
    session: AsyncSession, product_id: uuid.UUID, data: CatalogProductUpdate, *, actor: Principal
) -> CatalogProductOut:
    p = await _load(session, Product, product_id, lock=True, what="PRODUCT")
    if p.version != data.version:
        raise Conflict("TXN_STALE", "已被别人修改，请刷新")
    await _check_category(session, data.category_id)
    before = CatalogProductOut.model_validate(p).model_dump(mode="json")
    for k, v in data.model_dump(exclude={"version"}).items():
        setattr(p, k, v)
    p.version += 1
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:
        raise Conflict("TXN_PRODUCT_CODE_TAKEN", "商品编号已存在") from e
    out = CatalogProductOut.model_validate(p)
    await _record(
        session, actor, "txn.product.update", "product", p.id, before, out.model_dump(mode="json")
    )
    return out


async def catalog(session: AsyncSession) -> CatalogOut:
    """顾客看到的目录：在用分类下的在售商品；没有商品的分类不显示。"""
    store = current_store_id()
    cats = (
        await session.execute(
            select(ProductCategory)
            .where(ProductCategory.store_id == store, ProductCategory.active)
            .order_by(ProductCategory.sort, ProductCategory.name)
        )
    ).scalars()
    prods = list(
        (
            await session.execute(
                select(Product)
                .where(Product.store_id == store, Product.status == ON_SALE)
                .order_by(Product.sort, Product.code)
            )
        ).scalars()
    )
    out = []
    for c in cats:
        items = [CatalogProductOut.model_validate(p) for p in prods if p.category_id == c.id]
        if items:
            out.append(
                CatalogCategory(id=c.id, name=c.name, pay_timing=c.pay_timing, products=items)
            )
    return CatalogOut(categories=out, qty_max=(await get_settings(session)).cart_qty_max)


# ---------- 团购券类型 ----------


def _check_voucher(data: VoucherTypeIn) -> dict[str, Any]:
    d = data.model_dump()
    if data.kind == FIXED_AMOUNT:
        if data.face_fen is None:
            raise AppError("TXN_VOUCHER_TYPE_INVALID", "抵扣固定金额的券要填面值")
        d["hours"] = None
    else:
        if data.hours is None:
            raise AppError("TXN_VOUCHER_TYPE_INVALID", "抵扣时长的券要填小时数")
        d["face_fen"] = None
    return d


async def list_voucher_types(
    session: AsyncSession, *, active_only: bool = False
) -> list[VoucherTypeOut]:
    stmt = select(VoucherType).where(VoucherType.store_id == current_store_id())
    if active_only:
        stmt = stmt.where(VoucherType.active)
    rows = await session.execute(stmt.order_by(VoucherType.platform, VoucherType.name))
    return [VoucherTypeOut.model_validate(x) for x in rows.scalars()]


async def create_voucher_type(
    session: AsyncSession, data: VoucherTypeIn, *, actor: Principal
) -> VoucherTypeOut:
    await dicts.ensure_active(session, "txn.voucher_platform", data.platform)
    v = VoucherType(id=new_id(), store_id=current_store_id(), **_check_voucher(data))
    session.add(v)
    await session.flush()
    out = VoucherTypeOut.model_validate(v)
    await _record(
        session,
        actor,
        "txn.voucher_type.create",
        "voucher_type",
        v.id,
        None,
        out.model_dump(mode="json"),
    )
    return out


async def update_voucher_type(
    session: AsyncSession, type_id: uuid.UUID, data: VoucherTypeUpdate, *, actor: Principal
) -> VoucherTypeOut:
    v = await _load(session, VoucherType, type_id, lock=True, what="VOUCHER_TYPE")
    if v.version != data.version:
        raise Conflict("TXN_STALE", "已被别人修改，请刷新")
    if data.platform != v.platform:  # 没改平台时，停用的平台可以保留
        await dicts.ensure_active(session, "txn.voucher_platform", data.platform)
    before = VoucherTypeOut.model_validate(v).model_dump(mode="json")
    d = _check_voucher(data)
    d.pop("version", None)
    for k, val in d.items():
        setattr(v, k, val)
    v.version += 1
    await session.flush()
    out = VoucherTypeOut.model_validate(v)
    await _record(
        session,
        actor,
        "txn.voucher_type.update",
        "voucher_type",
        v.id,
        before,
        out.model_dump(mode="json"),
    )
    return out
