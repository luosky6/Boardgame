"""TXN 设置（配置 txn.settings，S23）：单项数量上限、报表最长日期范围、线上支付超时。"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.store import current_store_id
from app.plt.service import audit, config
from app.txn.schemas import TxnSettings

SETTINGS_KEY = "txn.settings"


async def get_settings(session: AsyncSession) -> TxnSettings:
    value = await config.get(session, SETTINGS_KEY)
    return TxnSettings.model_validate(value) if value else TxnSettings()


async def put_settings(
    session: AsyncSession, data: TxnSettings, *, actor: Principal
) -> TxnSettings:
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
        action="txn.settings",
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
        TxnSettings().model_dump(mode="json"),
        effective_from=datetime(2000, 1, 1, tzinfo=UTC),
    )


async def report_max_days(session: AsyncSession) -> int:
    """营业报表、总览的最长日期范围（天）。dat 模块通过这里取值。"""
    return (await get_settings(session)).report_max_days
