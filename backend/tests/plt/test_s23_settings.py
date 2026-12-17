"""S23 前端写死的规则数字改为可配置：S23-AC-01~09（后端部分）。

每项规则：改配置后后端按新值执行，超限错误的 details 带 limit；没有配置版本时按默认值（现值）。
"""

import uuid
from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.core.db import UnitOfWork
from app.dat.schemas import DatSettings
from app.dat.service import exports, forecast, quality, tracking
from app.iam.schemas import IamSettings, StaffAccountIn
from app.iam.service import admin_password
from app.iam.service import settings as iam_settings
from app.mbr.schemas import PointsSettings
from app.mbr.service import points
from app.ops.schemas import ChurnIn, OpsSettings, RegistrationIn
from app.ops.service import registrations
from app.ops.service import settings as ops_settings
from app.rsv.schemas import RsvSettings
from app.rsv.service import reservations as rsv
from app.txn.schemas import CartItem, TxnSettings
from app.txn.service import charges, reports
from app.txn.service import settings as txn_settings
from tests.dat.test_ops_report import report as ops_report_call
from tests.iam.helpers import make_staff
from tests.iam.test_admin_password import INITIAL, _ensure, _manager, _roles
from tests.mbr.test_points import adjust, rules
from tests.plt.helpers import client
from tests.rsv.test_reservations import create as rsv_create
from tests.ses.helpers import advance, customer, error
from tests.txn.helpers import MANAGER, setup_pricing
from tests.txn.test_catalog import make_catalog

DAY = date(2026, 12, 5)


async def put(module_put, data):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        await module_put(s, data, actor=MANAGER)


# ---------- S23-AC-01：员工密码最少字符数 ----------


async def test_s23_ac01_password_min_length():
    await _ensure()
    _, boss = await _manager()
    roles = await _roles()
    # 旧密码（初始密码）在改规则前后都能登录
    await put(iam_settings.put_settings, IamSettings(password_min_length=10))
    first = await admin_password.login("admin", INITIAL)
    assert first.must_change
    async with client(None) as c:  # 不需要登录
        r = await c.get("/api/v1/iam/password-policy")
        assert r.status_code == 200 and r.json() == {"min_length": 10}

    def acct(name: str, pw: str) -> StaffAccountIn:
        return StaffAccountIn(username=name, display_name="x", role_id=roles["staff"], password=pw)

    async with UnitOfWork() as s:
        e = await error(
            admin_password.create_account(s, acct("nine.nine", "abcdefgh9"), actor=boss)
        )
    assert e.code == "IAM_PASSWORD_WEAK" and e.details == {"limit": 10}
    async with UnitOfWork() as s:
        await admin_password.create_account(s, acct("ten.ten", "abcdefgh10"), actor=boss)
    # 改密码同样按新长度
    e = await error(admin_password.change("ten.ten", "abcdefgh10", "new-pass9"))
    assert e.code == "IAM_PASSWORD_WEAK" and e.details == {"limit": 10}
    done = await admin_password.change("ten.ten", "abcdefgh10", "new-pass-10")
    assert done.login is not None


# ---------- S23-AC-02：预约想玩桌游个数 ----------


async def test_s23_ac02_wish_max():
    await setup_pricing()
    alice = await customer("alice")
    await put(rsv.put_settings, RsvSettings(wish_max=3))
    e = await error(rsv_create(alice, wish_title_ids=[uuid.uuid4() for _ in range(4)]))
    assert e.code == "RSV_WISH_TOO_MANY" and e.details == {"limit": 3}
    # 3 个不超限，进入后面的桌游校验
    e = await error(rsv_create(alice, wish_title_ids=[uuid.uuid4() for _ in range(3)]))
    assert e.code == "RSV_WISH_INVALID"
    async with client(alice) as c:
        assert (await c.get("/api/v1/rsv/settings")).json()["wish_max"] == 3
    # schema 只留 10 的硬上限
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/rsv/reservations",
            json={
                "start_at": "2026-12-05T12:00:00Z",
                "minutes": 60,
                "party_size": 2,
                "wish_title_ids": [str(uuid.uuid4()) for _ in range(11)],
            },
            headers={"Idempotency-Key": "w"},
        )
        assert r.status_code == 422


# ---------- S23-AC-03：登记可删除分钟数 ----------


async def test_s23_ac03_registration_delete_minutes():
    await setup_pricing()
    _, x = await make_staff("x")
    await put(ops_settings.put_settings, OpsSettings(registration_delete_minutes=0))
    async with UnitOfWork() as s:
        row = await registrations.create(
            s, RegistrationIn(kind="CHURN", churn=ChurnIn(reason="价格偏高")), actor=x
        )
    assert row.deletable is False and row.delete_minutes == 0
    async with UnitOfWork() as s:
        e = await error(registrations.remove(s, "CHURN", row.id, actor=x))
    assert e.code == "OPS_REGISTRATION_LOCKED" and e.details == {"limit": 0}
    # 改为 30 分钟：25 分钟时还能删，35 分钟不能
    await put(ops_settings.put_settings, OpsSettings(registration_delete_minutes=30))
    async with UnitOfWork() as s:
        rows = await registrations.list_day(s, None, viewer=x)
    assert rows[0].deletable and rows[0].delete_minutes == 30
    advance(35)
    async with UnitOfWork() as s:
        e = await error(registrations.remove(s, "CHURN", row.id, actor=x))
    assert e.code == "OPS_REGISTRATION_LOCKED" and e.details == {"limit": 30}


# ---------- S23-AC-04：积分即将过期窗口 ----------


async def test_s23_ac04_points_expiring_days():
    await setup_pricing()
    await rules(enabled=True, expiry_mode="ROLLING", expiry_months=1)
    alice = await customer("alice")
    await adjust(alice, 10)  # 一个月后（约 31 天）过期
    advance(25 * 24 * 60)  # 还剩约 6 天
    await adjust(alice, 20)  # 约 31 天后过期

    async def summary():  # type: ignore[no-untyped-def]
        async with UnitOfWork() as s:
            return await points.summary(s, alice.user_id)

    s = await summary()
    assert (s.expiring_days, s.expiring_soon) == (30, 10)
    await rules(enabled=True, expiry_mode="ROLLING", expiry_months=1, expiring_days=5)
    s = await summary()
    assert (s.expiring_days, s.expiring_soon) == (5, 0)
    await rules(enabled=True, expiry_mode="ROLLING", expiry_months=1, expiring_days=7)
    s = await summary()
    assert (s.expiring_days, s.expiring_soon) == (7, 10)
    async with client(alice) as c:
        body = (await c.get("/api/v1/mbr/me/points")).json()
    assert body["expiring_days"] == 7 and body["expiring_soon"] == 10 and "expiring_30d" not in body


# ---------- S23-AC-05：购物车单项数量上限 ----------


async def test_s23_ac05_cart_qty_max():
    await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog()
    await put(txn_settings.put_settings, TxnSettings(cart_qty_max=20))

    async def order(n: int):  # type: ignore[no-untyped-def]
        async with UnitOfWork() as s:
            return await charges.place_product_order(
                s,
                seat=None,
                buyer_user_id=alice.user_id,
                items=[CartItem(product_id=cat["chips"], qty=n)],
                actor=alice,
            )

    e = await error(order(21))
    assert e.code == "TXN_QTY_LIMIT" and e.details == {"limit": 20}
    out = await order(20)
    assert out.order is not None
    async with client(alice) as c:
        assert (await c.get("/api/v1/txn/catalog")).json()["qty_max"] == 20
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["chips"]), "qty": 21}]},
            headers={"Idempotency-Key": "q"},
        )
        assert r.status_code == 400 and r.json()["code"] == "TXN_QTY_LIMIT"
        assert r.json()["details"]["limit"] == 20
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["chips"]), "qty": 1000}]},
            headers={"Idempotency-Key": "q2"},
        )
        assert r.status_code == 422  # schema 硬上限 999


async def test_s23_ac11_merge_truncation_reported():
    """同一商品分多条加入、合并后超过单项上限：按上限下单，并返回截断信息（金额数量仍由后端算）。"""
    await setup_pricing()
    alice = await customer("alice")
    cat = await make_catalog()
    await put(txn_settings.put_settings, TxnSettings(cart_qty_max=20))

    async def order(qtys: list[int]):  # type: ignore[no-untyped-def]
        async with UnitOfWork() as s:
            return await charges.place_product_order(
                s,
                seat=None,
                buyer_user_id=alice.user_id,
                items=[CartItem(product_id=cat["chips"], qty=n) for n in qtys],
                actor=alice,
            )

    out = await order([15, 10])
    assert len(out.truncated) == 1
    t = out.truncated[0]
    assert (t.product_id, t.requested_qty, t.qty) == (cat["chips"], 25, 20)
    # 合并后恰好等于上限、或不合并：没有截断；金额与直接点 20 件一致
    assert (await order([10, 10])).truncated == []
    full = await order([20])
    assert full.truncated == []
    assert out.order is not None and full.order is not None
    assert out.order.total_fen == full.order.total_fen
    # 接口也带这个字段
    async with client(alice) as c:
        r = await c.post(
            "/api/v1/ses/product-orders",
            json={"items": [{"product_id": str(cat["chips"]), "qty": q} for q in (12, 12)]},
            headers={"Idempotency-Key": "m1"},
        )
        assert r.status_code == 201
        tr = r.json()["truncated"]
        assert len(tr) == 1 and (tr[0]["requested_qty"], tr[0]["qty"]) == (24, 20)


# ---------- S23-AC-06：导出 / 质量 / 预测范围，报表 / 总览范围 ----------


async def test_s23_ac06_ranges():
    await setup_pricing()
    await put(tracking.put_settings, DatSettings(range_max_days=14))
    await put(txn_settings.put_settings, TxnSettings(report_max_days=30))
    async with UnitOfWork() as s:
        e = await error(exports.export(s, "seats", DAY, DAY + timedelta(days=14), actor=MANAGER))
        assert e.code == "DAT_RANGE" and e.details == {"limit": 14}
        await exports.export(s, "seats", DAY, DAY + timedelta(days=13), actor=MANAGER)
        e = await error(quality.daily(s, DAY, DAY + timedelta(days=14)))
        assert e.code == "DAT_RANGE" and e.details == {"limit": 14}
        e = await error(forecast.forecast(s, 15))
        assert e.code == "DAT_RANGE" and e.details == {"limit": 14}
        e = await error(reports.daily(s, DAY, DAY + timedelta(days=30)))
        assert e.code == "TXN_REPORT_RANGE" and e.details == {"limit": 30}
        await reports.daily(s, DAY, DAY + timedelta(days=29))
    e = await error(ops_report_call(DAY, DAY + timedelta(days=30)))
    assert e.code == "DAT_RANGE" and e.details == {"limit": 30}
    await ops_report_call(DAY, DAY + timedelta(days=29))
    async with client(MANAGER) as c:
        assert (await c.get("/api/v1/dat/settings")).json()["range_max_days"] == 14
        assert (await c.get("/api/v1/txn/settings")).json()["report_max_days"] == 30
        r = await c.get(
            "/api/v1/dat/overview", params={"start": str(DAY), "end": str(DAY + timedelta(days=30))}
        )
        assert r.status_code == 400 and r.json()["code"] == "DAT_RANGE"
        assert (await c.get("/api/v1/dat/forecast?days=92")).status_code == 400
        assert (await c.get("/api/v1/dat/forecast?days=93")).status_code == 422


# ---------- S23-AC-07：渠道保留天数（只返回配置值） ----------


async def test_s23_ac07_channel_keep_days():
    async with client(None) as c:
        assert (await c.get("/api/v1/dat/public-settings")).json() == {"channel_keep_days": 7}
    await put(tracking.put_settings, DatSettings(channel_keep_days=3))
    async with client(None) as c:  # 不需要登录
        assert (await c.get("/api/v1/dat/public-settings")).json() == {"channel_keep_days": 3}


# ---------- S23-AC-08：超出允许范围保存失败 ----------


def test_s23_ac08_out_of_range_rejected():
    bad = [
        (IamSettings, {"password_min_length": 6}),
        (IamSettings, {"password_min_length": 33}),
        (RsvSettings, {"wish_max": 0}),
        (RsvSettings, {"wish_max": 11}),
        (OpsSettings, {"registration_delete_minutes": -1}),
        (OpsSettings, {"registration_delete_minutes": 121}),
        (PointsSettings, {"expiring_days": 0}),
        (PointsSettings, {"expiring_days": 91}),
        (TxnSettings, {"cart_qty_max": 0}),
        (TxnSettings, {"cart_qty_max": 1000}),
        (TxnSettings, {"report_max_days": 367}),
        (DatSettings, {"range_max_days": 93}),
        (DatSettings, {"channel_keep_days": 31}),
        (DatSettings, {"channel_keep_days": 0}),
    ]
    for model, kw in bad:
        with pytest.raises(ValidationError):
            model(**kw)


async def test_s23_ac08_api_rejects_out_of_range():
    async with client(MANAGER) as c:
        r = await c.put(
            "/api/v1/iam/settings",
            json={"password_min_length": 6},
            headers={"Idempotency-Key": "a"},
        )
        assert r.status_code == 422
        r = await c.put(
            "/api/v1/iam/settings",
            json={"password_min_length": 12},
            headers={"Idempotency-Key": "b"},
        )
        assert r.status_code == 200 and r.json()["password_min_length"] == 12
        r = await c.put("/api/v1/dat/settings", json={"range_max_days": 93})
        assert r.status_code == 422


# ---------- S23-AC-09：没有配置版本时按默认值 ----------


async def test_s23_ac09_defaults_without_config():
    async with UnitOfWork() as s:
        assert (await iam_settings.get_settings(s)).password_min_length == 8
        assert (await rsv.get_settings(s)).wish_max == 5
        assert (await ops_settings.get_settings(s)).registration_delete_minutes == 10
        assert (await points.get_settings(s)).expiring_days == 30
        t = await txn_settings.get_settings(s)
        assert (t.cart_qty_max, t.report_max_days) == (99, 62)
        d = await tracking.get_settings(s)
        assert (d.range_max_days, d.channel_keep_days) == (31, 7)
