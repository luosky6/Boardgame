"""STR 的路由（/api/v1/str）。"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse

from app.core.auth import Principal, require_permission, require_staff
from app.core.db import DbSession
from app.core.errors import NotFound
from app.plt.service import idempotency
from app.str import service
from app.str.schemas import (
    LayoutIn,
    LayoutOut,
    ShelfIn,
    ShelfOut,
    StoreAccentIn,
    StoreLogoIn,
    StoreOut,
    StoreUpdate,
    TableIn,
    TableOut,
    TablePublic,
    TableServiceIn,
    TableTypeIn,
    TableTypeOut,
    TableUpdate,
    TagIssued,
    TagIssueIn,
)

router = APIRouter(prefix="/api/v1/str", tags=["str"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
LayoutManager = Annotated[Principal, require_permission("str.layout.manage")]
TableMaintainer = Annotated[Principal, require_permission("str.table.maintain")]


def _scope(name: str, p: Principal) -> str:
    return f"str.{name}:{p.actor_id}"


# ---------- 公开 ----------


@router.get("/store")
async def get_store(session: DbSession) -> StoreOut:
    """门店信息和营业时间（公开）。"""
    return await service.get_store(session)


@router.get(
    "/store/logo",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}, 404: {"description": "没有上传 logo"}},
)
async def get_store_logo(session: DbSession) -> Response:
    """店铺 logo 图片（公开）。地址带 ?v=版本，所以可以长期缓存。"""
    logo = await service.get_logo(session)
    if logo is None:
        raise NotFound("STR_LOGO_NONE", "还没有上传店铺 logo")
    mime, data = logo
    return Response(
        content=data,
        media_type=mime,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/layout")
async def get_layout(session: DbSession) -> LayoutOut:
    """门店地图（公开：只有几何和桌位、货架 ID，不含人）。"""
    return await service.get_layout(session)


@router.get("/tags/{token}", responses={410: {"description": "标签已更换失效"}})
async def resolve_tag(token: str, session: DbSession) -> TablePublic:
    """扫桌位二维码 / 碰 NFC → 桌位公开信息（只打开页面，不触发任何操作）。"""
    return await service.resolve_tag(session, token)


# ---------- 店员 ----------


@router.get("/tables", dependencies=[require_staff()])
async def list_tables(session: DbSession) -> list[TableOut]:
    return await service.list_tables(session)


@router.get("/table-types", dependencies=[require_staff()])
async def list_table_types(session: DbSession) -> list[TableTypeOut]:
    return await service.list_table_types(session)


@router.get("/shelves", dependencies=[require_staff()])
async def list_shelves(session: DbSession) -> list[ShelfOut]:
    return await service.list_shelves(session)


@router.post("/tables/{table_id}/service", response_model=TableOut)
async def set_table_service(
    table_id: uuid.UUID,
    body: TableServiceIn,
    session: DbSession,
    principal: TableMaintainer,
    key: IdemKey,
) -> JSONResponse:
    """停用 / 恢复桌位（需原因）。"""

    async def do() -> idempotency.Result:
        out = await service.set_table_service(session, table_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("table.service", principal),
        key=key,
        body={"id": str(table_id), **body.model_dump()},
        fn=do,
    )


# ---------- 店长后台 ----------


@router.put("/store", response_model=StoreOut)
async def update_store(
    body: StoreUpdate, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_store(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("store.update", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.put("/store/accent", response_model=StoreOut)
async def put_store_accent(
    body: StoreAccentIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    """设置全局强调色（S25）：三端共用，从预设里选。"""

    async def do() -> idempotency.Result:
        out = await service.set_accent(session, body.accent, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("store.accent", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.put("/store/logo", response_model=StoreOut)
async def put_store_logo(
    body: StoreLogoIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    """上传或更换店铺 logo（替换默认占位标）。"""

    async def do() -> idempotency.Result:
        out = await service.set_logo(session, body.data_url, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("store.logo", principal),
        key=key,
        body={"bytes": len(body.data_url)},
        fn=do,
    )


@router.delete("/store/logo", response_model=StoreOut)
async def delete_store_logo(session: DbSession, principal: LayoutManager) -> StoreOut:
    """清除店铺 logo，恢复默认占位标（重复调用结果相同）。"""
    return await service.set_logo(session, None, actor=principal)


@router.put("/layout", response_model=LayoutOut)
async def save_layout(
    body: LayoutIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    """整张地图替换保存（版本不一致报冲突）。"""

    async def do() -> idempotency.Result:
        out = await service.save_layout(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("layout.save", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.post("/table-types", status_code=201, response_model=TableTypeOut)
async def create_table_type(
    body: TableTypeIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.create_table_type(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("table_type.create", principal),
        key=key,
        body=body.model_dump(),
        fn=do,
    )


@router.put("/table-types/{type_id}", response_model=TableTypeOut)
async def update_table_type(
    type_id: uuid.UUID,
    body: TableTypeIn,
    session: DbSession,
    principal: LayoutManager,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_table_type(session, type_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("table_type.update", principal),
        key=key,
        body={"id": str(type_id), **body.model_dump()},
        fn=do,
    )


@router.post("/tables", status_code=201, response_model=TableOut)
async def create_table(
    body: TableIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.create_table(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("table.create", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.put("/tables/{table_id}", response_model=TableOut)
async def update_table(
    table_id: uuid.UUID,
    body: TableUpdate,
    session: DbSession,
    principal: LayoutManager,
    key: IdemKey,
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_table(session, table_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("table.update", principal),
        key=key,
        body={"id": str(table_id), **body.model_dump(mode="json")},
        fn=do,
    )


@router.post("/tables/{table_id}/tags", status_code=201)
async def issue_tag(
    table_id: uuid.UUID, body: TagIssueIn, session: DbSession, principal: LayoutManager
) -> TagIssued:
    """发放或更换桌位标签，返回一次性明文链接（用于打印二维码或写入 NFC）。

    不走幂等记录：响应里有明文令牌，不能存进数据库。重复提交只会再换一次标签。
    """
    return await service.issue_tag(session, table_id, body.kind, actor=principal)


@router.post("/shelves", status_code=201, response_model=ShelfOut)
async def create_shelf(
    body: ShelfIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.create_shelf(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("shelf.create", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.put("/shelves/{shelf_id}", response_model=ShelfOut)
async def update_shelf(
    shelf_id: uuid.UUID, body: ShelfIn, session: DbSession, principal: LayoutManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_shelf(session, shelf_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("shelf.update", principal),
        key=key,
        body={"id": str(shelf_id), **body.model_dump(mode="json")},
        fn=do,
    )
