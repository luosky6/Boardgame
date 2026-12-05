"""会员产品与权益版本（MBR-01、MBR-02，S5b spec §4.1）。

修改权益 = 新建一个权益版本；已售出的会员卡始终按购买时的版本执行（AC-08）。
"""

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.core.errors import Conflict, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.mbr.benefits import BenefitConfig
from app.mbr.models import ON_SALE, BenefitVersion, MembershipProduct
from app.mbr.schemas import BenefitVersionOut, ProductIn, ProductOut, ProductUpdate
from app.plt.service import audit


async def _load(
    session: AsyncSession, product_id: uuid.UUID, *, lock: bool = False
) -> MembershipProduct:
    stmt = select(MembershipProduct).where(
        MembershipProduct.id == product_id, MembershipProduct.store_id == current_store_id()
    )
    if lock:
        stmt = stmt.with_for_update()
    p = (await session.execute(stmt)).scalar_one_or_none()
    if p is None:
        raise NotFound("MBR_PRODUCT_NOT_FOUND", "会员产品不存在")
    return p


async def current_version(session: AsyncSession, p: MembershipProduct) -> BenefitVersion:
    return (
        await session.execute(
            select(BenefitVersion).where(
                BenefitVersion.product_id == p.id,
                BenefitVersion.version_no == p.current_version_no,
            )
        )
    ).scalar_one()


async def _out(session: AsyncSession, p: MembershipProduct) -> ProductOut:
    v = await current_version(session, p)
    return ProductOut(
        id=p.id,
        code=p.code,
        name=p.name,
        price_fen=p.price_fen,
        status=p.status,
        sort=p.sort,
        description=p.description,
        current_version_no=p.current_version_no,
        benefit=BenefitConfig.model_validate(v.config),
        benefit_version_id=v.id,
        version=p.version,
    )


async def list_products(session: AsyncSession, *, on_sale_only: bool) -> list[ProductOut]:
    stmt = select(MembershipProduct).where(MembershipProduct.store_id == current_store_id())
    if on_sale_only:
        stmt = stmt.where(MembershipProduct.status == ON_SALE)
    rows = (
        await session.execute(stmt.order_by(MembershipProduct.sort, MembershipProduct.code))
    ).scalars()
    return [await _out(session, p) for p in rows]


async def get_product(session: AsyncSession, product_id: uuid.UUID) -> ProductOut:
    return await _out(session, await _load(session, product_id))


async def create_product(session: AsyncSession, data: ProductIn, *, actor: Principal) -> ProductOut:
    p = MembershipProduct(
        id=new_id(),
        store_id=current_store_id(),
        code=data.code,
        name=data.name,
        price_fen=data.price_fen,
        status=ON_SALE,
        sort=data.sort,
        description=data.description,
        current_version_no=1,
    )
    session.add(p)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as e:
        raise Conflict("MBR_PRODUCT_CODE_TAKEN", "会员产品编号已存在") from e
    session.add(
        BenefitVersion(
            id=new_id(),
            product_id=p.id,
            version_no=1,
            config=data.benefit.model_dump(mode="json"),
            created_by=actor.staff_id,
        )
    )
    await session.flush()
    out = await _out(session, p)
    await audit.record(
        session,
        actor=actor,
        action="mbr.product.create",
        target_type="membership_product",
        target_id=p.id,
        after=out.model_dump(mode="json"),
    )
    return out


async def update_product(
    session: AsyncSession, product_id: uuid.UUID, data: ProductUpdate, *, actor: Principal
) -> ProductOut:
    """改名称、售价、状态、排序、说明：不影响已售出的会员卡，不产生新权益版本。"""
    p = await _load(session, product_id, lock=True)
    if p.version != data.version:
        raise Conflict("MBR_PRODUCT_STALE", "会员产品已被别人修改，请刷新")
    before = {"name": p.name, "price_fen": p.price_fen, "status": p.status, "sort": p.sort}
    p.name, p.price_fen, p.status, p.sort = data.name, data.price_fen, data.status, data.sort
    p.description = data.description
    p.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.product.update",
        target_type="membership_product",
        target_id=p.id,
        before=before,
        after={"name": p.name, "price_fen": p.price_fen, "status": p.status, "sort": p.sort},
    )
    return await _out(session, p)


async def list_benefit_versions(
    session: AsyncSession, product_id: uuid.UUID
) -> list[BenefitVersionOut]:
    await _load(session, product_id)
    rows = await session.execute(
        select(BenefitVersion)
        .where(BenefitVersion.product_id == product_id)
        .order_by(BenefitVersion.version_no.desc())
    )
    return [BenefitVersionOut.model_validate(v) for v in rows.scalars()]


async def add_benefit_version(
    session: AsyncSession, product_id: uuid.UUID, config: BenefitConfig, *, actor: Principal
) -> ProductOut:
    """新建权益版本并设为当前版本；之后售出的会员卡按新版本执行。"""
    p = await _load(session, product_id, lock=True)
    p.current_version_no += 1
    p.version += 1
    session.add(
        BenefitVersion(
            id=new_id(),
            product_id=p.id,
            version_no=p.current_version_no,
            config=config.model_dump(mode="json"),
            created_by=actor.staff_id,
        )
    )
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="mbr.benefit.create",
        target_type="membership_product",
        target_id=p.id,
        after={"version_no": p.current_version_no, "config": config.model_dump(mode="json")},
    )
    return await _out(session, p)
