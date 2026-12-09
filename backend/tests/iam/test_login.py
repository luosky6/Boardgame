"""S2-AC-01：首次登录建号、并发安全；会话与登出。"""

import asyncio

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.iam import service
from app.iam.models import AppUser, WechatIdentity
from app.plt.models import Outbox
from tests.iam.helpers import login, principal
from tests.plt.helpers import count


async def test_concurrent_first_login_creates_one_account():
    results = await asyncio.gather(*(login("alice") for _ in range(5)))
    assert {r.user.id for r in results} == {results[0].user.id}
    assert await count(AppUser) == 1
    assert await count(WechatIdentity) == 1
    assert results[0].user.code.startswith("U") and len(results[0].user.code) == 7
    async with UnitOfWork() as s:
        events = (
            await s.scalars(select(Outbox).where(Outbox.event_type == "USER_REGISTERED"))
        ).all()
    assert len(events) == 1
    # 事件里没有个人资料
    # referrer_id：S18 邀请人
    assert set(events[0].payload) == {"user_id", "channel", "referrer_id"}
    assert events[0].payload["channel"] is None


async def test_different_wechat_users_get_different_codes():
    a, b = await login("a"), await login("b")
    assert a.user.code != b.user.code
    assert a.staff is None


async def test_token_resolves_and_logout_revokes():
    who = await login("carol")
    p = await principal(who.token)
    assert p is not None and p.user_id == who.user.id and not p.is_staff
    async with UnitOfWork() as s:
        await service.logout(s, p)
    assert await principal(who.token) is None
    assert await principal("not-a-token") is None


async def test_disabled_user_cannot_login():
    who = await login("dave")
    async with UnitOfWork() as s:
        user = await s.get(AppUser, who.user.id)
        user.status = "DISABLED"
    assert await principal(who.token) is None
    import pytest

    from app.core.errors import Forbidden

    with pytest.raises(Forbidden):
        await login("dave")
