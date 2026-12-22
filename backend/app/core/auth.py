"""鉴权（S2）：令牌解析可插拔，core 不依赖 IAM。

- 请求头 `Authorization: Bearer <token>`；令牌由 IAM 签发和解析。
- 应用启动时由 app.main 注册 IAM 的解析器（`register_token_resolver`）。
- 每次请求实时解析会话、员工状态和权限点，所以停用员工、改权限立即生效。
- 路由用 `CurrentPrincipal`（必须登录）、`require_staff()`（任一在职员工）、
  `require_permission(code)`（指定权限点）声明访问要求。
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Annotated, Any

from fastapi import Depends, Request
from pydantic import StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import DbSession
from app.core.errors import Forbidden, Unauthorized
from app.core.permissions import ALL_CODES

APP = "APP"  # 小程序会话
ADMIN = "ADMIN"  # 后台会话


@dataclass(frozen=True)
class Principal:
    actor_type: str  # USER / SYSTEM
    actor_id: str
    user_id: uuid.UUID | None = None
    session_id: uuid.UUID | None = None
    session_kind: str | None = None  # APP / ADMIN
    store_id: uuid.UUID | None = None
    staff_id: uuid.UUID | None = None
    role_code: str | None = None
    permissions: frozenset[str] = field(default_factory=frozenset)

    @property
    def is_staff(self) -> bool:
        return self.staff_id is not None

    def has(self, code: str) -> bool:
        return code in self.permissions


TokenResolver = Callable[[AsyncSession, str], Awaitable[Principal | None]]
_resolver: TokenResolver | None = None


def register_token_resolver(resolver: TokenResolver | None) -> None:
    global _resolver
    _resolver = resolver


# 权限点的显示名存在 IAM 的表里（ADR 0015）；core 不依赖 IAM，由 app.main 注册查询函数
PermissionLabel = Callable[[AsyncSession, str], Awaitable[str | None]]
_permission_label: PermissionLabel | None = None


def register_permission_label(lookup: PermissionLabel | None) -> None:
    global _permission_label
    _permission_label = lookup


def _bearer(request: Request) -> str | None:
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


async def get_optional_principal(request: Request, session: DbSession) -> Principal | None:
    token = _bearer(request)
    if token is None:
        return None
    if _resolver is None:
        raise Unauthorized("CORE_AUTH_NOT_CONFIGURED", "鉴权尚未配置")
    principal = await _resolver(session, token)
    if principal is None:
        raise Unauthorized("CORE_AUTH_INVALID", "登录已失效，请重新登录")
    request.state.principal = principal
    return principal


async def get_principal(
    principal: Annotated[Principal | None, Depends(get_optional_principal)],
) -> Principal:
    if principal is None:
        raise Unauthorized("CORE_AUTH_REQUIRED", "请先登录")
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
OptionalPrincipal = Annotated[Principal | None, Depends(get_optional_principal)]


def require_staff() -> Any:
    """任一在职员工。"""

    async def dependency(principal: CurrentPrincipal) -> Principal:
        if not principal.is_staff:
            raise Forbidden("CORE_STAFF_REQUIRED", "只有店员可以操作")
        return principal

    dependency.required_staff = True  # type: ignore[attr-defined]
    return Depends(dependency)


def require_permission(code: str) -> Any:
    """指定权限点。需原因的权限点，请求体必须包含必填的 `reason` 字段（见 Reason 类型）。"""
    if code not in ALL_CODES:
        raise ValueError(f"未定义的权限点：{code}")

    async def dependency(principal: CurrentPrincipal, session: DbSession) -> Principal:
        if not principal.has(code):
            label = await _permission_label(session, code) if _permission_label else None
            raise Forbidden(
                "CORE_PERMISSION_DENIED",
                f"缺少权限：{label or code}",
                details={"permission": code},
            )
        return principal

    dependency.permission_code = code  # type: ignore[attr-defined]
    return Depends(dependency)


# 需原因的操作：请求体里放一个 `reason: Reason` 字段（必填）
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
