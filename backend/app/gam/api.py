"""GAM 的路由（/api/v1/gam）。"""

import uuid
from typing import Annotated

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
    AssetTagIssued,
    AssetTagIssueIn,
    CopyDetail,
    CopyIn,
    CopyOut,
    CopyPublic,
    CopyStatus,
    CopyStatusIn,
    CopyUpdate,
    CountOut,
    EditionIn,
    EditionOut,
    EditionUpdate,
    FloorOut,
    ImportIn,
    ImportReport,
    ImportResult,
    MaintenanceIn,
    MaintenanceOut,
    MaintenanceUpdate,
    ManifestIn,
    ManifestOut,
    MyTableGames,
    PlaceIn,
    PlacementOut,
    PlaceOut,
    RelationIn,
    RelationOut,
    ReshelveIn,
    ReshelveOut,
    TermIn,
    TermKind,
    TermOut,
    TermUpdate,
    TitleBrief,
    TitleDetail,
    TitleIn,
    TitleKind,
    TitleUpdate,
    WishOut,
)
from app.gam.service import wishlist
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/gam", tags=["gam"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Catalog = Annotated[Principal, require_permission("gam.catalog.manage")]
CopyStatusPerm = Annotated[Principal, require_permission("gam.copy.status")]
Placer = Annotated[Principal, require_permission("gam.placement.manage")]
Reshelver = Annotated[Principal, require_permission("gam.reshelve")]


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
) -> list[TitleBrief]:
    """桌游库搜索与筛选（C-02）。机制多选时要求全部满足；顾客只看到上架的作品。"""
    return await service.search_titles(
        session,
        q=q,
        players=players,
        max_difficulty=max_difficulty,
        max_duration=max_duration,
        mechanic_ids=mechanic,
        kind=kind,
        include_unlisted=_sees_unlisted(principal),
    )


@router.get("/titles/{title_id}")
async def get_title(
    title_id: uuid.UUID, session: DbSession, principal: OptionalPrincipal
) -> TitleDetail:
    """作品详情（C-03）：基础信息、扩展、版本与关系、在架盒数；登录时含是否在想玩清单。"""
    out = await service.get_title(session, title_id, include_unlisted=_sees_unlisted(principal))
    if principal is not None and principal.user_id is not None:
        out.in_wishlist = await wishlist.contains(session, principal.user_id, title_id)
    return out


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
    """词表（机制、推荐标签），含已停用的词（active=false）。"""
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
async def import_template() -> PlainTextResponse:
    """CSV 模板（UTF-8 带 BOM，Excel 可直接打开）。"""
    return PlainTextResponse(
        service.template(),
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
