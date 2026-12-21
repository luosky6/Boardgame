"""门店、营业时间、营业日（STR-01）。"""

import base64
import binascii
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, NotFound
from app.core.store import current_store_id
from app.plt.service import audit
from app.str import domain
from app.str.models import Store
from app.str.schemas import LOGO_MAX_BYTES, LOGO_MIMES, StoreOut, StoreUpdate

DEFAULT_CUTOFF = time(6, 0)


async def _load(session: AsyncSession, store_id: uuid.UUID | None, *, lock: bool = False) -> Store:
    stmt = select(Store).where(Store.id == (store_id or current_store_id()))
    if lock:
        stmt = stmt.with_for_update()
    store = (await session.execute(stmt)).scalar_one_or_none()
    if store is None:
        raise NotFound("STR_STORE_NOT_FOUND", "门店不存在")
    return store


async def get_store(session: AsyncSession, store_id: uuid.UUID | None = None) -> StoreOut:
    return StoreOut.model_validate(await _load(session, store_id))


async def ensure_store(
    session: AsyncSession,
    *,
    store_id: uuid.UUID,
    code: str,
    name: str,
    business_hours: domain.WeeklyHours,
    cutoff: time = DEFAULT_CUTOFF,
) -> bool:
    """种子数据用：门店不存在时创建。返回是否新建。"""
    if (await session.get(Store, store_id)) is not None:
        return False
    session.add(
        Store(
            id=store_id,
            code=code,
            name=name,
            business_hours=business_hours.to_json(),
            business_day_cutoff=cutoff,
        )
    )
    await session.flush()
    return True


async def update_store(
    session: AsyncSession, data: StoreUpdate, *, actor: Principal, store_id: uuid.UUID | None = None
) -> StoreOut:
    store = await _load(session, store_id, lock=True)
    if store.version != data.version:
        raise Conflict("STR_VERSION_CONFLICT", "门店信息已被他人修改，请刷新后重试")
    before = StoreOut.model_validate(store).model_dump(mode="json")
    store.name = data.name
    store.address = data.address
    store.contact_phone = data.contact_phone
    store.business_hours = data.business_hours.to_json()
    store.business_day_cutoff = data.business_day_cutoff
    store.quote_hold_minutes = data.quote_hold_minutes
    store.version += 1
    store.updated_at = clock.now()
    await session.flush()
    after = StoreOut.model_validate(store)
    await audit.record(
        session,
        actor=actor,
        action="str.store.update",
        target_type="store",
        target_id=store.id,
        before=before,
        after=after.model_dump(mode="json"),
        store_id=store.id,
    )
    return after


async def business_day(
    session: AsyncSession, at: datetime | None = None, store_id: uuid.UUID | None = None
) -> date:
    """某一时刻所属的营业日（计费、统计都用它）。"""
    store = await _load(session, store_id)
    return domain.business_day(
        at or clock.now(), cutoff=store.business_day_cutoff, tz=store.timezone
    )


async def business_day_start(
    session: AsyncSession, at: datetime | None = None, store_id: uuid.UUID | None = None
) -> datetime:
    """某一时刻所属营业日的开始时刻（UTC）。SES 用它限制修正开始时间的下限。"""
    store = await _load(session, store_id)
    return domain.business_day_start(
        at or clock.now(), cutoff=store.business_day_cutoff, tz=store.timezone
    )


async def day_bounds(
    session: AsyncSession, first: date, last: date | None = None, store_id: uuid.UUID | None = None
) -> tuple[datetime, datetime]:
    """营业日 first ~ last（含）的时间窗 [开始, 结束)，UTC。报表、对账按它取数。"""
    store = await _load(session, store_id)
    zone = ZoneInfo(store.timezone)
    end_day = (last or first) + timedelta(days=1)
    return (
        datetime.combine(first, store.business_day_cutoff, zone).astimezone(UTC),
        datetime.combine(end_day, store.business_day_cutoff, zone).astimezone(UTC),
    )


async def day_resolver(
    session: AsyncSession, store_id: uuid.UUID | None = None
) -> Callable[[datetime], date]:
    """返回"时刻 → 营业日"的函数（只读一次门店配置），给批量统计用。"""
    store = await _load(session, store_id)
    cutoff, tz = store.business_day_cutoff, store.timezone
    return lambda at: domain.business_day(at, cutoff=cutoff, tz=tz)


async def business_hours_on(
    session: AsyncSession, day: date, store_id: uuid.UUID | None = None
) -> tuple[datetime, datetime] | None:
    """营业日的开门、打烊时刻（UTC）；不营业返回 None。"""
    store = await _load(session, store_id)
    hours = domain.WeeklyHours.model_validate(store.business_hours)
    return domain.business_hours_on(day, hours=hours, tz=store.timezone)


async def set_accent(
    session: AsyncSession,
    accent: str,
    *,
    actor: Principal,
    store_id: uuid.UUID | None = None,
) -> StoreOut:
    """全局强调色（S25）。和 logo 一样单独保存，不动门店信息的版本号。"""
    store = await _load(session, store_id, lock=True)
    before, store.accent = store.accent, accent
    store.updated_at = clock.now()
    await session.flush()
    if before != accent:
        await audit.record(
            session,
            actor=actor,
            action="str.store.accent",
            target_type="store",
            target_id=store.id,
            before={"accent": before},
            after={"accent": accent},
            store_id=store.id,
        )
    return StoreOut.model_validate(store)


# ---------- 店铺 logo ----------

_LOGO_MAGIC = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}


def _decode_logo(data_url: str) -> tuple[str, bytes]:
    """解析 data URL，校验类型（按文件头核对，不只看声明）和大小。"""
    head, sep, payload = data_url.partition(",")
    if not sep or not head.startswith("data:") or not head.endswith(";base64"):
        raise AppError("STR_LOGO_FORMAT", "图片格式不对，请重新选择")
    mime = head[5:-7].lower()
    if mime not in LOGO_MIMES:
        raise AppError("STR_LOGO_TYPE", "只支持 PNG、JPG、WebP 图片")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as e:
        raise AppError("STR_LOGO_FORMAT", "图片格式不对，请重新选择") from e
    if not raw or len(raw) > LOGO_MAX_BYTES:
        raise AppError("STR_LOGO_SIZE", "图片太大，请换一张小于 300KB 的图片")
    if not raw.startswith(_LOGO_MAGIC[mime]) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
        raise AppError("STR_LOGO_TYPE", "图片内容和类型不符，请重新选择")
    return mime, raw


async def set_logo(
    session: AsyncSession,
    data_url: str | None,
    *,
    actor: Principal,
    store_id: uuid.UUID | None = None,
) -> StoreOut:
    """上传或清除店铺 logo（data_url 为空 = 恢复默认占位标）。

    审计只记类型和大小，不记图片内容。
    """
    store = await _load(session, store_id, lock=True)
    before = {"logo_mime": store.logo_mime, "logo_bytes": len(store.logo_data or b"")}
    if data_url is None:
        store.logo_mime, store.logo_data = None, None
    else:
        store.logo_mime, store.logo_data = _decode_logo(data_url)
    store.logo_version += 1
    store.updated_at = clock.now()
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="str.store.logo",
        target_type="store",
        target_id=store.id,
        before=before,
        after={"logo_mime": store.logo_mime, "logo_bytes": len(store.logo_data or b"")},
        store_id=store.id,
    )
    return StoreOut.model_validate(store)


async def get_logo(
    session: AsyncSession, store_id: uuid.UUID | None = None
) -> tuple[str, bytes] | None:
    store = await _load(session, store_id)
    if not store.logo_mime or store.logo_data is None:
        return None
    return store.logo_mime, store.logo_data
