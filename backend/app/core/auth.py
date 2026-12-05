"""鉴权占位依赖（S1）。S2 替换为真实的微信登录与员工鉴权。

只在 dev / test 环境放行；生产配置下拒绝所有请求（S1-AC-13）。
"""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import Unauthorized


@dataclass(frozen=True)
class Principal:
    actor_type: str  # USER / STAFF / SYSTEM / DEV
    actor_id: str


def get_principal(request: Request) -> Principal:
    settings: Settings = getattr(request.app.state, "settings", None) or get_settings()
    if settings.is_prod:
        raise Unauthorized("CORE_AUTH_NOT_CONFIGURED", "鉴权尚未配置")
    return Principal(actor_type="DEV", actor_id="dev")


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
