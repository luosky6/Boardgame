"""OPS 设置（配置 ops.settings，S8a spec §7）。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.ops.schemas import OpsSettings
from app.plt.service import audit, config

SETTINGS_KEY = "ops.settings"
SYSTEM = Principal(actor_type="SYSTEM", actor_id="ops")


async def get_settings(session: AsyncSession) -> OpsSettings:
    value = await config.get(session, SETTINGS_KEY)
    return OpsSettings.model_validate(value) if value else OpsSettings()


async def put_settings(
    session: AsyncSession, data: OpsSettings, *, actor: Principal
) -> OpsSettings:
    before = await get_settings(session)
    await config.publish(
        session,
        SETTINGS_KEY,
        data.model_dump(mode="json"),
        effective_from=clock.now(),
        store_id=current_store_id(),
    )
    await audit.record(
        session,
        actor=actor,
        action="ops.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data


async def ensure_default_settings(session: AsyncSession) -> bool:
    return await config.ensure_default(
        session,
        SETTINGS_KEY,
        OpsSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )
