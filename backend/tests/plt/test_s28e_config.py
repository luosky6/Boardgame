"""S28e 设置同时保存（AC-02、AC-03）。"""

import asyncio
import uuid
from typing import Any

import httpx
from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import ConfigVersion
from app.plt.service.config import BASE_HEADER
from app.txn.service.settings import SETTINGS_KEY, get_settings
from tests.plt.helpers import client
from tests.txn.helpers import MANAGER

URL = "/api/v1/txn/settings"


async def _put(c: httpx.AsyncClient, body: dict[str, Any], base: str | None) -> httpx.Response:
    headers = {"Idempotency-Key": uuid.uuid4().hex}
    if base is not None:
        headers[BASE_HEADER] = base
    return await c.put(URL, json=body, headers=headers)


async def test_second_save_is_refused():
    """AC-02：甲乙都读了，甲先保存 → 乙 409，甲的内容不变；重读后可以保存；连续保存也可以。"""
    async with client(MANAGER) as c:
        r = await c.get(URL)
        body, base = r.json(), r.headers[BASE_HEADER]
        a = await _put(c, {**body, "cart_qty_max": 20}, base)
        assert a.status_code == 200
        b = await _put(c, {**body, "report_max_days": 30}, base)
        assert (b.status_code, b.json()["code"]) == (409, "PLT_CONFIG_CHANGED")
        assert BASE_HEADER not in b.headers
        async with UnitOfWork() as s:
            now = await get_settings(s)
        assert (now.cart_qty_max, now.report_max_days) == (20, body["report_max_days"])

        r = await c.get(URL)
        assert r.headers[BASE_HEADER] == a.headers[BASE_HEADER]
        b = await _put(c, {**r.json(), "report_max_days": 30}, r.headers[BASE_HEADER])
        assert b.status_code == 200
        # 同一个人不重新读取、接着再改：用保存时返回的版本
        again = await _put(c, {**b.json(), "report_max_days": 31}, b.headers[BASE_HEADER])
        assert again.status_code == 200
        # 工作台卡片带空值，看不懂的头：都当作没带
        for base in ("", "???"):
            assert (await _put(c, again.json(), base)).status_code == 200


async def test_same_moment_with_versions_only_one_wins():
    """AC-02：带同一个版本同时保存，只有一个成功。"""
    async with client(MANAGER) as c:
        r = await c.get(URL)
        res = await asyncio.gather(
            *(
                _put(c, {**r.json(), "cart_qty_max": n}, r.headers[BASE_HEADER])
                for n in range(10, 14)
            )
        )
    assert sorted(x.status_code for x in res) == [200, 409, 409, 409]


async def test_concurrent_saves_without_version():
    """AC-03：不带版本同时保存 → 排队，都成功，版本号连续。"""
    async with client(MANAGER) as c:
        body = (await c.get(URL)).json()
        res = await asyncio.gather(
            *(_put(c, {**body, "cart_qty_max": n}, None) for n in range(10, 18))
        )
    assert [x.status_code for x in res] == [200] * 8
    async with UnitOfWork() as s:
        nos = list(
            await s.scalars(
                select(ConfigVersion.version_no)
                .where(ConfigVersion.key == SETTINGS_KEY, ConfigVersion.store_id.is_not(None))
                .order_by(ConfigVersion.version_no)
            )
        )
    assert nos == list(range(1, 9))
