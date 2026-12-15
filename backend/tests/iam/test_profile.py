"""S2-AC-02、09、11：注销与再登录、动态身份码、手机号不外泄。"""

import json
import logging
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.iam import service
from app.iam.models import AppUser, WechatIdentity
from app.iam.schemas import MeUpdate
from app.plt.models import AuditLog, Outbox
from tests.iam.helpers import login, make_staff, principal
from tests.plt.helpers import client

PHONE = "13812345678"


async def _with_phone(name: str):
    who = await login(name)
    p = await principal(who.token)
    async with UnitOfWork() as s:
        me = await service.set_phone(s, f"mock-phone:{PHONE}", principal=p)
    return who, p, me


async def test_phone_encrypted_and_masked_everywhere(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.DEBUG)
    who, p, me = await _with_phone("pat")
    assert me.phone_masked == "138****5678"
    async with UnitOfWork() as s:
        user = await s.get(AppUser, who.user.id)
        audits = (await s.scalars(select(AuditLog))).all()
        events = (await s.scalars(select(Outbox))).all()
    assert user.phone_enc and PHONE not in user.phone_enc
    dumped = json.dumps(
        [a.after for a in audits] + [e.payload for e in events] + [e.envelope for e in events],
        default=str,
    )
    assert PHONE not in dumped
    assert PHONE not in caplog.text
    _, staff = await make_staff("s1")
    async with UnitOfWork() as s:
        brief = await service.find_user_by_code(s, who.user.code)
    assert brief.phone_masked == "138****5678"
    assert not hasattr(brief, "phone_enc")


async def test_profile_update_and_version():
    who = await login("q")
    p = await principal(who.token)
    async with UnitOfWork() as s:
        me = await service.update_me(
            s,
            MeUpdate(nickname="小王", show_in_companions=True, version=who.user.version),
            principal=p,
        )
    assert me.nickname == "小王" and me.show_in_companions


async def test_identity_code_expires():
    who, customer, _ = await _with_phone("c")
    async with UnitOfWork() as s:
        code = await service.issue_identity_code(s, principal=customer)
    # 码里不带用户编号（随机部分可能碰巧含 "U0"，所以按本人编号判断）
    assert code.text.startswith("bg:id:") and who.user.code not in code.text
    async with UnitOfWork() as s:
        assert (await service.identify_by_code(s, code.text)).id == customer.user_id
    clock.set_clock(clock.FrozenClock(clock.now() + timedelta(seconds=61)))
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.identify_by_code(s, code.text)
    assert exc.value.code == "IAM_IDENTITY_CODE_EXPIRED"


async def test_deletion_anonymizes_and_relogin_creates_new_account():
    who, p, _ = await _with_phone("del")
    async with UnitOfWork() as s:
        assert await service.delete_account(s, principal=p) == []
    async with UnitOfWork() as s:
        old = await s.get(AppUser, who.user.id)
        identities = (await s.scalars(select(WechatIdentity))).all()
        log = (
            await s.execute(select(AuditLog).where(AuditLog.action == "iam.user.delete"))
        ).scalar_one()
    assert old.status == "DELETED" and old.nickname is None and old.phone_enc is None
    assert old.phone_masked is None and identities == []
    assert log.before is None and log.after is None  # 审计不记录被删除的内容
    assert await principal(who.token) is None  # 会话已撤销
    again = await login("del")
    assert again.user.id != who.user.id and again.user.code != who.user.code


async def test_deletion_blocked_by_checks_and_staff():
    _, staff = await make_staff("s1")
    async with UnitOfWork() as s:
        reasons = await service.delete_account(s, principal=staff)
    assert any("员工" in r for r in reasons)
    # 原文不变，同时带说明码（S22：前端按码翻译）
    assert reasons == ["你还是门店员工，请先让店长解除员工身份"]
    assert reasons[0].code == "IAM_STAFF_ACTIVE"  # type: ignore[attr-defined]

    who = await login("debt")
    p = await principal(who.token)

    async def has_debt(_s, _uid):
        return "还有未结清的欠款"

    service.register_deletion_check(has_debt)
    try:
        async with UnitOfWork() as s:
            assert await service.delete_account(s, principal=p) == ["还有未结清的欠款"]
        # 接口：原文 reasons 不变，reason_items 按下标对应（没有码的旧检查为空）
        r = await client(p).post("/api/v1/iam/me/deletion", headers={"Idempotency-Key": "del-1"})
        assert r.status_code == 409 and r.json()["code"] == "IAM_DELETION_BLOCKED"
        d = r.json()["details"]
        assert d["reasons"] == ["还有未结清的欠款"]
        assert d["reason_items"] == [{"code": None, "params": {}}]
    finally:
        from app.iam.service import profile

        profile._deletion_checks.remove(has_debt)
    assert await principal(who.token) is not None
