"""审计与配置版本。"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.store import current_store_id, store_id_for_code
from app.plt.models import AuditLog
from app.plt.service import audit, config

T0 = datetime(2026, 12, 1, tzinfo=UTC)
ACTOR = Principal(actor_type="STAFF", actor_id="s1")


async def test_audit_record_redacts_personal_fields():
    async with UnitOfWork() as s:
        await audit.record(
            s,
            actor=ACTOR,
            action="seat.remove",
            target_type="seat",
            target_id="x",
            reason="误入",
            before={"phone": "13812345678", "status": "ACTIVE"},
        )
    async with UnitOfWork() as s:
        row = (await s.execute(select(AuditLog))).scalar_one()
    assert row.before == {"phone": "***", "status": "ACTIVE"}
    assert row.store_id == current_store_id()
    assert row.reason == "误入"


async def test_config_versions_by_time_and_store():
    async with UnitOfWork() as s:
        await config.publish(s, "quote.hold_minutes", {"v": 5}, effective_from=T0)
        await config.publish(
            s, "quote.hold_minutes", {"v": 10}, effective_from=T0 + timedelta(days=10)
        )
        await config.publish(
            s,
            "quote.hold_minutes",
            {"v": 7},
            effective_from=T0 + timedelta(days=5),
            store_id=current_store_id(),
        )
    async with UnitOfWork() as s:
        # 只有全局 v1 生效
        assert await config.get(s, "quote.hold_minutes", at=T0 + timedelta(days=1)) == {"v": 5}
        # 门店配置优先于全局默认，即使全局有更新的版本
        assert await config.get(s, "quote.hold_minutes", at=T0 + timedelta(days=20)) == {"v": 7}
        # 另一个门店只能看到全局配置
        other = store_id_for_code("S999")
        got = await config.get(s, "quote.hold_minutes", at=T0 + timedelta(days=20), store_id=other)
        assert got == {"v": 10}
        assert await config.get(s, "quote.hold_minutes", at=T0 - timedelta(days=1)) is None
        assert await config.get(s, "no.such.key") is None
