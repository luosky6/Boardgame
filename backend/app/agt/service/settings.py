"""配置 agt.settings（store-assistant.md §6）。"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.schemas import AgtSettings
from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.plt.service import audit, config

SETTINGS_KEY = "agt.settings"


async def get_settings(session: AsyncSession) -> AgtSettings:
    value = await config.get(session, SETTINGS_KEY)
    return AgtSettings.model_validate(value) if value else AgtSettings()


async def put_settings(
    session: AsyncSession, data: AgtSettings, *, actor: Principal
) -> AgtSettings:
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
        action="agt.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data
