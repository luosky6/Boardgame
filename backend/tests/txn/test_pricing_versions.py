"""S40 价格版本停用后仍能正确衔接：S40-AC-01~06。"""

import asyncio
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update

from app.agt.service import tools, wbtools
from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.core.store import current_store_id
from app.txn.models import PricingVersion, SalesOrder
from app.txn.schemas import PricingVersionIn, PricingVersionOut, PublishIn
from app.txn.service import pricing
from tests.mbr.helpers import quote
from tests.ses.helpers import T0
from tests.txn.helpers import HOURLY, MANAGER, config, item, setup_pricing

pytestmark = pytest.mark.asyncio
H = timedelta(hours=1)


async def draft(name: str) -> PricingVersionOut:
    async with UnitOfWork() as s:
        [base] = [v for v in await pricing.list_versions(s) if v.version_no == 1]
        [tid] = base.config.rates["HOLIDAY"]
        cfg = config(tid)
        for r in cfg.rates["HOLIDAY"].values():
            r.hourly_fen = HOURLY * 2
        return await pricing.create_version(
            s, PricingVersionIn(name=name, config=cfg), actor=MANAGER
        )


async def publish(name: str, at: datetime) -> uuid.UUID:
    v = await draft(name)
    async with UnitOfWork() as s:
        data = PublishIn(effective_from=at, version=v.version)
        return (await pricing.publish_version(s, v.id, data, actor=MANAGER)).id


async def retire(vid: uuid.UUID) -> None:
    async with UnitOfWork() as s:
        await pricing.retire_version(s, vid, actor=MANAGER)


async def names(*hours: float) -> list[str | None]:
    """T0 之后各个时刻适用的价格版本名。"""
    async with UnitOfWork() as s:
        by_id = {v.id: v.name for v in await pricing.list_versions(s)}
        found = [await pricing.version_at(s, T0 + h * H) for h in hours]
    return [by_id[f[0]] if f else None for f in found]


async def ranges() -> dict[str, tuple[str, datetime | None, datetime | None]]:
    async with UnitOfWork() as s:
        rows = await pricing.list_versions(s)
    return {v.name: (v.status, v.effective_from, v.effective_to) for v in rows}


async def test_retired_future_price_is_never_used():
    """AC-01、02：停用还没生效的新价后一直用旧价；再发布替代价，到点切换，边界准确。"""
    await setup_pricing()
    b = await publish("新价", T0 + H)
    assert await names(0, 1, 2) == ["测试价格", "新价", "新价"]
    await retire(b)
    assert await names(0, 0.99, 1, 2) == ["测试价格"] * 4
    assert (await ranges())["测试价格"][2] is None
    await publish("替代价", T0 + 3 * H)
    assert await names(1, 2.99, 3, 5) == ["测试价格", "测试价格", "替代价", "替代价"]
    assert (await ranges())["测试价格"][2] == T0 + 3 * H


async def test_retire_middle_then_last():
    """AC-03：连续停用，不管先停哪一个，前一版都接到下一个还有效的版本。"""
    await setup_pricing()
    b = await publish("B", T0 + H)
    c = await publish("C", T0 + 2 * H)
    await publish("D", T0 + 3 * H)
    await retire(b)
    assert await names(0, 1, 2, 3) == ["测试价格", "测试价格", "C", "D"]
    assert (await ranges())["测试价格"][2] == T0 + 2 * H
    await retire(c)
    assert await names(1, 2, 3) == ["测试价格", "测试价格", "D"]
    assert (await ranges())["测试价格"][2] == T0 + 3 * H


async def test_old_data_with_gap_heals():
    """AC-04：修复前留下的断档和重叠，不改数据也能算对，页面显示的截止时间也对。"""
    await setup_pricing()
    b = await publish("B", T0 + H)
    async with UnitOfWork() as s:  # 旧代码只改状态，不接回前一版
        await s.execute(
            update(PricingVersion).where(PricingVersion.id == b).values(status="RETIRED")
        )
    assert await names(0, 2) == ["测试价格", "测试价格"]
    assert (await ranges())["测试价格"][2] is None
    await publish("C", T0 + 3 * H)
    assert await names(2, 5) == ["测试价格", "C"]


async def test_quote_uses_old_price_and_history_kept():
    """AC-01、05：停用后开始计时的玩家按旧价报价；已有订单的金额和价格快照不变。"""
    t = await setup_pricing()
    old = await quote(item(t.ids["T001"], 60))
    b = await publish("新价", T0 + H)
    await retire(b)
    clock.set_clock(clock.FrozenClock(T0 + 3 * H))
    now = await quote(item(t.ids["T002"], 60))
    assert now.total_fen == HOURLY
    async with UnitOfWork() as s:
        rows = {o.id: o for o in await s.scalars(select(SalesOrder))}
    assert rows[old.id].total_fen == old.total_fen
    assert rows[old.id].pricing_version_ids == rows[now.id].pricing_version_ids


async def test_in_effect_and_draft_cannot_be_retired():
    """AC-06：已生效的不能停用；到了生效时刻也不能；草稿给出明确提示。"""
    await setup_pricing()
    b = await publish("新价", T0 + H)
    clock.set_clock(clock.FrozenClock(T0 + H))
    with pytest.raises(AppError) as e:
        await retire(b)
    assert e.value.code == "TXN_PRICING_IN_EFFECT"
    with pytest.raises(AppError) as e:
        await retire((await draft("草稿")).id)
    assert e.value.code == "TXN_PRICING_DRAFT"


async def test_concurrent_publish_and_retire():
    """AC-05：发布和停用同时进行，后到的等前一个提交，结果仍首尾相接。"""
    await setup_pricing()
    b = await publish("B", T0 + H)
    c = await draft("C")
    async with UnitOfWork() as s:
        await pricing.publish_version(
            s, c.id, PublishIn(effective_from=T0 + 2 * H, version=c.version), actor=MANAGER
        )
        task = asyncio.create_task(retire(b))
        done, _ = await asyncio.wait({task}, timeout=0.4)
        assert not done
    await task
    assert await names(1, 2) == ["测试价格", "C"]
    assert (await ranges())["测试价格"][2] == T0 + 2 * H


async def test_retire_checks_effective_time_after_waiting():
    """AC-05：停用先排队，等到顺序时已经过了生效时刻，就不能再停用。"""
    await setup_pricing()
    b = await publish("B", T0 + H)
    async with UnitOfWork() as s:
        await pricing._lock_versions(s, current_store_id())
        task = asyncio.create_task(retire(b))
        done, _ = await asyncio.wait({task}, timeout=0.4)
        assert not done
        clock.set_clock(clock.FrozenClock(T0 + H))
    with pytest.raises(AppError) as e:
        await task
    assert e.value.code == "TXN_PRICING_IN_EFFECT"
    assert await names(1) == ["B"]


async def test_assistant_reads_current_price_with_many_drafts():
    """T03：排好了下一版、草稿又很多时，助手仍能读到现行和未来的价格。"""
    await setup_pricing()
    await publish("下一版", T0 + H)
    for i in range(7):
        await draft(f"草稿{i}")
    out = await wbtools._read_pricing(None, tools.NoArgs())  # type: ignore[arg-type]
    rows = {v["name"]: v["status"] for v in out.for_model["versions"]}
    assert rows["测试价格"] == "现行" and rows["下一版"] == "PUBLISHED" and len(rows) == 6
