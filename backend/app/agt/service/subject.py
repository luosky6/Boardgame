"""使用者是谁：身份类别和账本用的键（store-assistant §2）。

账本和运行记录里只存键的哈希，不存用户编号或访客编号原值。
"""

import hashlib
import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import MANAGER, SEATED, STAFF, VISITOR
from app.core.auth import Principal
from app.ses import service as ses

ROLE_MANAGER = "manager"  # IAM 的预设店长角色


@dataclass(frozen=True)
class Subject:
    kind: str
    key: str  # 哈希
    user_id: uuid.UUID | None
    principal: Principal | None

    @property
    def customer(self) -> bool:
        return self.kind in (VISITOR, SEATED)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()[:40]


async def kind_of(session: AsyncSession, principal: Principal | None) -> str:
    if principal is None:
        return VISITOR
    if principal.role_code == ROLE_MANAGER:
        return MANAGER
    if principal.is_staff:
        return STAFF
    if principal.user_id is None:
        return VISITOR
    seat = await ses.get_active_seat(session, principal.user_id)
    return SEATED if seat is not None else VISITOR


async def subject_of(
    session: AsyncSession, principal: Principal | None, *, network: str = "", visitor: str = ""
) -> Subject:
    kind = await kind_of(session, principal)
    if principal is not None and principal.user_id is not None:
        return Subject(kind, _hash(f"u:{principal.user_id}"), principal.user_id, principal)
    if principal is not None and principal.staff_id is not None:
        return Subject(kind, _hash(f"s:{principal.staff_id}"), None, principal)
    return Subject(kind, _hash(f"v:{network}:{visitor}"), None, principal)
