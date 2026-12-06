"""S8b 登记与顾客想玩：S8b-AC-04、05。"""

from app.core.db import UnitOfWork
from app.ops.schemas import ChurnIn, RegistrationIn, UnmetIn, WantIn
from app.ops.service import registrations
from tests.gam.helpers import make_copy, make_world, title_in
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.ses.helpers import advance, customer, error, make_tables
from tests.txn.helpers import MANAGER


async def reg(data: RegistrationIn, actor):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await registrations.create(s, data, actor=actor)


async def test_staff_registrations_and_delete_window():
    await make_tables()
    w = await make_world()
    title, _, _ = await make_copy(w, "卡坦")
    _, x = await make_staff("x")
    _, y = await make_staff("y")
    full = await reg(
        RegistrationIn(kind="UNMET", unmet=UnmetIn(kind="TABLE_FULL", party_size=4)), x
    )
    game = await reg(
        RegistrationIn(kind="UNMET", unmet=UnmetIn(kind="GAME_UNAVAILABLE", title_id=title.id)), x
    )
    churn = await reg(
        RegistrationIn(kind="CHURN", churn=ChurnIn(reason="价格偏高", note="嫌贵")), x
    )
    assert game.title_name == "卡坦" and full.party_size == 4 and churn.sub_kind == "价格偏高"
    async with UnitOfWork() as s:
        e = await error(
            registrations.create(
                s, RegistrationIn(kind="CHURN", churn=ChurnIn(reason="不存在的原因")), actor=x
            )
        )
        assert e.code == "OPS_CHURN_REASON"
        rows = await registrations.list_day(s, None, viewer=x)
    assert len(rows) == 3 and all(r.deletable for r in rows)
    # 别人不能删；自己 10 分钟内能删
    async with UnitOfWork() as s:
        assert (await error(registrations.remove(s, "CHURN", churn.id, actor=y))).code == (
            "OPS_NOT_REGISTRANT"
        )
        await registrations.remove(s, "CHURN", churn.id, actor=x)
    advance(11)
    async with UnitOfWork() as s:
        e = await error(registrations.remove(s, "UNMET", full.id, actor=x))
    assert e.code == "OPS_REGISTRATION_LOCKED"
    async with UnitOfWork() as s:
        summ = await registrations.summary(
            s, rows[0].business_day, rows[0].business_day, viewer=MANAGER
        )
    assert summ.table_full_people == 4
    assert {c.key: c.count for c in summ.unmet_by_kind} == {"TABLE_FULL": 1, "GAME_UNAVAILABLE": 1}
    assert summ.churn_by_reason == []
    # 店员没有报表权限
    async with client(x) as c:
        r = await c.get(
            "/api/v1/ops/registrations/summary",
            params={"start": str(rows[0].business_day), "end": str(rows[0].business_day)},
        )
        assert r.status_code == 403
        r = await c.post(
            "/api/v1/ops/registrations",
            json={"kind": "UNMET", "unmet": {"kind": "TABLE_FULL"}},
            headers={"Idempotency-Key": "r1"},
        )
        assert r.status_code == 422  # 满桌被拒要填人数


async def test_customer_want():
    await make_tables()
    w = await make_world()
    avail, _, _ = await make_copy(w, "卡坦")
    async with UnitOfWork() as s:
        from app.gam import service as gam

        none = await gam.create_title(s, title_in("阿瓦隆"), actor=MANAGER)
    alice = await customer("alice")
    async with UnitOfWork() as s:
        first = await registrations.want(s, WantIn(title_id=none.id), actor=alice)
        again = await registrations.want(s, WantIn(title_id=none.id), actor=alice)
        e = await error(registrations.want(s, WantIn(title_id=avail.id), actor=alice))
    assert not first.existing and again.existing
    assert e.code == "OPS_GAME_AVAILABLE"
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ops/me/wants",
            json={"title_id": str(none.id)},
            headers={"Idempotency-Key": "w1"},
        )
        assert r.status_code == 200 and r.json()["existing"] is True
        assert (await c.get("/api/v1/ops/registrations")).status_code == 403
    _, x = await make_staff("x")
    async with UnitOfWork() as s:
        rows = await registrations.list_day(s, None, viewer=x)
    assert [(r.source, r.title_name, r.staff_name) for r in rows] == [("USER", "阿瓦隆", None)]
