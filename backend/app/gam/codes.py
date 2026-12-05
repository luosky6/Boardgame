"""业务编号（assets.md §1）：G0001 / G0001-E01 / G0001-V01 / G0001-V01-C001。

在同一父级下按顺序分配（当前最大值 + 1），也可以手工指定（必须符合格式、不能重复）。
分配前先拿门店级的事务锁，所有编号分配串行化；唯一约束兜底。
"""

import re
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.gam.models import Asset, GameEdition, GameTitle

BASE_RE = re.compile(r"^G(\d{4,})$")


def expansion_re(base_code: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(base_code)}-E(\d{{2,}})$")


def edition_re(title_code: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(title_code)}-V(\d{{2,}})$")


def copy_re(edition_code: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(edition_code)}-C(\d{{3,}})$")


def base_code(n: int) -> str:
    return f"G{n:04d}"


def expansion_code(base: str, n: int) -> str:
    return f"{base}-E{n:02d}"


def edition_code(title: str, n: int) -> str:
    return f"{title}-V{n:02d}"


def copy_code(edition: str, n: int) -> str:
    return f"{edition}-C{n:03d}"


async def lock(session: AsyncSession, store_id: uuid.UUID) -> None:
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"gam.code:{store_id}"},
    )


def max_number(codes: list[str], pattern: re.Pattern[str]) -> int:
    nums = [int(m.group(1)) for c in codes if (m := pattern.match(c))]
    return max(nums, default=0)


def check_format(code: str, pattern: re.Pattern[str], example: str) -> None:
    if not pattern.match(code):
        raise AppError("GAM_CODE_FORMAT", f"编号 {code} 格式不对，应形如 {example}")


async def title_codes(session: AsyncSession, store_id: uuid.UUID) -> list[str]:
    return list(await session.scalars(select(GameTitle.code).where(GameTitle.store_id == store_id)))


async def edition_codes(session: AsyncSession, title_id: uuid.UUID) -> list[str]:
    return list(
        await session.scalars(select(GameEdition.code).where(GameEdition.title_id == title_id))
    )


async def asset_codes_like(session: AsyncSession, store_id: uuid.UUID, prefix: str) -> list[str]:
    return list(
        await session.scalars(
            select(Asset.code).where(Asset.store_id == store_id, Asset.code.startswith(prefix))
        )
    )
