"""IAM 身份模块的表（schema: iam）。字段说明见 docs/architecture/erd.md §1。"""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Sequence,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "iam"

USER_CODE_SEQ = Sequence("user_code_seq", schema=SCHEMA, metadata=Base.metadata)

ACTIVE = "ACTIVE"
DISABLED = "DISABLED"
DELETED = "DELETED"
REVOKED = "REVOKED"

ROLE_MANAGER = "manager"
ROLE_STAFF = "staff"


class AppUser(Base):
    """用户。普通用户和会员共用；注销后匿名化保留（privacy.md §3）。"""

    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("status IN ('ACTIVE', 'DISABLED', 'DELETED')", name="status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)  # U000001
    nickname: Mapped[str | None] = mapped_column(String(32))
    avatar_url: Mapped[str | None] = mapped_column(String(500))
    phone_enc: Mapped[str | None] = mapped_column(String(200))  # AES-GCM 密文
    phone_masked: Mapped[str | None] = mapped_column(String(16))  # 138****0000
    status: Mapped[str] = mapped_column(String(16), server_default=ACTIVE)
    show_in_companions: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    deleted_at: Mapped[datetime | None]


class WechatIdentity(Base):
    """微信身份。注销时删除，所以同一个微信再登录会建新账户。"""

    __tablename__ = "wechat_identity"
    __table_args__ = (UniqueConstraint("app_id", "openid"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"))
    app_id: Mapped[str] = mapped_column(String(64))
    openid: Mapped[str] = mapped_column(String(128))
    unionid: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class AuthSession(Base):
    """登录会话。令牌只存 SHA-256；每次请求实时校验。"""

    __tablename__ = "auth_session"
    __table_args__ = (
        CheckConstraint("kind IN ('APP', 'ADMIN')", name="kind"),
        Index("ix_auth_session_user", "user_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"))
    kind: Mapped[str] = mapped_column(String(8))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class IdentityCode(Base):
    """顾客的动态身份码：60 秒有效，只用于识别身份。"""

    __tablename__ = "identity_code"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"))
    expires_at: Mapped[datetime]


class UserCredential(Base):
    """身份凭证（会员卡、NFC、二维码、Wallet Pass），只存哈希，可撤销补发（IAM-05）。"""

    __tablename__ = "user_credential"
    __table_args__ = (
        Index(
            "uq_user_credential_active_token",
            "token_hash",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        CheckConstraint("kind IN ('NFC', 'QR', 'CARD', 'WALLET_PASS')", name="kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"))
    kind: Mapped[str] = mapped_column(String(16))
    token_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default=ACTIVE)
    issued_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class Role(Base):
    """角色 = 一组权限点。预设 staff（店员）、manager（店长，拥有全部权限点）。"""

    __tablename__ = "role"
    __table_args__ = (UniqueConstraint("store_id", "code"), {"schema": SCHEMA})

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(32))
    name: Mapped[str] = mapped_column(String(32))
    is_preset: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default="1")


class RolePermission(Base):
    __tablename__ = "role_permission"
    __table_args__ = {"schema": SCHEMA}

    role_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.role.id", ondelete="CASCADE"), primary_key=True
    )
    permission_code: Mapped[str] = mapped_column(
        ForeignKey(f"{SCHEMA}.permission.code"), primary_key=True
    )


class Permission(Base):
    """权限点资料（ADR 0015）。编码与 app/core/permissions.py 一致，只能通过迁移新增。"""

    __tablename__ = "permission"
    __table_args__ = {"schema": SCHEMA}

    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(64))
    label_en: Mapped[str | None] = mapped_column(String(128))
    label_ja: Mapped[str | None] = mapped_column(String(128))
    group_name: Mapped[str] = mapped_column(String(32))
    group_en: Mapped[str | None] = mapped_column(String(64))
    group_ja: Mapped[str | None] = mapped_column(String(64))
    sort: Mapped[int] = mapped_column(server_default="0")
    staff_default: Mapped[bool] = mapped_column(server_default=text("false"))
    requires_reason: Mapped[bool] = mapped_column(server_default=text("false"))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default="1")


class Menu(Base):
    """后台菜单（ADR 0015）。只决定显示，不是安全边界。

    编号对应前端登记的页面组件，只能通过迁移新增。
    """

    __tablename__ = "menu"
    __table_args__ = (
        CheckConstraint("client IN ('ADMIN')", name="client"),
        CheckConstraint("placement IN ('SIDEBAR', 'TOPBAR')", name="placement"),
        UniqueConstraint("client", "path"),
        {"schema": SCHEMA},
    )

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    client: Mapped[str] = mapped_column(String(16))
    placement: Mapped[str] = mapped_column(String(16))
    path: Mapped[str] = mapped_column(String(64))
    open_new: Mapped[bool] = mapped_column(server_default=text("false"))
    title: Mapped[str] = mapped_column(String(32))
    title_en: Mapped[str | None] = mapped_column(String(64))
    title_ja: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str] = mapped_column(String(200))
    summary_en: Mapped[str | None] = mapped_column(String(300))
    summary_ja: Mapped[str | None] = mapped_column(String(300))
    icon: Mapped[str] = mapped_column(String(32))
    sort: Mapped[int] = mapped_column(server_default="0")
    visible: Mapped[bool] = mapped_column(server_default=text("true"))
    locked: Mapped[bool] = mapped_column(server_default=text("false"))
    version: Mapped[int] = mapped_column(server_default="1")


class MenuPermission(Base):
    """菜单所需权限点：有其中任一个就显示；没有记录表示所有员工可见。"""

    __tablename__ = "menu_permission"
    __table_args__ = {"schema": SCHEMA}

    menu_code: Mapped[str] = mapped_column(
        ForeignKey(f"{SCHEMA}.menu.code", ondelete="CASCADE"), primary_key=True
    )
    permission_code: Mapped[str] = mapped_column(
        ForeignKey(f"{SCHEMA}.permission.code"), primary_key=True
    )


class Staff(Base):
    """员工：门店内的用户 + 角色。店员本身也是用户，可以以顾客身份入桌。"""

    __tablename__ = "staff"
    __table_args__ = (
        UniqueConstraint("store_id", "user_id"),
        CheckConstraint("status IN ('ACTIVE', 'DISABLED')", name="status"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"))
    display_name: Mapped[str] = mapped_column(String(32))
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.role.id"))
    status: Mapped[str] = mapped_column(String(16), server_default=ACTIVE)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class StaffInvite(Base):
    """一次性员工邀请码（指定角色，限时有效）。"""

    __tablename__ = "staff_invite"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.role.id"))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    used_by_user_id: Mapped[uuid.UUID | None]
    used_at: Mapped[datetime | None]


class AdminPassword(Base):
    """后台账号密码（S11 spec §9.1）：目前只有内置管理员 admin。只存加盐 scrypt 哈希。"""

    __tablename__ = "admin_password"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.app_user.id"), unique=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    must_change: Mapped[bool] = mapped_column(server_default=text("true"))
    failed_count: Mapped[int] = mapped_column(server_default="0")
    locked_until: Mapped[datetime | None]
    updated_at: Mapped[datetime]


class AdminLoginTicket(Base):
    """后台扫码登录票据。

    两个密钥：qr（显示在二维码里，小程序扫码用）和 poll（只在后台浏览器里，用于轮询和领取令牌），
    看到二维码的人拿不到后台令牌。状态：PENDING → SCANNED → CONFIRMED → CLAIMED，或 REJECTED。
    """

    __tablename__ = "admin_login_ticket"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    qr_hash: Mapped[str] = mapped_column(String(64), unique=True)
    poll_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), server_default="PENDING")
    user_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
