"""GAM 的路由（/api/v1/gam）。"""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core.auth import (
    CurrentPrincipal,
    OptionalPrincipal,
    Principal,
    require_permission,
    require_staff,
)
from app.core.db import DbSession
from app.core.errors import Forbidden
from app.gam import service
from app.gam.schemas import (
    AliasDefaultsOut,
    AssetTagIssued,
    AssetTagIssueIn,
    CategoryDefaultsOut,
    CopyDetail,
    CopyIn,
    CopyOut,
    CopyPublic,
    CopyPurchaseIn,
    CopyPurchaseOut,
    CopyStatus,
    CopyStatusIn,
    CopyUpdate,
    CountOut,
    EditionIn,
    EditionOut,
    EditionUpdate,
    FloorOut,
    GamSettings,
    ImportIn,
    ImportReport,
    ImportResult,
    InspectionCancelIn,
    InspectionCompleteIn,
    InspectionOut,
    InspectionSettings,
    LibraryHome,
    MaintenanceIn,
    MaintenanceOut,
    MaintenanceUpdate,
    ManifestIn,
    ManifestOut,
    MatchIn,
    MatchOptions,
    MatchOut,
    MatchPhotoIn,
    MatchPhotoOut,
    MechanicAliasIn,
    MechanicAliasOut,
    MyMatches,
    MyResultIn,
    MyTableGames,
    PlaceIn,
    PlacementOut,
    PlaceOut,
    PlayOut,
    PurchaseOrderIn,
    PurchaseOrderOut,
    RateIn,
    RatePrompt,
    RelationIn,
    RelationOut,
    RentalCancelIn,
    RentalExtendIn,
    RentalIn,
    RentalLostIn,
    RentalOut,
    RentalQuote,
    RentalReturnIn,
    RentalSettings,
    ReshelveIn,
    ReshelveOut,
    ShowcaseSettings,
    TermIn,
    TermKind,
    TermOut,
    TermUpdate,
    TitleBrief,
    TitleDetail,
    TitleDraft,
    TitleDraftIn,
    TitleIn,
    TitleKind,
    TitleUpdate,
    WishOut,
)
from app.gam.service import (
    aliases,
    inspections,
    lookup,
    match_photos,
    matches,
    ratings,
    rentals,
    settings,
    showcase,
    wishlist,
)
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/gam", tags=["gam"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Catalog = Annotated[Principal, require_permission("gam.catalog.manage")]
CopyStatusPerm = Annotated[Principal, require_permission("gam.copy.status")]
Placer = Annotated[Principal, require_permission("gam.placement.manage")]
Reshelver = Annotated[Principal, require_permission("gam.reshelve")]
Renter = Annotated[Principal, require_permission("gam.rental")]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]


def _scope(name: str, p: Principal) -> str:
    return f"gam.{name}:{p.actor_id}"


def _sees_unlisted(p: Principal | None) -> bool:
    return bool(p and p.is_staff)


# ---------- 公开：作品目录、标签解析、词表 ----------


@router.get("/titles")
async def search_titles(
    session: DbSession,
    principal: OptionalPrincipal,
    q: Annotated[str | None, Query(max_length=64)] = None,
    players: Annotated[int | None, Query(ge=1, le=99)] = None,
    max_difficulty: Annotated[int | None, Query(ge=1, le=5)] = None,
    max_duration: Annotated[int | None, Query(ge=1, le=1440)] = None,
    mechanic: Annotated[list[uuid.UUID] | None, Query()] = None,
    kind: TitleKind | None = None,
    include_catalog: bool = False,
) -> list[TitleBrief]:
    """桌游库搜索与筛选（C-02）。机制多选时要求全部满足；顾客只看到上架的作品。

    只在资料库、和店铺没关系的（未上架、也没有库存），店员传 include_catalog 才列出。"""
    return await service.search_titles(
        session,
        q=q,
        players=players,
        max_difficulty=max_difficulty,
        max_duration=max_duration,
        mechanic_ids=mechanic,
        kind=kind,
        include_unlisted=_sees_unlisted(principal),
        include_catalog=include_catalog,
        include_upcoming=_sees_unlisted(principal),
    )


@router.get("/library-home")
async def library_home(session: DbSession) -> LibraryHome:
    """桌游库首页（C-02，S16）：即将到店、最新到店、首页展示。"""
    return await showcase.library_home(session)


@router.get("/titles/{title_id}")
async def get_title(
    title_id: uuid.UUID, session: DbSession, principal: OptionalPrincipal
) -> TitleDetail:
    """作品详情（C-03）：基础信息、扩展、版本与关系、在架盒数；登录时含是否在想玩清单。"""
    out = await service.get_title(session, title_id, include_unlisted=_sees_unlisted(principal))
    if principal is not None and principal.user_id is not None:
        out.in_wishlist = await wishlist.contains(session, principal.user_id, title_id)
        out.my_rating = await ratings.my_rating(session, principal.user_id, title_id)
        out.can_rate = await ratings.can_rate(session, principal.user_id, title_id)
    return out


@router.put("/titles/{title_id}/my-rating", status_code=204)
async def rate_title(
    title_id: uuid.UUID, body: RateIn, session: DbSession, principal: CurrentPrincipal
) -> Response:
    """顾客打分（S16）：玩过才能打，改分以最后一次为准。"""
    await ratings.rate(session, _me(principal), title_id, body.stars)
    return Response(status_code=204)


@router.delete("/titles/{title_id}/my-rating", status_code=204)
async def unrate_title(
    title_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> Response:
    await ratings.unrate(session, _me(principal), title_id)
    return Response(status_code=204)


@router.get("/me/rate-prompt")
async def rate_prompt(session: DbSession, principal: CurrentPrincipal) -> RatePrompt:
    """结账后打分候选：最近一次（12 小时内）结束的桌位会话里玩过、还没打分的作品。"""
    return await ratings.rate_prompt(session, _me(principal))


@router.get("/floor")
async def floor(session: DbSession) -> FloorOut:
    """在店状态（C-01、M-01）：门店营业状态、空桌数、地图、每张桌的状态和在桌桌游；不含人。"""
    return await service.floor(session)


def _me(p: Principal) -> uuid.UUID:
    if p.user_id is None:
        raise Forbidden("GAM_USER_REQUIRED", "需要以顾客身份登录")
    return p.user_id


@router.get("/me/wishlist")
async def my_wishlist(session: DbSession, principal: CurrentPrincipal) -> list[WishOut]:
    """我的想玩清单（C-04），含每款的在架盒数。"""
    return await wishlist.my_wishlist(session, _me(principal))


@router.put("/me/wishlist/{title_id}", status_code=204)
async def add_wish(
    title_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> Response:
    """加入想玩清单（已在清单里时什么也不做）。"""
    await wishlist.add(session, _me(principal), title_id)
    return Response(status_code=204)


@router.delete("/me/wishlist/{title_id}", status_code=204)
async def remove_wish(
    title_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> Response:
    await wishlist.remove(session, _me(principal), title_id)
    return Response(status_code=204)


@router.get("/vocabulary")
async def list_terms(session: DbSession, kind: TermKind | None = None) -> list[TermOut]:
    """词表（机制、推荐标签、大类、细分），含已停用的词（active=false）。"""
    return await service.list_terms(session, kind)


@router.get("/tags/{token}", responses={410: {"description": "标签已更换失效"}})
async def resolve_tag(token: str, session: DbSession) -> CopyPublic:
    """碰盒子 NFC / 扫码 → 库存公开信息（只打开页面，不触发任何操作）。"""
    return await service.resolve_asset_tag(session, token)


# ---------- 员工：库存 ----------


@router.get("/copies", dependencies=[require_staff()])
async def list_copies(
    session: DbSession,
    q: Annotated[str | None, Query(max_length=64)] = None,
    status: CopyStatus | None = None,
    title_id: uuid.UUID | None = None,
    shelf_zone_id: uuid.UUID | None = None,
    after_code: Annotated[str | None, Query(max_length=32)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[CopyOut]:
    """库存列表：默认不含退役；按编号排序，用 after_code 翻页。"""
    return await service.list_copies(
        session,
        q=q,
        status=status,
        title_id=title_id,
        shelf_zone_id=shelf_zone_id,
        after_code=after_code,
        limit=limit,
    )


@router.get("/copies/{copy_id}", dependencies=[require_staff()])
async def get_copy(copy_id: uuid.UUID, session: DbSession) -> CopyDetail:
    return await service.get_copy(session, copy_id)


@router.post("/copies/{copy_id}/status", response_model=CopyDetail)
async def change_status(
    copy_id: uuid.UUID,
    body: CopyStatusIn,
    session: DbSession,
    principal: CopyStatusPerm,
    key: IdemKey,
) -> JSONResponse:
    """送检、送修、上架；退役另需 gam.catalog.manage 且必须填原因。"""

    async def do() -> idempotency.Result:
        out = await service.change_status(session, copy_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("copy.status", principal),
        key=key,
        body={"id": str(copy_id), **body.model_dump()},
        fn=do,
    )


# ---------- 在桌、归位（S6） ----------


@router.post("/copies/{copy_id}/place", response_model=PlaceOut)
async def place(
    copy_id: uuid.UUID,
    body: PlaceIn,
    session: DbSession,
    principal: CurrentPrincipal,
    key: IdemKey,
) -> JSONResponse:
    """登记在桌或改桌。店员（gam.placement.manage）可选任何开台的桌；顾客只能登记到自己所在的桌。"""

    async def do() -> idempotency.Result:
        out = await service.place(session, copy_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("copy.place", principal),
        key=key,
        body={"id": str(copy_id), **body.model_dump(mode="json")},
        fn=do,
    )


@router.post("/copies/reshelve", response_model=ReshelveOut)
async def reshelve(
    body: ReshelveIn, session: DbSession, principal: Reshelver, key: IdemKey
) -> JSONResponse:
    """归位（只有店员，R30）：在桌、待归位 → 在架；可批量。"""

    async def do() -> idempotency.Result:
        out = await service.reshelve(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("copy.reshelve", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.get("/copies/to-reshelve/count", response_model=CountOut)
async def to_reshelve_count(session: DbSession, _: Reshelver) -> CountOut:
    """待归位数量（S-05 待办提示）。"""
    return CountOut(count=await service.to_reshelve_count(session))


@router.get("/placements", response_model=list[PlacementOut])
async def list_placements(
    session: DbSession, _: Placer, table_id: uuid.UUID | None = None
) -> list[PlacementOut]:
    """当前在桌记录（店员）。"""
    return await service.list_placements(session, table_id=table_id)


@router.get("/me/placements", response_model=MyTableGames)
async def my_placements(session: DbSession, principal: CurrentPrincipal) -> MyTableGames:
    """我所在桌的在桌桌游（C-06）；不在计时返回空。"""
    return await service.my_placements(session, principal=principal)


# ---------- 配件清单、维修档案（S6，GAM-08） ----------


@router.put("/copies/{copy_id}/manifest", response_model=ManifestOut)
async def set_manifest(
    copy_id: uuid.UUID, body: ManifestIn, session: DbSession, principal: Catalog
) -> ManifestOut:
    return await service.set_manifest(session, copy_id, body, actor=principal)


@router.post("/copies/{copy_id}/maintenance", response_model=MaintenanceOut, status_code=201)
async def add_maintenance(
    copy_id: uuid.UUID,
    body: MaintenanceIn,
    session: DbSession,
    principal: CopyStatusPerm,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.add_record(session, copy_id, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("maintenance.add", principal),
        key=key,
        body={"id": str(copy_id), **body.model_dump(mode="json")},
        fn=do,
    )


@router.patch("/maintenance/{record_id}", response_model=MaintenanceOut)
async def update_maintenance(
    record_id: uuid.UUID, body: MaintenanceUpdate, session: DbSession, principal: CopyStatusPerm
) -> MaintenanceOut:
    return await service.update_record(session, record_id, body, actor=principal)


# ---------- 后台：目录维护 ----------


def _write(name: str, status: int = 200):  # type: ignore[no-untyped-def]
    """生成写接口的幂等包装。"""

    async def run(session, principal, key, body, fn):  # type: ignore[no-untyped-def]
        async def do() -> idempotency.Result:
            out = await fn()
            return status, out.model_dump(mode="json")

        return await idempotency.respond(
            session, scope=_scope(name, principal), key=key, body=body, fn=do
        )

    return run


@router.post("/vocabulary", status_code=201, response_model=TermOut)
async def create_term(
    body: TermIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("term.create", 201)(
        session,
        principal,
        key,
        body.model_dump(),
        lambda: service.create_term(session, body, actor=principal),
    )


@router.post("/vocabulary/load-default-categories", response_model=CategoryDefaultsOut)
async def load_default_categories(
    session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    """载入默认分类（S54）：补缺的大类和细分，只给还没有分类的作品归类。"""
    return await _write("category.defaults")(
        session,
        principal,
        key,
        {},
        lambda: service.load_default_categories(session, actor=principal),
    )


@router.put("/vocabulary/{term_id}", response_model=TermOut)
async def update_term(
    term_id: uuid.UUID, body: TermUpdate, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("term.update")(
        session,
        principal,
        key,
        {"id": str(term_id), **body.model_dump()},
        lambda: service.update_term(session, term_id, body, actor=principal),
    )


@router.get("/mechanic-aliases")
async def list_mechanic_aliases(session: DbSession, _: Catalog) -> list[MechanicAliasOut]:
    """集石机制名称 → 本店机制（M-05「词表」，S28d）。"""
    return await aliases.list_aliases(session)


@router.post("/mechanic-aliases", status_code=201, response_model=MechanicAliasOut)
async def add_mechanic_alias(
    body: MechanicAliasIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("alias.create", 201)(
        session,
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: aliases.add_alias(session, body, actor=principal),
    )


@router.post("/mechanic-aliases/load-defaults", response_model=AliasDefaultsOut)
async def load_default_mechanic_aliases(
    session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    """载入默认对照：只补缺的，不覆盖已有的。"""
    return await _write("alias.defaults")(
        session, principal, key, {}, lambda: aliases.load_defaults(session, actor=principal)
    )


@router.delete("/mechanic-aliases/{alias_id}", status_code=204)
async def remove_mechanic_alias(
    alias_id: uuid.UUID, session: DbSession, principal: Catalog
) -> None:
    await aliases.remove_alias(session, alias_id, actor=principal)


@router.post("/titles/draft-from-gstone")
async def title_draft_from_gstone(body: TitleDraftIn, session: DbSession, _: Catalog) -> TitleDraft:
    """粘贴集石作品链接，读出作品信息填表（GAM-17）；只读不写，店长确认后再按新增作品保存。"""
    return await lookup.draft_from_gstone(session, body.link)


@router.post("/titles", status_code=201, response_model=TitleDetail)
async def create_title(
    body: TitleIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("title.create", 201)(
        session,
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.create_title(session, body, actor=principal),
    )


@router.put("/titles/{title_id}", response_model=TitleDetail)
async def update_title(
    title_id: uuid.UUID, body: TitleUpdate, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("title.update")(
        session,
        principal,
        key,
        {"id": str(title_id), **body.model_dump(mode="json")},
        lambda: service.update_title(session, title_id, body, actor=principal),
    )


@router.post("/editions", status_code=201, response_model=EditionOut)
async def create_edition(
    body: EditionIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("edition.create", 201)(
        session,
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.create_edition(session, body, actor=principal),
    )


@router.put("/editions/{edition_id}", response_model=EditionOut)
async def update_edition(
    edition_id: uuid.UUID,
    body: EditionUpdate,
    session: DbSession,
    principal: Catalog,
    key: IdemKey,
) -> JSONResponse:
    return await _write("edition.update")(
        session,
        principal,
        key,
        {"id": str(edition_id), **body.model_dump(mode="json")},
        lambda: service.update_edition(session, edition_id, body, actor=principal),
    )


@router.post("/edition-relations", status_code=201, response_model=RelationOut)
async def create_relation(
    body: RelationIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    return await _write("relation.create", 201)(
        session,
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: service.create_relation(session, body, actor=principal),
    )


@router.delete("/edition-relations/{relation_id}", status_code=204)
async def delete_relation(
    relation_id: uuid.UUID, session: DbSession, principal: Catalog, key: IdemKey
) -> Response:
    async def do() -> idempotency.Result:
        await service.delete_relation(session, relation_id, actor=principal)
        return 204, {}

    status, _ = await idempotency.run(
        session,
        scope=_scope("relation.delete", principal),
        key=key,
        body={"id": str(relation_id)},
        fn=do,
    )
    return Response(status_code=status)


@router.post("/copies", status_code=201)
async def create_copies(
    body: CopyIn, session: DbSession, principal: Catalog, key: IdemKey
) -> list[CopyOut]:
    """入库：一次一盒或多盒（编号自动分配）。"""

    async def do() -> idempotency.Result:
        out = await service.create_copies(session, body, actor=principal)
        return 201, {"items": [c.model_dump(mode="json") for c in out]}

    status, data = await idempotency.run(
        session,
        scope=_scope("copy.create", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    return [CopyOut.model_validate(c) for c in data["items"]]


@router.post("/purchase-orders", status_code=201)
async def enter_purchase_order(
    body: PurchaseOrderIn, session: DbSession, principal: Catalog, key: IdemKey
) -> PurchaseOrderOut:
    """整单采购入库（S27e，AGT-09）：作品、版本、库存、采购信息一起写，任何一行失败就全部不写。"""

    async def do() -> idempotency.Result:
        out = await service.enter_order(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    _, data = await idempotency.run(
        session,
        scope=_scope("purchase.order", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )
    return PurchaseOrderOut.model_validate(data)


@router.get("/copies/{copy_id}/purchase")
async def get_purchase(copy_id: uuid.UUID, session: DbSession, _: Catalog) -> CopyPurchaseOut:
    """一份库存的采购信息（S17，GAM-16）。"""
    return await service.get_purchase(session, copy_id)


@router.put("/copies/purchase")
async def set_purchase(
    body: CopyPurchaseIn, session: DbSession, principal: Catalog, key: IdemKey
) -> list[CopyPurchaseOut]:
    """批量设置采购信息：只改给出的字段，给 null 表示清空（S17 spec §2）。"""

    async def do() -> idempotency.Result:
        out = await service.set_purchase(session, body, actor=principal)
        return 200, {"items": [c.model_dump(mode="json") for c in out]}

    _, data = await idempotency.run(
        session,
        scope=_scope("copy.purchase", principal),
        key=key,
        body=body.model_dump(mode="json", exclude_unset=True),
        fn=do,
    )
    return [CopyPurchaseOut.model_validate(c) for c in data["items"]]


@router.put("/copies/{copy_id}", response_model=CopyDetail)
async def update_copy(
    copy_id: uuid.UUID, body: CopyUpdate, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    """改归属货架层（写位置历史）、备注。"""
    return await _write("copy.update")(
        session,
        principal,
        key,
        {"id": str(copy_id), **body.model_dump(mode="json")},
        lambda: service.update_copy(session, copy_id, body, actor=principal),
    )


@router.post("/copies/{copy_id}/tags", status_code=201)
async def issue_tag(
    copy_id: uuid.UUID, body: AssetTagIssueIn, session: DbSession, principal: Catalog
) -> AssetTagIssued:
    """发放或更换盒子标签。NFC / QR 返回一次性明文链接，所以不走幂等记录。"""
    return await service.issue_tag(session, copy_id, body, actor=principal)


@router.post("/tags/{tag_id}/revoke", status_code=204)
async def revoke_tag(
    tag_id: uuid.UUID, session: DbSession, principal: Catalog, key: IdemKey
) -> Response:
    async def do() -> idempotency.Result:
        await service.revoke_tag(session, tag_id, actor=principal)
        return 204, {}

    status, _ = await idempotency.run(
        session, scope=_scope("tag.revoke", principal), key=key, body={"id": str(tag_id)}, fn=do
    )
    return Response(status_code=status)


# ---------- 后台：批量导入 ----------


@router.get(
    "/imports/template",
    dependencies=[require_permission("gam.catalog.manage")],
    response_class=PlainTextResponse,
)
async def import_template(lang: Literal["zh", "en", "ja"] = "zh") -> PlainTextResponse:
    """CSV 模板（UTF-8 带 BOM，Excel 可直接打开）；lang 为表头语言，导入时三种表头都能识别。"""
    return PlainTextResponse(
        service.template(lang),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="game-import-template.csv"'},
    )


@router.post("/imports/preview", dependencies=[require_permission("gam.catalog.manage")])
async def import_preview(body: ImportIn, session: DbSession) -> ImportReport:
    """校验并预览，不写库。"""
    return await service.preview(session, body)


@router.post("/imports", status_code=201, response_model=ImportResult)
async def run_import(
    body: ImportIn, session: DbSession, principal: Catalog, key: IdemKey
) -> JSONResponse:
    """整批导入：有任何错误则整批不导入（400 GAM_IMPORT_INVALID，details.errors 逐行列出）。"""
    return await _write("import", 201)(
        session,
        principal,
        key,
        {"file_name": body.file_name, "content": body.content},
        lambda: service.run_import(session, body, actor=principal),
    )


# ---------- 租借（S12b） ----------


async def _rental_idem(
    session: DbSession,
    name: str,
    principal: Principal,
    key: str,
    body: dict,
    fn,
    status: int = 200,  # type: ignore[type-arg, no-untyped-def]
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope(f"rental.{name}", principal), key=key, body=body, fn=do
    )


@router.get("/rental-settings")
async def get_rental_settings(session: DbSession, _: CurrentPrincipal) -> RentalSettings:
    return await rentals.get_settings(session)


@router.put("/rental-settings", response_model=RentalSettings)
async def put_rental_settings(
    body: RentalSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _rental_idem(
        session,
        "settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: rentals.put_settings(session, body, actor=principal),
    )


@router.post("/rentals", response_model=RentalOut, status_code=201)
async def create_rental(
    body: RentalIn, session: DbSession, principal: Renter, key: IdemKey
) -> JSONResponse:
    """店员登记租出（扫顾客身份码）。收押金时返回待付押金的订单码。"""
    return await _rental_idem(
        session,
        "create",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: rentals.create(session, body, actor=principal),
        201,
    )


@router.get("/rentals")
async def list_rentals(
    session: DbSession,
    _: Renter,
    view: Annotated[str, Query(pattern="^(open|recent)$")] = "open",
    copy_id: uuid.UUID | None = None,
) -> list[RentalOut]:
    return await rentals.list_rentals(session, view=view, copy_id=copy_id)


@router.get("/me/rentals")
async def my_rentals(session: DbSession, principal: CurrentPrincipal) -> list[RentalOut]:
    assert principal.user_id is not None
    return await rentals.mine(session, principal.user_id)


@router.get("/rentals/{rental_id}")
async def rental_detail(
    rental_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> RentalOut:
    """详情（含配件清单）：店员（gam.rental）或租借人本人。"""
    return await rentals.detail(session, rental_id, principal=principal)


@router.post("/rentals/{rental_id}/cancel", response_model=RentalOut)
async def cancel_rental(
    rental_id: uuid.UUID, body: RentalCancelIn, session: DbSession, principal: Renter, key: IdemKey
) -> JSONResponse:
    return await _rental_idem(
        session,
        "cancel",
        principal,
        key,
        {"id": str(rental_id), **body.model_dump()},
        lambda: rentals.cancel(session, rental_id, body, actor=principal),
    )


@router.post("/rentals/{rental_id}/extend", response_model=RentalOut)
async def extend_rental(
    rental_id: uuid.UUID, body: RentalExtendIn, session: DbSession, principal: Renter, key: IdemKey
) -> JSONResponse:
    return await _rental_idem(
        session,
        "extend",
        principal,
        key,
        {"id": str(rental_id), **body.model_dump()},
        lambda: rentals.extend(session, rental_id, body, actor=principal),
    )


@router.post("/rentals/{rental_id}/return-quote")
async def rental_return_quote(rental_id: uuid.UUID, session: DbSession, _: Renter) -> RentalQuote:
    """归还试算（不写库）：按现在归还的租金、逾期费。"""
    return await rentals.quote(session, rental_id)


@router.post("/rentals/{rental_id}/return", response_model=RentalOut)
async def return_rental(
    rental_id: uuid.UUID, body: RentalReturnIn, session: DbSession, principal: Renter, key: IdemKey
) -> JSONResponse:
    return await _rental_idem(
        session,
        "return",
        principal,
        key,
        {"id": str(rental_id), **body.model_dump()},
        lambda: rentals.return_(session, rental_id, body, actor=principal),
    )


@router.post("/rentals/{rental_id}/lost", response_model=RentalOut)
async def lost_rental(
    rental_id: uuid.UUID, body: RentalLostIn, session: DbSession, principal: Renter, key: IdemKey
) -> JSONResponse:
    """登记丢失：另需 gam.catalog.manage，必须填原因。"""
    return await _rental_idem(
        session,
        "lost",
        principal,
        key,
        {"id": str(rental_id), **body.model_dump()},
        lambda: rentals.lost(session, rental_id, body, actor=principal),
    )


# ---------- 对局记录（S13c，GAM-10） ----------


@router.get("/me/match-options")
async def match_options(session: DbSession, principal: CurrentPrincipal) -> MatchOptions:
    """记一局时的选项：本桌登记的桌游、可选的同桌顾客；不在桌时为空。"""
    return await matches.options(session, _me(principal))


@router.get("/me/matches")
async def my_matches(session: DbSession, principal: CurrentPrincipal) -> MyMatches:
    """我的对局（C-18）：统计 + 最近 100 局；仅作参考。"""
    return await matches.mine(session, _me(principal))


@router.post("/me/matches", response_model=MatchOut, status_code=201)
async def record_match(
    body: MatchIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    uid = _me(principal)

    async def do() -> idempotency.Result:
        return 201, (await matches.record(session, uid, body)).model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("match.record", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.get("/me/plays")
async def my_plays(session: DbSession, principal: CurrentPrincipal) -> list[PlayOut]:
    """玩过的桌游（S35 §4.4）：最近几次到店桌上登记过的，离桌后也可以继续登分。"""
    return await matches.plays(session, _me(principal))


@router.get("/me/matches/{match_id}/photo")
async def my_match_photo(
    match_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> MatchPhotoOut:
    """结算照片（S35 §4.5）：只有记录人能看。"""
    return MatchPhotoOut(data_url=await match_photos.get(session, _me(principal), match_id))


@router.put("/me/matches/{match_id}/photo", status_code=204)
async def put_my_match_photo(
    match_id: uuid.UUID, body: MatchPhotoIn, session: DbSession, principal: CurrentPrincipal
) -> Response:
    """上传或替换结算照片（覆盖写，天然幂等）。"""
    await match_photos.put(session, _me(principal), match_id, body.data_url)
    return Response(status_code=204)


@router.delete("/me/matches/{match_id}/photo", status_code=204)
async def drop_my_match_photo(
    match_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> Response:
    await match_photos.drop(session, _me(principal), match_id)
    return Response(status_code=204)


@router.put("/me/matches/{match_id}/me", response_model=MatchOut)
async def set_my_match_result(
    match_id: uuid.UUID, body: MyResultIn, session: DbSession, principal: CurrentPrincipal
) -> MatchOut:
    """改自己的结果和得分（覆盖写，天然幂等）。"""
    return await matches.set_my_result(session, _me(principal), match_id, body)


@router.delete("/me/matches/{match_id}/me", status_code=204)
async def leave_match(
    match_id: uuid.UUID, session: DbSession, principal: CurrentPrincipal
) -> Response:
    """记录人删除整局；其他人"不是我"把自己移出。"""
    await matches.leave(session, _me(principal), match_id)
    return Response(status_code=204)


# ---------- 配件检查（S13c，GAM-09） ----------


async def _inspect_idem(  # type: ignore[no-untyped-def]
    session: DbSession,
    name: str,
    principal: Principal,
    key: str,
    body: dict,
    fn,
    status: int = 200,  # type: ignore[type-arg]
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await fn()
        return status, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope(f"inspection.{name}", principal), key=key, body=body, fn=do
    )


@router.get("/inspection-settings", dependencies=[require_staff()])
async def get_inspection_settings(session: DbSession) -> InspectionSettings:
    return await inspections.get_settings(session)


@router.put("/inspection-settings", response_model=InspectionSettings)
async def put_inspection_settings(
    body: InspectionSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _inspect_idem(
        session,
        "settings",
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: inspections.put_settings(session, body, actor=principal),
    )


@router.get("/settings", dependencies=[require_staff()])
async def get_gam_settings(session: DbSession) -> GamSettings:
    """想玩、对局、评分的数量和时间规则（M-06 规则 · 桌游库，S28d）。"""
    return await settings.get_settings(session)


@router.put("/settings", response_model=GamSettings)
async def put_gam_settings(
    body: GamSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    return await _write("settings")(
        session,
        principal,
        key,
        body.model_dump(mode="json"),
        lambda: settings.put_settings(session, body, actor=principal),
    )


@router.get("/showcase-settings", dependencies=[require_staff()])
async def get_showcase_settings(session: DbSession) -> ShowcaseSettings:
    """桌游库首页展示设置（M-06 规则 · 桌游库，S16）。"""
    return await showcase.get_settings(session)


@router.put("/showcase-settings", response_model=ShowcaseSettings)
async def put_showcase_settings(
    body: ShowcaseSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await showcase.put_settings(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("showcase.settings", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.get("/inspections", dependencies=[require_staff()])
async def list_inspections(
    session: DbSession,
    status: Literal["OPEN", "DONE", "CANCELLED"] | None = "OPEN",
    copy_id: uuid.UUID | None = None,
) -> list[InspectionOut]:
    """配件检查任务（S-16）：未完成的按生成时间先后；其余按时间倒序，最多 200 条。"""
    return await inspections.list_tasks(session, status, copy_id)


@router.post("/copies/{copy_id}/inspections", response_model=InspectionOut, status_code=201)
async def create_inspection(
    copy_id: uuid.UUID, session: DbSession, principal: CopyStatusPerm, key: IdemKey
) -> JSONResponse:
    return await _inspect_idem(
        session,
        "create",
        principal,
        key,
        {"copy_id": str(copy_id)},
        lambda: inspections.create_manual(session, copy_id, actor=principal),
        201,
    )


@router.post("/inspections/{task_id}/complete", response_model=InspectionOut)
async def complete_inspection(
    task_id: uuid.UUID,
    body: InspectionCompleteIn,
    session: DbSession,
    principal: CopyStatusPerm,
    key: IdemKey,
) -> JSONResponse:
    return await _inspect_idem(
        session,
        "complete",
        principal,
        key,
        {"id": str(task_id), **body.model_dump(mode="json")},
        lambda: inspections.complete(session, task_id, body, actor=principal),
    )


@router.post("/inspections/{task_id}/cancel", response_model=InspectionOut)
async def cancel_inspection(
    task_id: uuid.UUID,
    body: InspectionCancelIn,
    session: DbSession,
    principal: CopyStatusPerm,
    key: IdemKey,
) -> JSONResponse:
    return await _inspect_idem(
        session,
        "cancel",
        principal,
        key,
        {"id": str(task_id), **body.model_dump(mode="json")},
        lambda: inspections.cancel(session, task_id, body, actor=principal),
    )
