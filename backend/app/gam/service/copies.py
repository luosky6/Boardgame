"""库存、归属货架与位置历史、状态机、标签凭证（GAM-02/04/07）。"""

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Select, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.core.tokens import hash_token, new_token
from app.gam import codes
from app.gam.models import (
    ARRIVED,
    END_MAINTENANCE,
    GAME_COPY,
    INSPECTION,
    MAINTENANCE,
    ON_SHELF,
    ON_TABLE,
    RENTED,
    RETIRED,
    SHELF,
    TABLE,
    TAG_ACTIVE,
    TAG_REVOKED,
    TO_RESHELVE,
    UHF,
    Asset,
    AssetLocationHistory,
    ComponentManifest,
    GameCopy,
    GameEdition,
    GameTitle,
    MaintenanceRecord,
    TablePlacement,
    TagCredential,
)
from app.gam.schemas import (
    AssetTagIssued,
    AssetTagIssueIn,
    CopyDetail,
    CopyIn,
    CopyOut,
    CopyPublic,
    CopyStatusIn,
    CopyUpdate,
    LocationOut,
    MaintenanceOut,
    ManifestItem,
    ManifestOut,
    PlacementOut,
    TagOut,
)
from app.gam.service import upkeep
from app.gam.service.catalog import has_copy
from app.plt.service import audit, events
from app.str import service as str_service

# 状态接口能做的转换（state-machines §4）。进入在桌 / 待归位、归位走 placements（S6）
TRANSITIONS: dict[str, set[str]] = {
    ON_SHELF: {INSPECTION, MAINTENANCE, RETIRED},
    ON_TABLE: {MAINTENANCE},
    TO_RESHELVE: {INSPECTION},
    INSPECTION: {ON_SHELF, MAINTENANCE},
    MAINTENANCE: {ON_SHELF, RETIRED},
    RETIRED: set(),
    RENTED: set(),  # 租出、归还只经租借（S12b）
}
EPC_RE = re.compile(r"^[0-9A-F]{8,64}$")


# ---------- 查询 ----------


def _base_query() -> Select[GameCopy, Asset, GameEdition, GameTitle]:
    return (
        select(GameCopy, Asset, GameEdition, GameTitle)
        .join(Asset, Asset.id == GameCopy.asset_id)
        .join(GameEdition, GameEdition.id == GameCopy.edition_id)
        .join(GameTitle, GameTitle.id == GameEdition.title_id)
        .where(Asset.store_id == current_store_id())
    )


async def shelf_codes(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {s.id: s.code for s in await str_service.list_shelves(session)}


def _out(
    copy: GameCopy,
    asset: Asset,
    edition: GameEdition,
    title: GameTitle,
    shelves: dict[uuid.UUID, str],
) -> CopyOut:
    return CopyOut(
        id=asset.id,
        code=asset.code,
        status=copy.status,  # type: ignore[arg-type]
        edition_id=edition.id,
        edition_code=edition.code,
        edition_name=edition.name,
        language=edition.language,
        title_id=title.id,
        title_code=title.code,
        title_name=title.name,
        title_cover_url=title.cover_url,
        home_shelf_zone_id=copy.home_shelf_zone_id,
        home_shelf_code=shelves.get(copy.home_shelf_zone_id) if copy.home_shelf_zone_id else None,
        note=copy.note,
        version=copy.version,
    )


async def list_copies(
    session: AsyncSession,
    *,
    q: str | None = None,
    status: str | None = None,
    title_id: uuid.UUID | None = None,
    shelf_zone_id: uuid.UUID | None = None,
    after_code: str | None = None,
    limit: int = 200,
) -> list[CopyOut]:
    """库存列表（S-05、M-05）。默认不含退役；按编号排序，用 after_code 翻页。"""
    stmt = _base_query()
    if status:
        stmt = stmt.where(GameCopy.status == status)
    else:
        stmt = stmt.where(GameCopy.status != RETIRED)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Asset.code.ilike(like), GameTitle.name.ilike(like), GameTitle.code.ilike(like))
        )
    if title_id:
        stmt = stmt.where(GameTitle.id == title_id)
    if shelf_zone_id:
        stmt = stmt.where(GameCopy.home_shelf_zone_id == shelf_zone_id)
    if after_code:
        stmt = stmt.where(Asset.code > after_code)
    rows = (await session.execute(stmt.order_by(Asset.code).limit(limit))).all()
    shelves = await shelf_codes(session)
    return await with_tables(session, [_out(*r, shelves) for r in rows])


async def table_codes(session: AsyncSession) -> dict[uuid.UUID, str]:
    return {t.id: t.code for t in await str_service.list_tables(session)}


async def with_tables(session: AsyncSession, outs: list[CopyOut]) -> list[CopyOut]:
    """在桌 / 待归位的库存补上（最后）所在的桌（S6 §4.6）。"""
    ids = [o.id for o in outs if o.status in (ON_TABLE, TO_RESHELVE)]
    if not ids:
        return outs
    rows = await session.execute(
        select(TablePlacement.copy_id, TablePlacement.table_id)
        .where(TablePlacement.copy_id.in_(ids))
        .order_by(TablePlacement.placed_at, TablePlacement.id)
    )
    last = {copy_id: table_id for copy_id, table_id in rows}  # 后面的覆盖前面的
    codes_ = await table_codes(session) if last else {}
    for o in outs:
        if o.id in last:
            o.table_id = last[o.id]
            o.table_code = codes_.get(last[o.id])
    return outs


async def _load(
    session: AsyncSession, copy_id: uuid.UUID, *, lock: bool = False
) -> tuple[GameCopy, Asset, GameEdition, GameTitle]:
    stmt = _base_query().where(GameCopy.asset_id == copy_id)
    if lock:
        stmt = stmt.with_for_update(of=GameCopy)
    row = (await session.execute(stmt)).first()
    if row is None:
        raise NotFound("GAM_COPY_NOT_FOUND", "库存不存在")
    return row


async def get_copy(session: AsyncSession, copy_id: uuid.UUID) -> CopyDetail:
    copy, asset, edition, title = await _load(session, copy_id)
    shelves = await shelf_codes(session)
    tags = await session.scalars(
        select(TagCredential)
        .where(TagCredential.asset_id == asset.id)
        .order_by(TagCredential.bound_at.desc())
    )
    locations = await session.scalars(
        select(AssetLocationHistory)
        .where(AssetLocationHistory.asset_id == asset.id)
        .order_by(AssetLocationHistory.from_at.desc(), AssetLocationHistory.id.desc())
    )
    tables = await table_codes(session)
    placements = await placement_outs(
        session,
        list(
            (
                await session.scalars(
                    select(TablePlacement)
                    .where(TablePlacement.copy_id == asset.id)
                    .order_by(TablePlacement.placed_at.desc(), TablePlacement.id.desc())
                    .limit(20)
                )
            ).all()
        ),
        tables,
    )
    manifest = await session.get(ComponentManifest, asset.id)
    maint = await session.scalars(
        select(MaintenanceRecord)
        .where(MaintenanceRecord.copy_id == asset.id)
        .order_by(MaintenanceRecord.opened_at.desc(), MaintenanceRecord.id.desc())
    )
    (base,) = await with_tables(session, [_out(copy, asset, edition, title, shelves)])
    return CopyDetail(
        **base.model_dump(),
        placements=placements,
        manifest=ManifestOut(
            items=[ManifestItem.model_validate(i) for i in manifest.items],
            version=manifest.version,
            updated_at=manifest.updated_at,
        )
        if manifest
        else None,
        maintenance=[MaintenanceOut.model_validate(m) for m in maint],
        tags=[
            TagOut(
                id=t.id,
                kind=t.kind,  # type: ignore[arg-type]
                status=t.status,  # type: ignore[arg-type]
                bound_at=t.bound_at,
                revoked_at=t.revoked_at,
                epc=t.value if t.kind == UHF else None,
            )
            for t in tags
        ],
        locations=[
            LocationOut(
                location_type=loc.location_type,
                location_id=loc.location_id,
                location_code=(tables if loc.location_type == TABLE else shelves).get(
                    loc.location_id
                ),
                from_at=loc.from_at,
                to_at=loc.to_at,
            )
            for loc in locations
        ],
    )


async def placement_outs(
    session: AsyncSession, rows: list[TablePlacement], tables: dict[uuid.UUID, str] | None = None
) -> list[PlacementOut]:
    if not rows:
        return []
    if tables is None:
        tables = await table_codes(session)
    info = {
        a.id: (a, e, t)
        for _, a, e, t in (
            await session.execute(
                _base_query().where(GameCopy.asset_id.in_({p.copy_id for p in rows}))
            )
        ).all()
    }
    out = []
    for p in rows:
        a, e, t = info[p.copy_id]
        out.append(
            PlacementOut(
                id=p.id,
                copy_id=p.copy_id,
                copy_code=a.code,
                title_id=t.id,
                title_name=t.name,
                edition_id=e.id,
                edition_name=e.name,
                table_id=p.table_id,
                table_code=tables.get(p.table_id),
                table_session_id=p.table_session_id,
                placed_at=p.placed_at,
                placed_by_type=p.placed_by_type,  # type: ignore[arg-type]
                ended_at=p.ended_at,
                end_reason=p.end_reason,
            )
        )
    return out


# ---------- 位置（S6：在桌写 TABLE 位置；在架写归属货架层） ----------


async def move_location(
    session: AsyncSession,
    asset_id: uuid.UUID,
    now: datetime,
    *,
    location_type: str | None = None,
    location_id: uuid.UUID | None = None,
) -> None:
    """结束当前位置记录；给了新位置就再写一条。"""
    await session.execute(
        update(AssetLocationHistory)
        .where(AssetLocationHistory.asset_id == asset_id, AssetLocationHistory.to_at.is_(None))
        .values(to_at=now)
    )
    if location_type is not None and location_id is not None:
        session.add(
            AssetLocationHistory(
                id=new_id(),
                asset_id=asset_id,
                location_type=location_type,
                location_id=location_id,
                from_at=now,
            )
        )
    await session.flush()


async def end_open_placement(
    session: AsyncSession, copy_id: uuid.UUID, reason: str, now: datetime
) -> TablePlacement | None:
    row = await session.scalar(
        select(TablePlacement)
        .where(TablePlacement.copy_id == copy_id, TablePlacement.ended_at.is_(None))
        .with_for_update()
    )
    if row is not None:
        row.ended_at, row.end_reason = now, reason
        await session.flush()
    return row


# ---------- 入库与归属货架 ----------


async def check_shelf_layer(session: AsyncSession, shelf_id: uuid.UUID) -> None:
    shelf = await str_service.get_shelf(session, shelf_id)
    if shelf is None:
        raise AppError("GAM_SHELF_NOT_FOUND", "货架层不存在")
    if shelf.parent_id is None:
        raise AppError("GAM_SHELF_NOT_LAYER", f"{shelf.code} 是货架，请选择它的某一层")


async def set_location(
    session: AsyncSession, asset_id: uuid.UUID, shelf_id: uuid.UUID | None, now: datetime
) -> None:
    """改归属货架层：结束当前位置记录，再写一条新的。"""
    await move_location(session, asset_id, now, location_type=SHELF, location_id=shelf_id)


async def add_copy(
    session: AsyncSession,
    edition: GameEdition,
    code: str,
    *,
    shelf_id: uuid.UUID | None,
    note: str | None,
    now: datetime,
) -> uuid.UUID:
    """新建一盒（不写审计，由调用方负责；导入也用它）。调用前须已拿 codes.lock。"""
    asset = Asset(id=new_id(), store_id=current_store_id(), code=code, asset_type=GAME_COPY)
    session.add(asset)
    session.add(
        GameCopy(asset_id=asset.id, edition_id=edition.id, home_shelf_zone_id=shelf_id, note=note)
    )
    if shelf_id is not None:
        session.add(
            AssetLocationHistory(
                id=new_id(),
                asset_id=asset.id,
                location_type=SHELF,
                location_id=shelf_id,
                from_at=now,
            )
        )
    return asset.id


async def next_copy_number(session: AsyncSession, edition: GameEdition) -> int:
    existing = await codes.asset_codes_like(session, current_store_id(), edition.code + "-C")
    return codes.max_number(existing, codes.copy_re(edition.code)) + 1


async def _arrive(session: AsyncSession, title_id: uuid.UUID, *, actor: Principal) -> None:
    """店员登记库存即到店（S16 §2）：即将到店的改为已到店；从没有过库存、也没有到店日期的
    记到店日期为当天。批量导入不走这里（导入的是旧库存，不算新到）。"""
    title = await session.get(GameTitle, title_id, with_for_update=True)
    assert title is not None
    if title.arrival_status == ARRIVED:
        if title.arrived_on is not None:
            return
        had_copies = await session.scalar(
            select(GameCopy.asset_id)
            .join(GameEdition, GameEdition.id == GameCopy.edition_id)
            .where(GameEdition.title_id == title_id)
            .limit(1)
        )
        if had_copies is not None:
            return
    before = {"arrival_status": title.arrival_status, "arrived_on": None}
    title.arrival_status = ARRIVED
    title.ship_on = None
    title.ship_precision = None
    title.arrived_on = clock.now().astimezone(clock.DISPLAY_TZ).date()
    title.version += 1
    await audit.record(
        session,
        actor=actor,
        action="gam.title.arrive",
        target_type="title",
        target_id=title.id,
        before=before,
        after={"arrival_status": ARRIVED, "arrived_on": title.arrived_on.isoformat()},
    )


async def _enter_store(session: AsyncSession, title_id: uuid.UUID, *, actor: Principal) -> None:
    """只在资料库的作品（未上架、也没有库存）入库第一盒时自动上架。有库存而未上架的，
    是店长主动下架的，不改。"""
    title = await session.get(GameTitle, title_id, with_for_update=True)
    assert title is not None
    if title.listed or await has_copy(session, title_id):
        return
    title.listed = True
    title.version += 1
    await audit.record(
        session,
        actor=actor,
        action="gam.title.enter_store",
        target_type="title",
        target_id=title.id,
        before={"listed": False},
        after={"listed": True},
    )


async def create_copies(session: AsyncSession, data: CopyIn, *, actor: Principal) -> list[CopyOut]:
    edition = await session.get(GameEdition, data.edition_id)
    if edition is None or edition.store_id != current_store_id():
        raise NotFound("GAM_EDITION_NOT_FOUND", "版本不存在")
    if data.home_shelf_zone_id:
        await check_shelf_layer(session, data.home_shelf_zone_id)
    await codes.lock(session, current_store_id())
    now = clock.now()
    await _enter_store(session, edition.title_id, actor=actor)
    await _arrive(session, edition.title_id, actor=actor)
    if data.code:
        codes.check_format(data.code, codes.copy_re(edition.code), codes.copy_code(edition.code, 1))
        new_codes = [data.code]
    else:
        start = await next_copy_number(session, edition)
        new_codes = [codes.copy_code(edition.code, start + i) for i in range(data.count)]
    ids = [
        await add_copy(
            session, edition, c, shelf_id=data.home_shelf_zone_id, note=data.note, now=now
        )
        for c in new_codes
    ]
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise Conflict("GAM_DUPLICATE", f"库存编号已存在：{', '.join(new_codes)}") from exc
    for asset_id, code in zip(ids, new_codes, strict=True):
        await audit.record(
            session,
            actor=actor,
            action="gam.copy.create",
            target_type="copy",
            target_id=asset_id,
            after={"code": code, "edition": edition.code},
        )
    shelves = await shelf_codes(session)
    return [_out(*(await _load(session, i)), shelves) for i in ids]


async def update_copy(
    session: AsyncSession, copy_id: uuid.UUID, data: CopyUpdate, *, actor: Principal
) -> CopyDetail:
    copy, asset, _, _ = await _load(session, copy_id, lock=True)
    if copy.version != data.version:
        raise Conflict("GAM_VERSION_CONFLICT", "这盒已在别处修改，请刷新后重试")
    if copy.status == RETIRED:
        raise AppError("GAM_COPY_RETIRED", "已退役的库存不能修改")
    before: dict[str, Any] = {
        "home_shelf_zone_id": str(copy.home_shelf_zone_id) if copy.home_shelf_zone_id else None,
        "note": copy.note,
    }
    if data.home_shelf_zone_id != copy.home_shelf_zone_id:
        if data.home_shelf_zone_id:
            await check_shelf_layer(session, data.home_shelf_zone_id)
        if copy.status in (ON_SHELF, INSPECTION):  # 在桌、待归位、维修中只改归属（S6 §4.4）
            await set_location(session, asset.id, data.home_shelf_zone_id, clock.now())
        copy.home_shelf_zone_id = data.home_shelf_zone_id
    copy.note = data.note
    copy.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.copy.update",
        target_type="copy",
        target_id=asset.id,
        before=before,
        after={
            "home_shelf_zone_id": str(copy.home_shelf_zone_id) if copy.home_shelf_zone_id else None,
            "note": copy.note,
        },
    )
    return await get_copy(session, asset.id)


async def change_status(
    session: AsyncSession, copy_id: uuid.UUID, data: CopyStatusIn, *, actor: Principal
) -> CopyDetail:
    """送检、送修、上架、退役（规格 §4.4）。退役需要 gam.catalog.manage 且必须填原因。"""
    copy, asset, _, _ = await _load(session, copy_id, lock=True)
    if copy.version != data.version:
        raise Conflict("GAM_VERSION_CONFLICT", "这盒已在别处修改，请刷新后重试")
    if data.status not in TRANSITIONS[copy.status]:
        raise Conflict(
            "GAM_STATUS_TRANSITION",
            f"不能从 {copy.status} 变为 {data.status}",
            details={"from": copy.status, "to": data.status},
        )
    if data.status == RETIRED:
        if not actor.has("gam.catalog.manage"):
            raise Forbidden(
                "CORE_PERMISSION_DENIED",
                "没有退役权限",
                details={"permission": "gam.catalog.manage"},
            )
        if not data.reason:
            raise AppError("CORE_REASON_REQUIRED", "退役必须填写原因")
    old = copy.status
    now = clock.now()
    if old in (ON_TABLE, TO_RESHELVE):  # 从桌上拿走：结束在桌记录与桌上位置（S6 §4.4）
        await end_open_placement(session, asset.id, END_MAINTENANCE, now)
        await move_location(session, asset.id, now)
    if data.status == ON_SHELF and copy.home_shelf_zone_id is not None:
        current = await session.scalar(
            select(AssetLocationHistory.id).where(
                AssetLocationHistory.asset_id == asset.id, AssetLocationHistory.to_at.is_(None)
            )
        )
        if current is None:
            await move_location(
                session, asset.id, now, location_type=SHELF, location_id=copy.home_shelf_zone_id
            )
    if data.status == MAINTENANCE:
        await upkeep.open_auto(session, asset.id, data.reason or "送修", actor=actor, now=now)
    elif old == MAINTENANCE:
        await upkeep.close_open(session, asset.id, actor=actor, now=now)
    copy.status = data.status
    copy.version += 1
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.copy.status",
        target_type="copy",
        target_id=asset.id,
        before={"status": old},
        after={"status": data.status},
        reason=data.reason,
    )
    await events.publish(
        session,
        "ASSET_STATE_CHANGED",
        {
            "copy_id": str(asset.id),
            "from_status": old,
            "to_status": data.status,
            "reason": data.reason,
        },
        entity_refs={"copy_id": str(asset.id)},
        entity_key=f"copy:{asset.id}",
        actor=actor,
        source_type="STAFF_REPORTED",
    )
    return await get_copy(session, asset.id)


# ---------- 标签凭证 ----------


def tag_url(token: str, kind: str = "QR") -> str:
    """NFC 标签的链接带 ?via=nfc，用来区分扫码和碰 NFC（埋点 entry，tracking.md §3）。"""
    url = f"{get_settings().public_base_url.rstrip('/')}/g/{token}"
    return f"{url}?via=nfc" if kind == "NFC" else url


def normalize_epc(raw: str) -> str:
    epc = re.sub(r"[\s:-]", "", raw).upper()
    if not EPC_RE.match(epc):
        raise AppError("GAM_EPC_INVALID", "EPC 应为 8~64 位十六进制")
    return epc


async def copies_by_epc(session: AsyncSession, epcs: list[str]) -> dict[str, uuid.UUID]:
    """有效的 UHF 凭证：规范化 EPC → 库存 ID（IOT 观测用，只读，I0）。"""
    if not epcs:
        return {}
    rows = await session.execute(
        select(TagCredential.value, TagCredential.asset_id)
        .join(Asset, Asset.id == TagCredential.asset_id)
        .where(
            TagCredential.kind == UHF,
            TagCredential.status == TAG_ACTIVE,
            TagCredential.value.in_(epcs),
            Asset.store_id == current_store_id(),
        )
    )
    return dict(rows.tuples().all())


async def issue_tag(
    session: AsyncSession, copy_id: uuid.UUID, data: AssetTagIssueIn, *, actor: Principal
) -> AssetTagIssued:
    """发放或更换凭证：同一盒同一种类只有一个有效，旧的立即撤销（GAM-04）。"""
    copy, asset, _, _ = await _load(session, copy_id, lock=True)
    if copy.status == RETIRED:
        raise AppError("GAM_COPY_RETIRED", "已退役的库存不能发放标签")
    token: str | None = None
    epc: str | None = None
    if data.kind == UHF:
        epc = normalize_epc(data.epc or "")
        taken = (
            await session.execute(
                select(TagCredential.asset_id).where(
                    TagCredential.kind == UHF,
                    TagCredential.value == epc,
                    TagCredential.status == TAG_ACTIVE,
                )
            )
        ).scalar_one_or_none()
        if taken is not None and taken != asset.id:
            raise Conflict("GAM_EPC_IN_USE", "这个 EPC 已绑定在另一盒上，请先撤销原绑定")
        value = epc
    else:
        token = new_token(16)
        value = hash_token(token)
    now = clock.now()
    await session.execute(
        update(TagCredential)
        .where(
            TagCredential.asset_id == asset.id,
            TagCredential.kind == data.kind,
            TagCredential.status == TAG_ACTIVE,
        )
        .values(status=TAG_REVOKED, revoked_at=now)
    )
    tag = TagCredential(id=new_id(), asset_id=asset.id, kind=data.kind, value=value, bound_at=now)
    session.add(tag)
    try:
        async with session.begin_nested():
            await session.flush()
    except IntegrityError as exc:
        raise Conflict("GAM_EPC_IN_USE", "这个 EPC 已绑定在另一盒上，请先撤销原绑定") from exc
    await audit.record(
        session,
        actor=actor,
        action="gam.tag.bind",
        target_type="copy",
        target_id=asset.id,
        after={"kind": data.kind, "tag_id": str(tag.id)},
    )
    await events.publish(
        session,
        "ASSET_TAG_BOUND",
        {"asset_id": str(asset.id), "kind": data.kind},
        entity_refs={"copy_id": str(asset.id)},
        entity_key=f"copy:{asset.id}",
        actor=actor,
    )
    return AssetTagIssued(
        tag_id=tag.id,
        asset_id=asset.id,
        kind=data.kind,
        token=token,
        url=tag_url(token, data.kind) if token else None,
        epc=epc,
    )


async def revoke_tag(session: AsyncSession, tag_id: uuid.UUID, *, actor: Principal) -> None:
    tag = await session.get(TagCredential, tag_id, with_for_update=True)
    if tag is None:
        raise NotFound("GAM_TAG_NOT_FOUND", "标签不存在")
    await _load(session, tag.asset_id)  # 校验属于本店
    if tag.status != TAG_ACTIVE:
        return
    tag.status, tag.revoked_at = TAG_REVOKED, clock.now()
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="gam.tag.revoke",
        target_type="copy",
        target_id=tag.asset_id,
        before={"kind": tag.kind, "tag_id": str(tag.id)},
    )
    await events.publish(
        session,
        "ASSET_TAG_REVOKED",
        {"asset_id": str(tag.asset_id), "kind": tag.kind},
        entity_refs={"copy_id": str(tag.asset_id)},
        entity_key=f"copy:{tag.asset_id}",
        actor=actor,
    )


async def resolve_asset_tag(session: AsyncSession, token: str) -> CopyPublic:
    """盒子标签（NFC / QR）→ 库存公开信息。只打开页面，不触发操作（硬性规则 7）。"""
    tag = (
        await session.execute(
            select(TagCredential).where(
                TagCredential.kind != UHF, TagCredential.value == hash_token(token)
            )
        )
    ).scalar_one_or_none()
    if tag is None:
        raise NotFound("GAM_TAG_NOT_FOUND", "无法识别的桌游标签")
    if tag.status != TAG_ACTIVE:
        raise AppError("GAM_TAG_REVOKED", "标签已失效，请联系店员", status_code=410)
    copy, asset, edition, title = await _load(session, tag.asset_id)
    return CopyPublic(
        id=asset.id,
        code=asset.code,
        status=copy.status,  # type: ignore[arg-type]
        title_id=title.id,
        title_name=title.name,
        edition_name=edition.name,
        language=edition.language,
    )
