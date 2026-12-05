"""PLT 的路由：健康检查，以及仅在开发 / 测试环境启用的接口。"""

from typing import Any

from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core import db
from app.core.auth import CurrentPrincipal

public_router = APIRouter(tags=["health"])
api_router = APIRouter(prefix="/api/v1/plt", tags=["plt"])


def _head_revision() -> str | None:
    cfg = Config("alembic.ini")
    return ScriptDirectory.from_config(cfg).get_current_head()


@public_router.get("/health")
async def health() -> dict[str, str]:
    """进程存活。"""
    return {"status": "ok"}


@public_router.get("/ready", responses={503: {"description": "数据库不可用或迁移不是最新"}})
async def ready() -> Any:
    """数据库可连接，并且迁移已经是最新版本。"""
    try:
        async with db.get_engine().connect() as conn:
            current = (
                await conn.execute(text("SELECT version_num FROM public.alembic_version"))
            ).scalar_one_or_none()
    except Exception:  # noqa: BLE001 — 任何数据库错误都视为未就绪
        return JSONResponse(status_code=503, content={"status": "unavailable", "db": "down"})
    head = _head_revision()
    if current != head:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "db": "up", "migration": "outdated"},
        )
    return {"status": "ok", "db": "up", "migration": "latest"}


@api_router.get("/ping")
async def ping(principal: CurrentPrincipal) -> dict[str, str]:
    """需要鉴权的探活接口，用于验证鉴权占位依赖。"""
    return {"status": "ok", "actor_type": principal.actor_type}
