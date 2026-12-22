"""GAM 设置（配置 gam.settings，S28d）：想玩清单、对局记录、顾客评分的数量和时间规则。

改动只影响之后的操作，已有的想玩、对局、评分都保留。
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.gam.schemas import GamSettings
from app.plt.service import audit, config

SETTINGS_KEY = "gam.settings"


async def get_settings(session: AsyncSession) -> GamSettings:
    value = await config.get(session, SETTINGS_KEY)
    return GamSettings.model_validate(value) if value else GamSettings()


async def put_settings(
    session: AsyncSession, data: GamSettings, *, actor: Principal
) -> GamSettings:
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
        action="gam.settings",
        target_type="config",
        target_id=SETTINGS_KEY,
        before=before.model_dump(mode="json"),
        after=data.model_dump(mode="json"),
    )
    return data
