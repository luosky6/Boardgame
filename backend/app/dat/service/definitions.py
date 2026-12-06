"""指标字典（DAT-04，S9a spec §3）：代码常量 → 数据库，只补缺失的 (code, version)。"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.ids import new_id
from app.dat.metrics import METRICS
from app.dat.models import MetricDefinition
from app.dat.schemas import MetricDef


async def ensure_definitions(session: AsyncSession) -> int:
    """返回新增的行数；已有的 (code, version) 不改。"""
    now = clock.now()
    added = 0
    for m in METRICS:
        res = await session.execute(
            insert(MetricDefinition)
            .values(
                id=new_id(),
                code=m.code,
                version=m.version,
                name=m.name,
                category=m.category,
                unit=m.unit,
                definition=m.definition,
                sources=list(m.sources),
                effective_from=m.effective_from,
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_metric_definition_version")
            .returning(MetricDefinition.id)
        )
        added += 1 if res.first() else 0
    return added


async def list_definitions(session: AsyncSession) -> list[MetricDef]:
    rows = list(
        await session.scalars(
            select(MetricDefinition).order_by(MetricDefinition.code, MetricDefinition.version)
        )
    )
    latest: dict[str, int] = {}
    for r in rows:
        latest[r.code] = max(latest.get(r.code, 0), r.version)
    return [
        MetricDef(
            code=r.code,
            version=r.version,
            name=r.name,
            category=r.category,
            unit=r.unit,
            definition=r.definition,
            sources=list(r.sources),
            effective_from=r.effective_from,
            current=latest[r.code] == r.version,
        )
        for r in rows
    ]
