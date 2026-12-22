"""IAM 对外的数据结构。"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from app.core.reasons import ReasonItem

Nickname = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
DisplayName = Nickname


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserBrief(_Out):
    """给其他模块和店员看的用户信息：手机号只有脱敏结果。"""

    id: uuid.UUID
    code: str
    nickname: str | None
    avatar_url: str | None
    phone_masked: str | None

    @property
    def display_name(self) -> str:
        return self.nickname or self.code


class MeOut(UserBrief):
    show_in_companions: bool
    version: int


class MeUpdate(BaseModel):
    nickname: Nickname | None = None
    avatar_url: Annotated[str, StringConstraints(max_length=500)] | None = None
    show_in_companions: bool
    version: int


class StaffInfo(BaseModel):
    staff_id: uuid.UUID
    store_id: uuid.UUID
    display_name: str
    role_code: str
    role_name: str
    permissions: list[str]


class LoginIn(BaseModel):
    code: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    # 获客渠道编号（S13a，DAT-03）：只在这次登录新建账户时记来源；格式不对的直接忽略
    channel: Annotated[str, StringConstraints(max_length=64)] | None = None
    # 邀请人用户编号（S18，MBR-12）：只在这次登录新建账户时记邀请关系；不存在的直接忽略
    ref: Annotated[str, StringConstraints(max_length=16)] | None = None


class LoginOut(BaseModel):
    token: str
    expires_at: datetime
    user: MeOut
    staff: StaffInfo | None


class PasswordLoginIn(BaseModel):
    username: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PasswordChangeIn(PasswordLoginIn):
    new_password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PasswordLoginOut(BaseModel):
    """must_change 为真时没有令牌，需要先改密码（S11 spec §9.1）。"""

    must_change: bool
    login: LoginOut | None


class SessionInfo(BaseModel):
    user: MeOut
    staff: StaffInfo | None


class PhoneIn(BaseModel):
    code: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class IdentityCodeOut(BaseModel):
    text: str  # 二维码内容：bg:id:<token>
    expires_at: datetime


class IdentityCodeResolveIn(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class DeletionBlocked(BaseModel):
    reasons: list[str]
    reason_items: list[ReasonItem] = Field(default_factory=list)  # 与 reasons 按下标对应


# ---------- 员工与角色 ----------


class RoleOut(_Out):
    id: uuid.UUID
    code: str
    name: str
    is_preset: bool
    version: int
    permissions: list[str]


class RoleIn(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,31}$")]
    name: Nickname
    permissions: list[str]


class RoleUpdate(BaseModel):
    name: Nickname
    permissions: list[str]
    version: int


def _blank_to_none(v: object) -> object:
    return None if isinstance(v, str) and not v.strip() else v


def _text(max_length: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)


# 英文、日文可以不填；空白按没填处理，界面显示中文（S28b spec §4.4）
OptText64 = Annotated[Annotated[str, _text(64)] | None, BeforeValidator(_blank_to_none)]
OptText128 = Annotated[Annotated[str, _text(128)] | None, BeforeValidator(_blank_to_none)]
OptText300 = Annotated[Annotated[str, _text(300)] | None, BeforeValidator(_blank_to_none)]
SortNo = Annotated[int, Field(ge=0, le=99999)]


class PermissionOut(_Out):
    code: str
    label: str
    label_en: str | None
    label_ja: str | None
    group_name: str
    group_en: str | None
    group_ja: str | None
    sort: int
    staff_default: bool
    requires_reason: bool
    active: bool
    # 启用，并且当前版本的程序认识：只有这样的权限点能分配给角色
    assignable: bool
    version: int


class PermissionUpdate(BaseModel):
    """编码、店员默认、需原因、启用随版本变化，不能在后台改；提交了就报 422。"""

    model_config = ConfigDict(extra="forbid")

    label: Annotated[str, _text(64)]
    label_en: OptText128 = None
    label_ja: OptText128 = None
    group_name: Annotated[str, _text(32)]
    group_en: OptText64 = None
    group_ja: OptText64 = None
    sort: SortNo
    version: int


MenuClient = Literal["ADMIN"]


class MyMenuOut(_Out):
    """当前员工有权限看的菜单。visible 为假的不放进导航，直接打开网址仍能进。"""

    code: str
    placement: Literal["SIDEBAR", "TOPBAR"]
    path: str
    open_new: bool
    title: str
    title_en: str | None
    title_ja: str | None
    summary: str
    summary_en: str | None
    summary_ja: str | None
    icon: str
    visible: bool


class MenuOut(MyMenuOut):
    client: MenuClient
    sort: int
    locked: bool
    permissions: list[str]
    version: int


class MenuUpdate(BaseModel):
    """编号、路径、位置、打开方式不能在后台改；提交了就报 422。"""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, _text(32)]
    title_en: OptText64 = None
    title_ja: OptText64 = None
    summary: Annotated[str, _text(200)]
    summary_en: OptText300 = None
    summary_ja: OptText300 = None
    icon: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z-]{0,31}$")]
    sort: SortNo
    visible: bool
    permissions: list[str]
    version: int


class StaffOut(BaseModel):
    id: uuid.UUID
    user: UserBrief
    display_name: str
    role_id: uuid.UUID
    role_name: str
    status: Literal["ACTIVE", "DISABLED"]
    version: int
    # 账号密码登录的账号名；只用微信登录的员工为空（S11 spec §9.4）
    username: str | None = None


class StaffAddIn(BaseModel):
    user_code: Annotated[str, StringConstraints(pattern=r"^U\d{6,}$")]
    role_id: uuid.UUID
    display_name: DisplayName | None = None


def _normalize_username(v: object) -> object:
    return v.strip().lower() if isinstance(v, str) else v


# 账号名：先去空格、转小写，再校验格式（S11 spec §9.4）
Username = Annotated[
    str,
    BeforeValidator(_normalize_username),
    StringConstraints(pattern=r"^[a-z][a-z0-9_.-]{2,31}$"),
]


class StaffAccountIn(BaseModel):
    """店长添加账号密码账号（S11 spec §9.4）。"""

    username: Username
    display_name: DisplayName
    role_id: uuid.UUID
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class StaffPasswordIn(BaseModel):
    """店长重置员工密码：临时密码，对方下次登录必须修改。"""

    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class StaffUpdate(BaseModel):
    role_id: uuid.UUID
    display_name: DisplayName
    status: Literal["ACTIVE", "DISABLED"]
    version: int


class InviteIn(BaseModel):
    role_id: uuid.UUID
    valid_hours: int = Field(default=24, ge=1, le=168)


class InviteOut(BaseModel):
    text: str  # 二维码内容：bg:invite:<code>
    role_name: str
    expires_at: datetime


class InviteAcceptIn(BaseModel):
    text: Annotated[str, StringConstraints(min_length=1, max_length=256)]
    display_name: DisplayName | None = None


# ---------- 后台扫码登录 ----------


class TicketOut(BaseModel):
    ticket_id: uuid.UUID
    poll_secret: str  # 只给后台浏览器，用于轮询和领取令牌
    qr_text: str  # 二维码内容：bg:login:<qr>
    expires_at: datetime


class TicketPollIn(BaseModel):
    poll_secret: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class TicketStatusOut(BaseModel):
    status: Literal["PENDING", "SCANNED", "CONFIRMED", "CLAIMED", "REJECTED", "EXPIRED"]
    login: LoginOut | None = None


class TicketScanIn(BaseModel):
    qr_text: Annotated[str, StringConstraints(min_length=1, max_length=256)]


class IamSettings(BaseModel):
    """配置 iam.settings（S23）：员工密码最少字符数，不可低于 8。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    password_min_length: Annotated[int, Field(ge=8, le=32)] = 8


class PasswordPolicyOut(BaseModel):
    """密码规则（公开，首次登录改密页要用）。"""

    min_length: int
