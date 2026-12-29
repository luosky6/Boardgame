"""S28c 数据字典（PLT-12，ADR 0016）：S28c-AC-01~06、09~12、15。"""

import ast
import asyncio
import re
import uuid
from pathlib import Path
from typing import Any, get_args

import httpx
import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.agt import models as agt
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.dat import metrics
from app.dat import models as dat
from app.dat import schemas as dat_s
from app.dbtools import grant_runtime
from app.gam import models as gam
from app.gam import schemas as gam_s
from app.gam import service as gam_service
from app.gam.models import GameCopy
from app.gam.schemas import CopyPurchaseIn, MaintenanceIn
from app.iot import models as iot
from app.iot import schemas as iot_s
from app.mbr import models as mbr
from app.ops import models as ops
from app.ops.schemas import CustomerTicketIn
from app.ops.service import tickets
from app.plt import hooks as _plt_hooks  # noqa: F401 — 通知中心
from app.plt.dict_defaults import BY_CODE, COLORS, TYPES
from app.plt.models import AuditLog, Notification, SysDictData, SysDictType
from app.plt.service import dicts
from app.rsv import models as rsv
from app.rul import schemas as rul_s
from app.rul.score_schemas import SheetStatus
from app.str import models as store
from app.txn import models as txn
from app.txn import promotions
from app.txn import schemas as txn_s
from app.txn.schemas import VoucherTypeIn, VoucherTypeUpdate
from app.txn.service import catalog
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_USER,
    TEST_URL,
    alembic_config,
)
from tests.gam.helpers import MANAGER, make_copy, make_world
from tests.iam.helpers import make_staff
from tests.mbr.helpers import quote
from tests.ops.test_tickets import drain, seated
from tests.plt.dict_helpers import restore_dicts
from tests.plt.helpers import client
from tests.ses.helpers import error, make_tables
from tests.txn.helpers import item, setup_pricing
from tests.txn.test_finance import reconcile, today
from tests.txn.test_refunds import redeem, voucher_type

__all__ = ["restore_dicts"]
pytestmark = pytest.mark.usefixtures("restore_dicts")

API = "/api/v1/plt/dicts"
BOSS = Principal(
    actor_type="USER",
    actor_id="boss",
    staff_id=uuid.uuid4(),
    role_code="manager",
    permissions=frozenset({"plt.config.manage"}),
)
CLERK = Principal(
    actor_type="USER",
    actor_id="clerk",
    staff_id=uuid.uuid4(),
    role_code="staff",
    permissions=frozenset(),
)


def _kinds(model: Any, field: str) -> set[str]:
    return set(get_args(model.model_fields[field].annotation))


# 类型 → 各模块自己的取值（不可扩展的必须完全一致）
CODE_VALUES: dict[str, set[str]] = {
    "str.floor_status": _kinds(gam_s.FloorTable, "status"),
    "str.layout_kind": set(store.LAYOUT_KINDS),
    "txn.order_status": set(txn.ORDER_STATUSES),
    "txn.coupon_status": set(txn.COUPON_STATUSES),
    "txn.refund_status": {txn.REFUND_PENDING, txn.REFUND_SUCCEEDED, txn.REFUND_FAILED},
    "txn.pricing_status": {txn.DRAFT, txn.PUBLISHED, txn.RETIRED},
    "txn.recon_status": {txn.RECON_BALANCED, txn.RECON_HAS_DIFF, txn.RECON_RESOLVED},
    "txn.order_source": set(txn.ORDER_SOURCES),
    "txn.pay_channel": set(txn.CHANNELS),
    "txn.coupon_kind": set(promotions.COUPON_KINDS),
    "txn.promotion_kind": set(promotions.PROMOTION_KINDS),
    "txn.voucher_kind": _kinds(txn_s.VoucherTypeIn, "kind"),
    "txn.pay_timing": {txn.AT_CHECKOUT, txn.IMMEDIATE},
    "txn.day_type": {txn.WORKDAY, txn.HOLIDAY},
    "txn.recon_result": {
        txn.MATCHED,
        txn.AMOUNT_MISMATCH,
        txn.ONLY_EXTERNAL,
        txn.ONLY_INTERNAL,
    },
    "txn.recon_item_kind": {txn.ITEM_PAY, txn.ITEM_REFUND, txn.ITEM_VOUCHER, txn.ITEM_TOTAL},
    "mbr.redemption_status": set(mbr.RD_STATUSES),
    "mbr.wallet_type": set(mbr.LEDGER_TYPES),
    "mbr.points_kind": set(mbr.PT_KINDS),
    "mbr.stage": set(mbr.STAGES),
    "mbr.segment": set(mbr.SEGMENTS),
    "mbr.member_filter": set(mbr.MEMBER_FILTERS),
    # 会员卡状态是算出来的：未开始、已到期由日期得出（memberships._state）
    "mbr.membership_state": {"VALID", "NOT_STARTED", "EXPIRED", mbr.SUSPENDED, mbr.REFUNDED},
    "mbr.badge_kind": {"TITLES_PLAYED", "VISITS", "MECHANIC", "RATINGS"},
    "rsv.reservation_status": set(rsv.STATUSES),
    "rsv.party_status": set(rsv.PARTY_STATUSES),
    "rsv.experience": set(rsv.EXPERIENCES),
    "ops.ticket_status": set(ops.TICKET_STATUSES),
    "ops.ticket_type": set(ops.TICKET_TYPES),
    "ops.exception_type": set(ops.EXC_TYPES),
    "ops.checklist_kind": set(ops.CHECKLIST_KINDS),
    "ops.unmet_kind": set(ops.UNMET_KINDS),
    "gam.copy_status": set(gam.COPY_STATUSES),
    "gam.rental_status": set(gam.RENTAL_STATUSES),
    "gam.arrival_status": set(gam.ARRIVAL_STATUSES),
    "gam.condition": set(gam.CONDITIONS),
    "gam.inspect_reason": set(gam.INSPECT_REASONS),
    "gam.relation_kind": set(gam.RELATION_KINDS),
    "gam.placement_end_reason": set(gam.END_REASONS),
    "gam.match_result": set(gam.MATCH_RESULTS),
    "gam.tag_kind": {gam.NFC, gam.QR, gam.UHF},
    "dat.quality_status": {dat.ISSUE_OPEN, dat.ISSUE_RESOLVED, dat.ISSUE_IGNORED},
    "dat.quality_kind": set(dat.QUALITY_KINDS),
    "dat.weather": set(dat.WEATHER_KINDS),
    "dat.school_kind": set(dat.SCHOOL_KINDS),
    "dat.calendar_day_type": set(get_args(dat_s.DayType)),
    "dat.weather_source": {"MANUAL", "IMPORT", "ADAPTER"},
    "dat.forecast_basis": set(get_args(dat_s.ForecastBasis)),
    "dat.metric_category": {m.category for m in metrics.METRICS},
    "dat.play_slot": set(get_args(dat_s.Slot)),
    "iot.tag_state": set(iot.TAG_STATES),
    "iot.suggestion_status": set(get_args(iot_s.SuggestionStatus)),
    "iot.zone_kind": set(iot.ZONE_KINDS),
    "agt.card_status": {agt.PROPOSED, agt.CONFIRMED, agt.CANCELLED},
    "agt.job_status": {
        agt.QUEUED,
        agt.JOB_RUNNING,
        agt.JOB_DONE,
        agt.JOB_FAILED,
        agt.JOB_CANCELLED,
    },
    "agt.subject_kind": {agt.VISITOR, agt.SEATED, agt.STAFF, agt.MANAGER},
    "agt.report_kind": {"OVERVIEW", "OPS", "CHANNELS", "FORECAST", "PAYBACK", "PURCHASE"},
    "rul.level": set(get_args(rul_s.Level)),
    "rul.source_kind": set(get_args(rul_s.SourceKind)),
    "rul.kb_status": {"DRAFT", "PUBLISHED", "RETIRED"},
    "rul.sheet_status": set(get_args(SheetStatus)),
    "rul.patch_kind": set(get_args(rul_s.PatchKind)),
    "rul.patch_status": {"AUTO", "STAFF", "UNCLEAR", "PENDING"},
    "rul.test_kind": set(get_args(rul_s.TestKind)),
    "rul.test_grade": {*get_args(rul_s.Grade), "BROKEN"},
    "rul.lesson_part": set(get_args(rul_s.LessonPart)),
    "rul.lesson_stage": set(get_args(rul_s.LessonStage)),
    "rul.section_origin": set(get_args(rul_s.SectionOrigin)),
}


async def _post(c: httpx.AsyncClient, path: str, body: dict[str, Any]) -> httpx.Response:
    return await c.post(API + path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex})


async def _put(c: httpx.AsyncClient, path: str, body: dict[str, Any]) -> httpx.Response:
    return await c.put(API + path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex})


async def _row(type_code: str, value: str) -> dict[str, Any]:
    async with UnitOfWork() as s:
        d = await s.get(SysDictData, (type_code, value))
        assert d is not None
        return dicts.DictItemManage.model_validate(d).model_dump()


FIELDS = ("label", "label_en", "label_ja", "color", "sort", "active", "version")


async def change(type_code: str, value: str, /, **kw: Any) -> httpx.Response:
    row = await _row(type_code, value)
    body = {**{f: row[f] for f in FIELDS}, **kw}
    async with client(BOSS) as c:
        return await _put(c, f"/{type_code}/items/{value}", body)


async def shown(type_code: str, value: str) -> dict[str, Any]:
    async with client(None) as c:
        data = (await c.get(API)).json()
    items = next(t["items"] for t in data["types"] if t["code"] == type_code)
    return next(i for i in items if i["value"] == value)


# ---------- 默认值、迁移（AC-01） ----------


async def test_ac01_table_equals_defaults():
    """执行完全部迁移的表 = 默认值文件。"""
    async with UnitOfWork() as s:
        types = list(await s.scalars(select(SysDictType).order_by(SysDictType.sort)))
        data = list(await s.scalars(select(SysDictData).order_by(SysDictData.sort)))
    assert [(t.code, t.name, t.module, t.extendable, t.color_mode) for t in types] == [
        (t.code, t.name, t.module, t.extendable, t.color_mode) for t in TYPES
    ]
    for t in TYPES:
        rows = [d for d in data if d.type_code == t.code]
        assert [
            (d.value, d.label, d.label_en, d.label_ja, d.color, d.required, d.sort) for d in rows
        ] == [
            (x.value, x.label, x.label_en, x.label_ja, x.color, x.required, (i + 1) * 10)
            for i, x in enumerate(t.items)
        ]
        assert all(d.is_system and d.active and d.version == 1 for d in rows)


def test_ac01_defaults_match_code_values():
    fixed = {t.code for t in TYPES if not t.extendable}
    assert set(CODE_VALUES) | {"plt.audit_module"} == fixed
    for code, values in CODE_VALUES.items():
        assert {x.value for x in BY_CODE[code].items} == values, code
    assert {t.code for t in TYPES if t.extendable} == {
        "txn.voucher_platform",
        "gam.purchase_channel",
        "gam.maintenance_kind",
    }
    for t in TYPES:
        assert all((x.color in COLORS) == (t.color_mode != "NONE") for x in t.items), t.code


def test_defaults_have_translations():
    """两种外文都有译文，英文里没有汉字。"""
    for t in TYPES:
        for x in t.items:
            assert x.label_en.strip() and x.label_ja.strip(), (t.code, x.value)
            assert not re.search(r"[\u4e00-\u9fff]", x.label_en), (t.code, x.value)


def test_ac14_audit_modules_cover_every_action_prefix():
    """审计页的模块筛选覆盖代码里写过的全部动作前缀。"""
    app = Path(__file__).parents[2] / "app"
    used = {
        m.split(".")[0] + "."
        for f in app.rglob("*.py")
        for m in re.findall(r'"([a-z]{3}\.[a-z_]+\.[a-z_]+)"', f.read_text())
        if (app / m.split(".")[0]).is_dir()
    }
    values = {x.value for x in BY_CODE["plt.audit_module"].items}
    assert {"iot.", "rul.", "agt."} <= values and used <= values


async def _migrate(cmd: Any, rev: str) -> None:
    await asyncio.to_thread(cmd, alembic_config(), rev)


async def test_ac01_upgrade_keeps_old_platforms_and_downgrade_stops():
    """旧库里的其他平台代码补成字典值；有自定义值时拒绝降级；没有则恢复 CHECK。"""
    await setup_pricing()
    vt = await voucher_type(kind="FIXED_AMOUNT", face_fen=5000)
    engine = create_async_engine(TEST_URL, poolclass=NullPool)
    checks = text(
        "SELECT count(*) FROM pg_constraint WHERE conname IN "
        "('ck_game_copy_purchase_channel', 'ck_maintenance_record_kind')"
    )
    try:
        await _migrate(command.downgrade, "0059")
        async with engine.begin() as conn:
            assert await conn.scalar(checks) == 2
            await conn.execute(
                text("UPDATE txn.voucher_type SET platform = 'OLDPLAT' WHERE id = :id"), {"id": vt}
            )
        await _migrate(command.upgrade, "head")
        async with engine.begin() as conn:
            assert await conn.scalar(checks) == 0
            row = (
                await conn.execute(
                    text(
                        "SELECT label, is_system, active FROM plt.sys_dict_data "
                        "WHERE type_code = 'txn.voucher_platform' AND value = 'OLDPLAT'"
                    )
                )
            ).one()
        assert tuple(row) == ("OLDPLAT", False, True)
        with pytest.raises(RuntimeError, match="OLDPLAT"):
            await _migrate(command.downgrade, "0059")
    finally:
        await _migrate(command.upgrade, "head")
        await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
        await engine.dispose()


# ---------- 修改（AC-02、03、06、09、10、11、15） ----------


async def test_ac02_rename_ticket_type_everywhere():
    t = await make_tables()
    await make_staff("x")
    alice = await seated("alice", t.ids["T001"])

    async def call() -> list[str]:
        async with UnitOfWork() as s:
            out = await tickets.customer_call(s, CustomerTicketIn(type="CALL"), actor=alice)
        await drain()
        async with UnitOfWork() as s:
            await tickets.cancel(s, out.ticket.id, "测试", actor=MANAGER)
        await drain()
        async with UnitOfWork() as s:
            rows = await s.scalars(select(Notification).order_by(Notification.created_at))
            # 每位店员各一条，标题相同的只算一次
            return list(dict.fromkeys(n.title for n in rows if n.template == "TICKET_CREATED"))

    assert await call() == ["T001 呼叫店员"]
    r = await change("ops.ticket_type", "CALL", label="叫店员")
    assert r.status_code == 200, r.text
    assert (await shown("ops.ticket_type", "CALL"))["label"] == "叫店员"
    assert await call() == ["T001 呼叫店员", "T001 叫店员"]  # 旧通知不变
    async with UnitOfWork() as s:
        log = (await s.scalars(select(AuditLog).where(AuditLog.action == "plt.dict.update"))).one()
        assert log.target_id == "ops.ticket_type:CALL"
        assert (log.before or {})["label"] == "呼叫店员" and (log.after or {})["label"] == "叫店员"


async def test_ac03_color():
    r = await change("txn.order_status", "PAID", color="violet")
    assert r.status_code == 200 and r.json()["color"] == "violet"
    assert (await shown("txn.order_status", "PAID"))["color"] == "violet"
    for code, value in (("str.floor_status", "FREE"), ("ops.ticket_type", "CALL")):
        r = await change(code, value, color="violet")
        assert r.status_code == 400 and r.json()["code"] == "PLT_DICT_COLOR_LOCKED"
        # 颜色固定的类型照样能改名称
        assert (await change(code, value, label="新名称")).status_code == 200
    assert (await change("txn.order_status", "PAID", color="#fff")).status_code == 422


async def test_ac06_system_values_protected():
    before = [await _row("gam.maintenance_kind", v) for v in ("REPAIR", "OTHER")]
    for code, value in (
        ("gam.maintenance_kind", "REPAIR"),
        ("gam.maintenance_kind", "OTHER"),
        ("txn.order_status", "PAID"),
    ):
        r = await change(code, value, active=False)
        assert r.status_code == 400 and r.json()["code"] == "PLT_DICT_REQUIRED"
    async with client(BOSS) as c:
        r = await _post(c, "/txn.order_status/items", {"value": "NEW", "label": "新"})
        assert r.status_code == 400 and r.json()["code"] == "PLT_DICT_NOT_EXTENDABLE"
        r = await _post(c, "/gam.nothing/items", {"value": "NEW", "label": "新"})
        assert r.status_code == 404
        for bad in ("a b", "中文", "A" * 17, "", "A-B"):
            r = await _post(c, "/gam.purchase_channel/items", {"value": bad, "label": "新"})
            assert r.status_code == 422, bad
        r = await _post(c, "/gam.purchase_channel/items", {"value": "GIFT", "label": "礼物"})
        assert r.status_code == 409 and r.json()["code"] == "PLT_DICT_VALUE_EXISTS"
    # 键值不能改：请求里多出的字段被拒绝
    assert (await change("gam.maintenance_kind", "CLEAN", value="WASH")).status_code == 422
    assert [await _row("gam.maintenance_kind", v) for v in ("REPAIR", "OTHER")] == before


@pytest.mark.parametrize(
    "label", ["", "  ", "一" * 21, "两\n行", "控\x07制", "零\u200b宽", "反\u202e向"]
)
async def test_ac09_bad_label(label: str):
    assert (await change("ops.ticket_type", "CALL", label=label)).status_code == 422


async def test_ac09_script_is_plain_text_and_duplicates():
    r = await change("ops.ticket_type", "CALL", label="<script>1</script>")
    assert r.status_code == 200 and r.json()["label"] == "<script>1</script>"
    r = await change("ops.ticket_type", "TEACH", label="清理")
    assert r.status_code == 409 and r.json()["code"] == "PLT_DICT_LABEL_DUPLICATE"
    assert (await change("ops.ticket_type", "TEACH", label_en="x" * 41)).status_code == 422
    # 停用的值不占用名称；重新启用时再检查
    assert (await change("gam.purchase_channel", "GIFT", active=False)).status_code == 200
    assert (await change("gam.purchase_channel", "OTHER", label="赠送")).status_code == 200
    r = await change("gam.purchase_channel", "GIFT", active=True)
    assert r.status_code == 409 and r.json()["code"] == "PLT_DICT_LABEL_DUPLICATE"


async def test_ac10_access():
    async with client(None) as c:
        data = (await c.get(API)).json()
        assert {t["code"] for t in data["types"]} == set(BY_CODE)
        assert set(data["types"][0]["items"][0]) == {
            *("value", "label", "label_en", "label_ja", "color", "active"),
        }
        assert (await c.get(f"{API}/manage")).status_code == 401
    row = await _row("ops.ticket_type", "CALL")
    body = {f: row[f] for f in FIELDS}
    async with client(CLERK) as c:
        assert (await c.get(f"{API}/manage")).status_code == 403
        assert (await _put(c, "/ops.ticket_type/items/CALL", body)).status_code == 403
        r = await _post(c, "/ops.ticket_type/items/CALL/reset", {"version": 1})
        assert r.status_code == 403
        r = await _post(c, "/gam.purchase_channel/items", {"value": "X", "label": "X"})
        assert r.status_code == 403
    async with client(BOSS) as c:
        manage = (await c.get(f"{API}/manage")).json()
        assert [t["code"] for t in manage] == [t.code for t in TYPES]


async def test_ac11_etag():
    async with client(None) as c:
        first = await c.get(API)
        tag = first.headers["etag"]
        for known in (tag, f"W/{tag}", f'"x", {tag}'):
            r = await c.get(API, headers={"If-None-Match": known})
            assert r.status_code == 304 and r.content == b"" and r.headers["etag"] == tag
        assert (await change("ops.ticket_type", "CALL", label="叫店员")).status_code == 200
        r = await c.get(API, headers={"If-None-Match": tag})
        assert r.status_code == 200 and r.headers["etag"] != tag


async def test_ac15_conflict_and_reset():
    old = await _row("txn.order_status", "PAID")
    kw = {"label": "付清了", "label_en": "", "label_ja": None, "color": "red", "sort": 7}
    assert (await change("txn.order_status", "PAID", **kw)).status_code == 200
    r = await change("txn.order_status", "PAID", label="别的", version=old["version"])
    assert r.status_code == 409 and r.json()["code"] == "PLT_DICT_STALE"
    now = await _row("txn.order_status", "PAID")
    assert now["label"] == "付清了" and now["label_en"] is None
    async with client(BOSS) as c:
        r = await _post(c, "/txn.order_status/items/PAID/reset", {"version": old["version"]})
        assert r.status_code == 409
        r = await _post(c, "/txn.order_status/items/PAID/reset", {"version": now["version"]})
        assert r.status_code == 200
        assert {**r.json(), "version": 0} == {**old, "version": 0}
        await _post(c, "/gam.purchase_channel/items", {"value": "EXPO", "label": "展会"})
        r = await _post(c, "/gam.purchase_channel/items/EXPO/reset", {"version": 1})
        assert r.status_code == 404 and r.json()["code"] == "PLT_DICT_NO_DEFAULT"


async def test_concurrent_updates_one_wins():
    res = await asyncio.gather(
        *(change("ops.ticket_type", v, label="同一个名称") for v in ("CALL", "TEACH", "CLEAN"))
    )
    assert sorted(r.status_code for r in res) == [200, 409, 409]


async def test_rolled_back_change_not_cached():
    class Boom(Exception):
        pass

    data = {**await _row("ops.ticket_type", "CALL"), "label": "没提交"}
    with pytest.raises(Boom):
        async with UnitOfWork() as s:
            body = dicts.DictItemUpdate(**{f: data[f] for f in FIELDS})
            await dicts.update_item(s, "ops.ticket_type", "CALL", body, actor=BOSS)
            raise Boom
    assert (await shown("ops.ticket_type", "CALL"))["label"] == "呼叫店员"


# ---------- 可扩展类型（AC-04、05） ----------


async def test_ac04_new_voucher_platform_end_to_end():
    t = await setup_pricing()
    bad = await error(voucher_type(platform="KUAISHOU", kind="FIXED_AMOUNT", face_fen=2000))
    assert bad.code == "PLT_DICT_VALUE_INVALID"
    async with client(BOSS) as c:
        r = await _post(c, "/txn.voucher_platform/items", {"value": "kuaishou", "label": "快手"})
    assert r.status_code == 201, r.text
    assert r.json()["value"] == "KUAISHOU" and not r.json()["is_system"]
    assert (await shown("txn.voucher_platform", "KUAISHOU"))["label"] == "快手"
    vt = await voucher_type(platform="KUAISHOU", kind="FIXED_AMOUNT", face_fen=2000)
    o = await quote(item(t.ids["T001"], 100))
    out = await redeem(o.id, vt, "KS0001")
    assert out.vouchers[0].platform == "KUAISHOU"
    batch = await reconcile(
        await today(), "VOUCHER", rows=[("VOUCHER", "KS0001", 3000)], platform="KUAISHOU"
    )
    assert batch.status == "BALANCED" and batch.matched_count == 1
    nope = await error(reconcile(await today(), "VOUCHER", platform="NOPE"))
    assert nope.code == "PLT_DICT_VALUE_INVALID"


async def test_disabled_platform_keeps_old_types():
    vt = await voucher_type(platform="DOUYIN", kind="FIXED_AMOUNT", face_fen=2000)
    assert (await change("txn.voucher_platform", "DOUYIN", active=False)).status_code == 200
    data = {"kind": "FIXED_AMOUNT", "face_fen": 2000, "settle_price_fen": 1}

    async def save(platform: str, version: int) -> Any:
        async with UnitOfWork() as s:
            body = VoucherTypeUpdate(platform=platform, name="改名", version=version, **data)
            return await catalog.update_voucher_type(s, vt, body, actor=MANAGER)

    out = await save("DOUYIN", 1)
    assert out.name == "改名"
    assert (await save("MEITUAN", out.version)).platform == "MEITUAN"
    assert (await error(save("DOUYIN", out.version + 1))).code == "PLT_DICT_VALUE_INVALID"
    # 去掉首尾空格、统一大写
    assert VoucherTypeIn(platform=" meituan ", name="x", **data).platform == "MEITUAN"


async def test_ac05_disabled_purchase_channel():
    w = await make_world()
    _, _, a = await make_copy(w, "甲")
    _, _, b = await make_copy(w, "乙")

    async def save(*ids: uuid.UUID, **kw: Any) -> Any:
        async with UnitOfWork() as s:
            body = CopyPurchaseIn(copy_ids=list(ids), **kw)
            return await gam_service.set_purchase(s, body, actor=MANAGER)

    await save(a.id, purchase_channel="GIFT")
    assert (await change("gam.purchase_channel", "GIFT", active=False)).status_code == 200
    assert (await error(save(b.id, purchase_channel="GIFT"))).code == "PLT_DICT_VALUE_INVALID"
    # 旧记录：名称照常返回；改其他字段（连同原来的渠道一起提交）能保存
    old = await shown("gam.purchase_channel", "GIFT")
    assert old["label"] == "赠送" and old["active"] is False
    (out,) = await save(a.id, purchase_channel="GIFT", purchase_price_fen=100)
    assert (out.purchase_channel, out.purchase_price_fen) == ("GIFT", 100)
    # 一批里只要有一盒是新选，就整批拒绝
    err = await error(save(a.id, b.id, purchase_channel="GIFT", purchase_price_fen=5))
    assert err.code == "PLT_DICT_VALUE_INVALID"
    async with UnitOfWork() as s:
        copy = await s.get(GameCopy, a.id)
        assert copy is not None and copy.purchase_price_fen == 100


async def test_ac05_maintenance_kind():
    w = await make_world()
    _, _, a = await make_copy(w)

    async def add(kind: str) -> Any:
        async with UnitOfWork() as s:
            body = MaintenanceIn(kind=kind, description="x")
            return await gam_service.add_record(s, a.id, body, actor=MANAGER)

    assert (await error(add("SLEEVE"))).code == "PLT_DICT_VALUE_INVALID"
    async with client(BOSS) as c:
        await _post(c, "/gam.maintenance_kind/items", {"value": "SLEEVE", "label": "换牌套"})
    assert (await add("SLEEVE")).kind == "SLEEVE"
    assert (await change("gam.maintenance_kind", "SLEEVE", active=False)).status_code == 200
    assert (await error(add("SLEEVE"))).code == "PLT_DICT_VALUE_INVALID"


# ---------- 源码扫描（AC-12） ----------


def test_ac12_no_second_copy_of_labels():
    """后端源码里不能再写一份"键值 → 中文名"的映射。"""
    root = Path(__file__).parents[2] / "app"
    names = {(x.value, x.label) for t in TYPES for x in t.items}
    found = []
    for path in root.rglob("*.py"):
        if path.name == "dict_defaults.py":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Dict):
                continue
            pairs = {
                (k.value if isinstance(k, ast.Constant) else k.id, v.value)
                for k, v in zip(node.keys, node.values, strict=True)
                if isinstance(k, ast.Constant | ast.Name) and isinstance(v, ast.Constant)
            }
            if len(pairs & names) >= 2:
                found.append((str(path.relative_to(root)), node.lineno))
    assert not found, found
