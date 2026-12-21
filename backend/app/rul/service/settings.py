"""配置 rul.settings（rules-assistant.md §6）。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.plt.service import audit, config
from app.rul.schemas import RulSettings

SETTINGS_KEY = "rul.settings"


async def get_settings(session: AsyncSession) -> RulSettings:
    value = await config.get(session, SETTINGS_KEY)
    return RulSettings.model_validate(value) if value else RulSettings()


async def put_settings(
    session: AsyncSession, data: RulSettings, *, actor: Principal
) -> RulSettings:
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
        action="rul.settings",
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
        RulSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )
