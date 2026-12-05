"""S2-AC-13：后台扫码登录票据。"""

from datetime import timedelta

import pytest

from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.iam.service import admin_login
from tests.iam.helpers import make_staff, principal


async def _ticket():
    async with UnitOfWork() as s:
        return await admin_login.create_ticket(s)


async def _poll(t):
    async with UnitOfWork() as s:
        return await admin_login.poll(s, t.ticket_id, t.poll_secret)


async def test_scan_then_confirm_logs_in_once():
    _, staff = await make_staff("s1")
    t = await _ticket()
    async with UnitOfWork() as s:
        assert (await admin_login.scan(s, t.qr_text, principal=staff)).status == "SCANNED"
    assert (await _poll(t)).status == "SCANNED"  # 只扫码不确认，不能登录
    async with UnitOfWork() as s:
        await admin_login.decide(s, t.qr_text, confirm=True, principal=staff)
    first = await _poll(t)
    assert first.status == "CLAIMED" and first.login is not None
    admin = await principal(first.login.token)
    assert admin is not None and admin.session_kind == "ADMIN" and admin.is_staff
    again = await _poll(t)
    assert again.status == "CLAIMED" and again.login is None  # 令牌只能领取一次


async def test_reject_and_expire():
    _, staff = await make_staff("s1")
    t = await _ticket()
    async with UnitOfWork() as s:
        await admin_login.scan(s, t.qr_text, principal=staff)
        await admin_login.decide(s, t.qr_text, confirm=False, principal=staff)
    assert (await _poll(t)).status == "REJECTED"

    t2 = await _ticket()
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(minutes=3)))
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await admin_login.scan(s, t2.qr_text, principal=staff)
    assert exc.value.code == "IAM_LOGIN_QR_EXPIRED"
    assert (await _poll(t2)).status == "EXPIRED"


async def test_other_user_cannot_confirm_and_wrong_secret():
    _, a = await make_staff("a")
    _, b = await make_staff("b")
    t = await _ticket()
    async with UnitOfWork() as s:
        await admin_login.scan(s, t.qr_text, principal=a)
    with pytest.raises(AppError):
        async with UnitOfWork() as s:
            await admin_login.decide(s, t.qr_text, confirm=True, principal=b)
    from app.core.errors import NotFound

    with pytest.raises(NotFound):
        async with UnitOfWork() as s:
            await admin_login.poll(s, t.ticket_id, "wrong")
