"""想玩清单（S10b-AC-03、04）。"""

from datetime import timedelta

from app.core import clock
from app.core.config import Settings
from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 USER_DELETED
from app.gam import service
from app.gam.models import Wishlist
from app.gam.schemas import CopyStatusIn
from app.gam.service import wishlist
from app.plt.dispatcher import Dispatcher
from app.plt.service import events
from app.plt.service.notify import mock_sent
from tests.gam.helpers import CLERK, make_copy, make_world, title_in
from tests.iam.helpers import SYSTEM, login, principal
from tests.plt.helpers import client, count
from tests.ses.helpers import T0

BASE = "/api/v1/gam/me/wishlist"


async def _set_status(copy_id, status: str) -> None:  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        c = await service.get_copy(s, copy_id)
        await service.change_status(
            s, copy_id, CopyStatusIn(status=status, version=c.version), actor=CLERK
        )


async def _remind() -> int:
    async with UnitOfWork() as s:
        return await wishlist.remind(s)


def _sent() -> list[tuple[str, ...]]:
    return [(x.data["title_name"],) for x in mock_sent() if x.template == "WISHLIST_AVAILABLE"]


async def test_add_remove_list():
    """AC-03：加入、移除幂等；作品详情 in_wishlist；只看自己的；最多 50 款。"""
    w = await make_world()
    title, _, _ = await make_copy(w, "卡坦岛")
    a, b = await login("a"), await login("b")
    pa, pb = await principal(a.token), await principal(b.token)
    async with client(pa) as c:
        assert (await c.put(f"{BASE}/{title.id}")).status_code == 204
        assert (await c.put(f"{BASE}/{title.id}")).status_code == 204  # 幂等
        items = (await c.get(BASE)).json()
        assert [(i["name"], i["available"]) for i in items] == [("卡坦岛", 1)]
        assert (await c.get(f"/api/v1/gam/titles/{title.id}")).json()["in_wishlist"] is True
    async with client(pb) as c:
        assert (await c.get(BASE)).json() == []
        assert (await c.get(f"/api/v1/gam/titles/{title.id}")).json()["in_wishlist"] is False
    async with client(None) as c:
        assert (await c.get(f"/api/v1/gam/titles/{title.id}")).json()["in_wishlist"] is False
        assert (await c.get(BASE)).status_code == 401
    async with client(pa) as c:
        assert (await c.delete(f"{BASE}/{title.id}")).status_code == 204
        assert (await c.delete(f"{BASE}/{title.id}")).status_code == 204
        assert (await c.get(BASE)).json() == []
    # 上限
    async with UnitOfWork() as s:
        for i in range(wishlist.MAX_ITEMS):
            t = await service.create_title(s, title_in(f"作品{i}"), actor=CLERK)
            await wishlist.add(s, pa.user_id, t.id)  # type: ignore[union-attr, arg-type]
    async with client(pa) as c:
        r = await c.put(f"{BASE}/{title.id}")
        assert r.status_code == 400 and r.json()["code"] == "GAM_WISHLIST_FULL"


async def test_remind_cycle():
    """AC-04：没货 → 有货提醒一次；一直有货不重复；
    没货再有货（24 小时内不提醒，之后提醒）；加入时有货不提醒。"""
    clock.set_clock(clock.FrozenClock(T0))
    w = await make_world()
    title, _, copy = await make_copy(w, "卡坦岛")
    other, _, _ = await make_copy(w, "璀璨宝石")
    a = await login("a")
    pa = await principal(a.token)
    await _set_status(copy.id, "INSPECTION")  # 卡坦岛没货
    async with UnitOfWork() as s:
        await wishlist.add(s, pa.user_id, title.id)  # type: ignore[union-attr, arg-type]
        await wishlist.add(s, pa.user_id, other.id)  # type: ignore[union-attr, arg-type]  # 加入时有货
    before = len(_sent())
    assert await _remind() == 0
    await _set_status(copy.id, "ON_SHELF")
    assert await _remind() == 1
    assert _sent()[before:] == [("卡坦岛",)]
    assert await _remind() == 0  # 一直有货不重复
    await _set_status(copy.id, "INSPECTION")
    assert await _remind() == 0
    await _set_status(copy.id, "ON_SHELF")
    clock.set_clock(clock.FrozenClock(T0 + timedelta(hours=2)))
    assert await _remind() == 0  # 距上次不足 24 小时
    clock.set_clock(clock.FrozenClock(T0 + timedelta(hours=25)))
    assert await _remind() == 1
    assert len(_sent()) == before + 2


async def test_deleted_on_user_deleted():
    w = await make_world()
    title, _, _ = await make_copy(w)
    a = await login("a")
    pa = await principal(a.token)
    async with UnitOfWork() as s:
        await wishlist.add(s, pa.user_id, title.id)  # type: ignore[union-attr, arg-type]
        await events.publish(s, "USER_DELETED", {"user_id": str(pa.user_id)}, actor=SYSTEM)  # type: ignore[union-attr]
    await Dispatcher(Settings()).drain()
    assert await count(Wishlist) == 0
