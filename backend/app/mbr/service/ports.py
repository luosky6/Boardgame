"""MBR 画像、积分和徽章需要的外部接口（S50）。

TXN 依赖会员权益，SES 和 GAM 又依赖 TXN。由应用装配三个公开 service，
这里仅声明会用到的字段与方法。所有调用沿用传入的事务，尤其是积分兑换发券。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal


class PointsBasis(Protocol):
    @property
    def paid_fen(self) -> int: ...

    @property
    def weights(self) -> Mapping[UUID, int]: ...


class Transactions(Protocol):
    async def points_basis(self, session: AsyncSession, order_id: UUID) -> PointsBasis | None: ...

    async def spend_by_user(self, session: AsyncSession, since: datetime) -> dict[UUID, int]: ...

    async def has_outstanding_debt(self, session: AsyncSession, user_id: UUID) -> bool: ...

    async def product_names(self, session: AsyncSession, ids: list[UUID]) -> dict[UUID, str]: ...

    async def coupon_template_exists(self, session: AsyncSession, template_id: UUID) -> bool: ...

    async def coupon_template_names(
        self, session: AsyncSession, ids: list[UUID]
    ) -> dict[UUID, str]: ...

    async def issue_coupon_system(
        self,
        session: AsyncSession,
        template_id: UUID,
        user_id: UUID,
        reason: str,
        *,
        actor: Principal,
    ) -> UUID: ...


class VisitSummary(Protocol):
    @property
    def first_day(self) -> date: ...

    @property
    def last_day(self) -> date: ...

    @property
    def days_in_window(self) -> int: ...


class Seat(Protocol):
    @property
    def business_day(self) -> date: ...


class Sessions(Protocol):
    async def visit_summary(
        self, session: AsyncSession, window_start: date
    ) -> Mapping[UUID, VisitSummary]: ...

    async def user_seats(self, session: AsyncSession, user_id: UUID) -> Sequence[Seat]: ...


class TitleProfile(Protocol):
    @property
    def mechanics(self) -> tuple[str, ...]: ...


class Games(Protocol):
    async def played_titles(self, session: AsyncSession, user_id: UUID) -> set[UUID]: ...

    async def title_profiles(
        self, session: AsyncSession, title_ids: list[UUID]
    ) -> Mapping[UUID, TitleProfile]: ...

    async def rated_count(self, session: AsyncSession, user_id: UUID) -> int: ...


@dataclass(frozen=True)
class MemberServices:
    txn: Transactions
    ses: Sessions
    gam: Games


_services: MemberServices | None = None


def register_services(*, txn: Transactions, ses: Sessions, gam: Games) -> None:
    global _services
    _services = MemberServices(txn, ses, gam)


def services() -> MemberServices:
    if _services is None:
        raise RuntimeError(
            "会员服务未装配，请先调用 app.member_services.register_member_services()"
        )
    return _services
