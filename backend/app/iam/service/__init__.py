"""IAM 对外公开的接口。其他模块只能从这里导入（docs/architecture/modules.md）。"""

from app.iam.service import admin_login
from app.iam.service.auth import login_wechat, logout, resolve_token, revoke_sessions
from app.iam.service.profile import (
    DeletionCheck,
    delete_account,
    find_user_by_code,
    get_me,
    get_user_brief,
    identify_by_code,
    issue_identity_code,
    purge_expired_codes,
    register_deletion_check,
    set_phone,
    update_me,
)
from app.iam.service.staff import (
    accept_invite,
    add_staff_by_code,
    create_invite,
    create_role,
    ensure_preset_roles,
    list_roles,
    list_staff,
    update_role,
    update_staff,
)

__all__ = [
    "DeletionCheck",
    "accept_invite",
    "add_staff_by_code",
    "admin_login",
    "create_invite",
    "create_role",
    "delete_account",
    "ensure_preset_roles",
    "find_user_by_code",
    "get_me",
    "get_user_brief",
    "identify_by_code",
    "issue_identity_code",
    "list_roles",
    "list_staff",
    "login_wechat",
    "logout",
    "purge_expired_codes",
    "register_deletion_check",
    "resolve_token",
    "revoke_sessions",
    "set_phone",
    "update_me",
    "update_role",
    "update_staff",
]
