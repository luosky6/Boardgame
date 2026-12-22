"""IAM 的路由（/api/v1/iam）。

签发令牌或一次性密钥的接口（登录、后台登录票据、身份码、邀请码）不走幂等记录：
响应里有明文令牌，不能存进数据库；重复提交只会多生成一个码，没有副作用。
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse

from app.core.auth import CurrentPrincipal, Principal, require_permission, require_staff
from app.core.db import DbSession
from app.core.errors import Conflict
from app.core.reasons import reason_items
from app.iam import service
from app.iam.schemas import (
    DeletionBlocked,
    IamSettings,
    IdentityCodeOut,
    IdentityCodeResolveIn,
    InviteAcceptIn,
    InviteIn,
    InviteOut,
    LoginIn,
    LoginOut,
    MenuClient,
    MenuOut,
    MenuUpdate,
    MeOut,
    MeUpdate,
    MyMenuOut,
    PasswordChangeIn,
    PasswordLoginIn,
    PasswordLoginOut,
    PasswordPolicyOut,
    PermissionOut,
    PermissionUpdate,
    PhoneIn,
    RoleIn,
    RoleOut,
    RoleUpdate,
    SessionInfo,
    StaffAccountIn,
    StaffAddIn,
    StaffOut,
    StaffPasswordIn,
    StaffUpdate,
    TicketOut,
    TicketPollIn,
    TicketScanIn,
    TicketStatusOut,
    UserBrief,
)
from app.iam.service import admin_login, admin_password
from app.plt.service import idempotency

router = APIRouter(prefix="/api/v1/iam", tags=["iam"])

IdemKey = Annotated[str, Depends(idempotency.require_key)]
Staff = Annotated[Principal, require_staff()]
ConfigAdmin = Annotated[Principal, require_permission("plt.config.manage")]
StaffManager = Annotated[Principal, require_permission("iam.staff.manage")]


def _scope(name: str, p: Principal) -> str:
    return f"iam.{name}:{p.actor_id}"


# ---------- 登录与会话 ----------


@router.post("/auth/wechat-login")
async def wechat_login(body: LoginIn, session: DbSession) -> LoginOut:
    """小程序登录：首次登录自动建号（IAM-01）。"""
    return await service.login_wechat(session, body.code, body.channel, body.ref)


@router.post("/auth/logout", status_code=204)
async def logout(session: DbSession, principal: CurrentPrincipal) -> Response:
    await service.logout(session, principal)
    return Response(status_code=204)


@router.get("/auth/session")
async def current_session(session: DbSession, principal: CurrentPrincipal) -> SessionInfo:
    """当前登录状态：资料、员工身份与权限点（实时）。"""
    return await service.session_info(session, principal)


# ---------- 本人 ----------


@router.get("/me")
async def get_me(session: DbSession, principal: CurrentPrincipal) -> MeOut:
    return await service.get_me(session, principal)


@router.patch("/me", response_model=MeOut)
async def update_me(
    body: MeUpdate, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_me(session, body, principal=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("me.update", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.post("/me/phone", response_model=MeOut)
async def set_phone(
    body: PhoneIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """授权手机号（可选，不作为任何操作的前提）。"""

    async def do() -> idempotency.Result:
        out = await service.set_phone(session, body.code, principal=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope("me.phone", principal), key=key, body=body.model_dump(), fn=do
    )


@router.post("/me/identity-code")
async def identity_code(session: DbSession, principal: CurrentPrincipal) -> IdentityCodeOut:
    """签发新的动态身份码（60 秒有效）。"""
    return await service.issue_identity_code(session, principal=principal)


@router.post(
    "/me/deletion",
    status_code=204,
    responses={409: {"model": DeletionBlocked, "description": "不满足注销条件"}},
)
async def delete_me(session: DbSession, principal: CurrentPrincipal, key: IdemKey) -> Response:
    """注销账号：不满足条件时返回 409 和原因列表；成功后匿名化（privacy.md §3）。"""

    async def do() -> idempotency.Result:
        reasons = await service.delete_account(session, principal=principal)
        if reasons:
            raise Conflict(
                "IAM_DELETION_BLOCKED",
                "暂时不能注销",
                details={
                    "reasons": [str(r) for r in reasons],
                    # 与 reasons 按下标对应的说明码 + 参数，前端按码翻译（S22）
                    "reason_items": [i.model_dump() for i in reason_items(reasons)],
                },
            )
        return 204, {}

    status, _ = await idempotency.run(
        session, scope=_scope("me.delete", principal), key=key, body={}, fn=do
    )
    return Response(status_code=status)


# ---------- 店员：识别顾客 ----------


@router.post("/identity-codes/resolve")
async def resolve_identity_code(
    body: IdentityCodeResolveIn, session: DbSession, _: Staff
) -> UserBrief:
    """店员扫顾客身份码 → 用户简要信息（手机号脱敏）。只识别，不触发操作。"""
    return await service.identify_by_code(session, body.text)


@router.get("/users/{code}", dependencies=[require_permission("iam.user.view")])
async def get_user(code: str, session: DbSession) -> UserBrief:
    return await service.find_user_by_code(session, code)


# ---------- 后台扫码登录 ----------


@router.post("/admin-login/tickets")
async def create_ticket(session: DbSession) -> TicketOut:
    """后台申请登录二维码（2 分钟有效）。"""
    return await admin_login.create_ticket(session)


@router.post("/admin-login/tickets/{ticket_id}/poll")
async def poll_ticket(
    ticket_id: uuid.UUID, body: TicketPollIn, session: DbSession
) -> TicketStatusOut:
    """后台轮询；员工确认后一次性领取后台令牌。"""
    return await admin_login.poll(session, ticket_id, body.poll_secret)


@router.post("/admin-login/password")
async def password_login(body: PasswordLoginIn) -> PasswordLoginOut:
    """后台账号密码登录（内置管理员，S11 spec §9.1）。需要改密码时不发令牌。"""
    return await admin_password.login(body.username, body.password)


@router.get("/password-policy")
async def password_policy(session: DbSession) -> PasswordPolicyOut:
    """员工密码规则（公开：首次登录改密页要用）。"""
    s = await service.get_settings(session)
    return PasswordPolicyOut(min_length=s.password_min_length)


@router.get("/settings")
async def get_iam_settings(session: DbSession, _: Staff) -> IamSettings:
    return await service.get_settings(session)


@router.put("/settings", response_model=IamSettings)
async def put_iam_settings(
    body: IamSettings, session: DbSession, principal: ConfigAdmin, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.put_settings(session, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("settings", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.post("/admin-login/password/change")
async def password_change(body: PasswordChangeIn) -> PasswordLoginOut:
    """校验原密码后改密码，并发后台令牌。"""
    return await admin_password.change(body.username, body.password, body.new_password)


@router.post("/admin-login/scan")
async def scan_ticket(body: TicketScanIn, session: DbSession, principal: Staff) -> TicketStatusOut:
    """小程序扫码：只打开确认页，不登录。"""
    return await admin_login.scan(session, body.qr_text, principal=principal)


@router.post("/admin-login/confirm")
async def confirm_ticket(
    body: TicketScanIn, session: DbSession, principal: Staff
) -> TicketStatusOut:
    return await admin_login.decide(session, body.qr_text, confirm=True, principal=principal)


@router.post("/admin-login/reject")
async def reject_ticket(
    body: TicketScanIn, session: DbSession, principal: Staff
) -> TicketStatusOut:
    return await admin_login.decide(session, body.qr_text, confirm=False, principal=principal)


# ---------- 员工与角色（店长后台） ----------


@router.get("/permissions", dependencies=[require_permission("iam.staff.manage")])
async def list_permissions(session: DbSession) -> list[PermissionOut]:
    """权限点资料（permissions.md §3），按排序。"""
    return await service.list_permissions(session)


@router.put("/permissions/{code}", response_model=PermissionOut)
async def update_permission(
    code: str, body: PermissionUpdate, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    """改权限点的名称、分组、排序；只有店长可以。"""

    async def do() -> idempotency.Result:
        out = await service.update_permission(session, code, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("permission.update", principal),
        key=key,
        body={"code": code, **body.model_dump()},
        fn=do,
    )


@router.get("/menus/mine")
async def my_menus(
    session: DbSession, principal: Staff, client: MenuClient = "ADMIN"
) -> list[MyMenuOut]:
    """当前员工有权限看的菜单；visible 为假的不放进导航。"""
    return await service.my_menus(session, client, principal)


@router.get("/menus", dependencies=[require_permission("iam.staff.manage")])
async def list_menus(session: DbSession) -> list[MenuOut]:
    return await service.list_menus(session)


@router.put("/menus/{code}", response_model=MenuOut)
async def update_menu(
    code: str, body: MenuUpdate, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    """改菜单的名称、图标、排序、显示、所需权限点；只有店长可以。"""

    async def do() -> idempotency.Result:
        out = await service.update_menu(session, code, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("menu.update", principal),
        key=key,
        body={"code": code, **body.model_dump()},
        fn=do,
    )


@router.get("/roles", dependencies=[require_permission("iam.staff.manage")])
async def list_roles(session: DbSession) -> list[RoleOut]:
    return await service.list_roles(session)


@router.post("/roles", status_code=201, response_model=RoleOut)
async def create_role(
    body: RoleIn, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.create_role(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope("role.create", principal), key=key, body=body.model_dump(), fn=do
    )


@router.put("/roles/{role_id}", response_model=RoleOut)
async def update_role(
    role_id: uuid.UUID, body: RoleUpdate, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    async def do() -> idempotency.Result:
        out = await service.update_role(session, role_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("role.update", principal),
        key=key,
        body={"id": str(role_id), **body.model_dump()},
        fn=do,
    )


@router.get("/staff", dependencies=[require_permission("iam.staff.manage")])
async def list_staff(session: DbSession) -> list[StaffOut]:
    return await service.list_staff(session)


@router.post("/staff", status_code=201, response_model=StaffOut)
async def add_staff(
    body: StaffAddIn, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    """按用户编号添加员工。"""

    async def do() -> idempotency.Result:
        out = await service.add_staff_by_code(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("staff.add", principal),
        key=key,
        body=body.model_dump(mode="json"),
        fn=do,
    )


@router.put("/staff/{staff_id}", response_model=StaffOut)
async def update_staff(
    staff_id: uuid.UUID,
    body: StaffUpdate,
    session: DbSession,
    principal: StaffManager,
    key: IdemKey,
) -> JSONResponse:
    """改角色、改显示名、停用 / 恢复。"""

    async def do() -> idempotency.Result:
        out = await service.update_staff(session, staff_id, body, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session,
        scope=_scope("staff.update", principal),
        key=key,
        body={"id": str(staff_id), **body.model_dump(mode="json")},
        fn=do,
    )


@router.post("/staff-accounts", status_code=201, response_model=StaffOut)
async def add_staff_account(
    body: StaffAccountIn, session: DbSession, principal: StaffManager, key: IdemKey
) -> JSONResponse:
    """添加账号密码登录的员工（S11 spec §9.4）：首次登录必须改密码。"""

    async def do() -> idempotency.Result:
        out = await admin_password.create_account(session, body, actor=principal)
        return 201, out.model_dump(mode="json")

    # 幂等摘要不含密码明文
    digest = {**body.model_dump(mode="json", exclude={"password"})}
    return await idempotency.respond(
        session, scope=_scope("staff.account", principal), key=key, body=digest, fn=do
    )


@router.post("/staff/{staff_id}/password", status_code=204)
async def reset_staff_password(
    staff_id: uuid.UUID, body: StaffPasswordIn, session: DbSession, principal: StaffManager
) -> Response:
    """店长重置员工密码：临时密码，对方下次登录必须修改。"""
    await admin_password.set_temporary_password(session, staff_id, body.password, actor=principal)
    return Response(status_code=204)


@router.post("/staff-invites", status_code=201)
async def create_invite(body: InviteIn, session: DbSession, principal: StaffManager) -> InviteOut:
    """生成一次性邀请码（店员用小程序扫码绑定）。"""
    return await service.create_invite(session, body, actor=principal)


@router.post("/staff-invites/accept", response_model=StaffOut)
async def accept_invite(
    body: InviteAcceptIn, session: DbSession, principal: CurrentPrincipal, key: IdemKey
) -> JSONResponse:
    """店员扫码后在小程序确认绑定。"""

    async def do() -> idempotency.Result:
        out = await service.accept_invite(session, body.text, body.display_name, actor=principal)
        return 200, out.model_dump(mode="json")

    return await idempotency.respond(
        session, scope=_scope("invite.accept", principal), key=key, body=body.model_dump(), fn=do
    )
