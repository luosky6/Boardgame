"""IoT I0 模拟输入与影子模式（I0 spec §10：I0-AC-01~06）。

时钟冻结，每一步手动前进；观测由 app/iot/sim.py 生成，经上报接口进入。
"""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import clock
from app.core.auth import Principal
from app.core.db import UnitOfWork
from app.core.permissions import STAFF_DEFAULT_CODES
from app.gam import service as gam
from app.gam.schemas import AssetTagIssueIn
from app.iot import sim
from app.iot.models import Observation, TagState
from app.iot.schemas import DeviceIn, DeviceUpdate, IotSettings, PortIn, PortsIn, ZoneIn
from app.iot.service import binding, devices, health, ingest
from app.ops.models import ExceptionCase
from tests.gam.helpers import CLERK, MANAGER, make_copy, make_world
from tests.gam.test_placements import detail, drain, place
from tests.plt.helpers import client
from tests.ses.helpers import T0, make_tables, register

pytestmark = pytest.mark.asyncio
EPC = "E2000017221101441890ABCD"
EPC2 = "E2000017221101441890FFFF"
S = timedelta(seconds=1)


class Rig:
    def __init__(self, tables, copy, copy2, key: str, device_id: uuid.UUID) -> None:  # type: ignore[no-untyped-def]
        self.tables, self.copy, self.copy2, self.key, self.device_id = (
            tables,
            copy,
            copy2,
            key,
            device_id,
        )
        self.n = 0

    async def send(
        self, obs: list[dict[str, object]], batch: str | None = None, key: str | None = None
    ):  # type: ignore[no-untyped-def]
        self.n += 1
        async with client(None) as c:
            return await c.post(
                "/api/v1/iot/ingest",
                json={"batch_id": batch or f"b{self.n}", "observations": obs},
                headers={"X-Device-Key": key or self.key},
            )

    async def at(self, seconds: int, obs_fn=None):  # type: ignore[no-untyped-def]
        """时钟走到 T0 + seconds，并上报 obs_fn(now) 生成的观测。"""
        now = T0 + seconds * S
        clock.set_clock(clock.FrozenClock(now))
        if obs_fn is not None:
            r = await self.send(obs_fn(now))
            assert r.status_code == 200, r.text
            return r.json()
        return None


async def tag(epc: str = EPC) -> TagState:
    async with UnitOfWork() as s:
        t = await s.scalar(select(TagState).where(TagState.epc == epc))
        assert t is not None
        return t


async def suggestions(status: str | None = "OPEN"):  # type: ignore[no-untyped-def]
    async with UnitOfWork() as s:
        return await binding.list_suggestions(s, status)


async def tick() -> None:
    async with UnitOfWork() as s:
        await ingest.tick(s)


@pytest.fixture
async def rig() -> Rig:
    tables = await make_tables("T001", "T002")
    w = await make_world()
    _, _, copy = await make_copy(w, "卡坦")
    _, _, copy2 = await make_copy(w, "璀璨宝石")
    async with UnitOfWork() as s:
        await gam.issue_tag(s, copy.id, AssetTagIssueIn(kind="UHF", epc=EPC), actor=MANAGER)
        await gam.issue_tag(s, copy2.id, AssetTagIssueIn(kind="UHF", epc=EPC2), actor=MANAGER)
        made = await devices.create_device(
            s, DeviceIn(code="DEV-R001", name="一号读写器"), actor=MANAGER
        )
        z1 = await devices.create_zone(
            s,
            ZoneIn(code="Z-T001", name="一号桌", kind="TABLE", table_id=tables.ids["T001"]),
            actor=MANAGER,
        )
        z2 = await devices.create_zone(
            s,
            ZoneIn(code="Z-T002", name="二号桌", kind="TABLE", table_id=tables.ids["T002"]),
            actor=MANAGER,
        )
        await devices.set_ports(
            s,
            made.device.id,
            PortsIn(
                ports=[PortIn(port=1, zone_id=z1.id), PortIn(port=2, zone_id=z2.id)], version=1
            ),
            actor=MANAGER,
        )
    return Rig(tables, copy, copy2, made.key, made.device.id)


async def test_registry_and_auth(rig: Rig) -> None:
    """I0-AC-01：密钥只返回一次（列表里没有）；错误密钥 401；停用 403；店员不能建设备。"""
    async with client(MANAGER) as c:
        (d,) = (await c.get("/api/v1/iot/devices")).json()
        assert "key" not in d and [p["zone_code"] for p in d["ports"]] == ["Z-T001", "Z-T002"]
    r = await rig.send([], key="dk_wrong")
    assert r.status_code == 401 and r.json()["code"] == "IOT_DEVICE_KEY"
    async with UnitOfWork() as s:
        await devices.update_device(
            s, rig.device_id, DeviceUpdate(name="一号", active=False, version=2), actor=MANAGER
        )
    assert (await rig.send([])).status_code == 403
    async with client(CLERK) as c:
        r = await c.post(
            "/api/v1/iot/devices",
            json={"code": "DEV-R009", "name": "x"},
            headers={"Idempotency-Key": "d1"},
        )
        assert r.status_code == 403
        assert (await c.get("/api/v1/iot/devices")).status_code == 200  # 店员能看


async def test_ingest_replay_and_drops(rig: Rig) -> None:
    """I0-AC-02：重放只入库一次；未配置端口、时钟异常、未知标签分别计数。"""
    clock.set_clock(clock.FrozenClock(T0))
    obs = sim.reads(EPC, 1, T0, 4)
    obs += [{"port": 9, "epc": EPC, "rssi": -50, "read_at": T0.isoformat()}]
    obs += [{"port": 1, "epc": EPC, "rssi": -50, "read_at": (T0 + 5 * 60 * S).isoformat()}]
    obs += [{"port": 1, "epc": "AAAABBBBCCCC", "rssi": -50, "read_at": T0.isoformat()}]
    outs = [(await rig.send(obs, batch="same")).json() for _ in range(3)]
    assert outs[0] == {
        "accepted": 5,
        "dropped_port": 1,
        "dropped_clock": 1,
        "unknown_tags": 1,
        "replay": False,
    }
    assert outs[1] == {**outs[0], "replay": True} == outs[2]
    async with UnitOfWork() as s:
        assert len(list(await s.scalars(select(Observation)))) == 5
    big = [{"port": 1, "epc": EPC, "rssi": -50, "read_at": T0.isoformat()}] * 501
    assert (await rig.send(big)).status_code == 422


async def test_inference_states(rig: Rig) -> None:
    """I0-AC-03：候选 → 满 20 秒确认；串读不确定；60 秒没读到 MISSING；都不改在桌记录和库存状态。"""
    await rig.at(0, lambda t: sim.place(EPC, 1, t, neighbor=2))
    t = await tag()
    assert t.state == "CANDIDATE" and {e["zone_code"] for e in t.evidence} == {"Z-T001", "Z-T002"}
    await rig.at(10, lambda t: sim.place(EPC, 1, t))
    assert (await tag()).state == "CANDIDATE"
    await rig.at(21, lambda t: sim.place(EPC, 1, t))
    t = await tag()
    assert t.state == "CONFIRMED" and t.confirmed_zone_id is not None
    await rig.at(30, lambda t: sim.crosstalk(EPC, 1, 2, t))
    t = await tag()
    assert t.state == "UNCERTAIN" and t.confirmed_zone_id is not None  # 保留上次确认
    await rig.at(80)
    await tick()
    assert (await tag()).state == "UNCERTAIN"  # 最后读到在 30 秒，未满 60 秒
    await rig.at(95)
    await tick()
    t = await tag()
    assert t.state == "MISSING" and t.confirmed_zone_id is None
    d = await detail(rig.copy.id)
    assert d.status == "ON_SHELF" and d.table_id is None  # 观测从不改业务状态


async def test_shadow_suggestions(rig: Rig) -> None:
    """I0-AC-04：开台的桌确认后一条建议，不重复；手工登记后过期；没开台不生成；OFF 不生成。"""
    await register(rig.tables.ids["T001"])
    for sec in (0, 10, 21, 30):
        await rig.at(sec, lambda t: sim.place(EPC, 1, t) + sim.place(EPC2, 2, t))
    (sug,) = await suggestions()  # 二号桌没开台：璀璨宝石没有建议
    assert (sug.copy_id, sug.table_code, sug.zone_code) == (rig.copy.id, "T001", "Z-T001")
    assert (await tag(EPC2)).state == "CONFIRMED"
    await place(rig.copy.id, rig.tables.ids["T001"])  # 店员手工登记了
    await rig.at(40)
    await tick()
    assert await suggestions() == []
    assert (await suggestions("EXPIRED"))[0].close_reason == "已经登记在这张桌"
    # 关掉影子模式：确认到桌也不生成
    async with UnitOfWork() as s:
        await devices.put_settings(s, IotSettings(binding_mode="OFF"), actor=MANAGER)
    await register(rig.tables.ids["T002"])
    for sec in (200, 210, 221):
        await rig.at(sec, lambda t: sim.place(EPC2, 1, t))
    assert (await tag(EPC2)).state == "CONFIRMED" and await suggestions() == []


async def test_accept_dismiss_stats(rig: Rig) -> None:
    """I0-AC-05：登记 → 在桌、ACCEPTED；再处理 409；忽略（误读）；没有登记权限 403；统计。"""
    await register(rig.tables.ids["T001"])
    for sec in (0, 21):
        await rig.at(sec, lambda t: sim.place(EPC, 1, t) + sim.place(EPC2, 1, t, neighbor=2))
    a, b = sorted(await suggestions(), key=lambda x: x.title_name)
    no_place = Principal(
        actor_type="USER",
        actor_id="viewer",
        staff_id=uuid.uuid4(),
        role_code="custom",
        permissions=frozenset({"iot.view"}),
    )
    async with client(no_place) as c:
        r = await c.post(
            f"/api/v1/iot/suggestions/{a.id}/accept", headers={"Idempotency-Key": "a0"}
        )
        assert r.status_code == 403
    async with client(CLERK) as c:
        r = await c.post(
            f"/api/v1/iot/suggestions/{a.id}/accept", headers={"Idempotency-Key": "a1"}
        )
        assert r.status_code == 200 and r.json()["status"] == "ACCEPTED"
        r = await c.post(
            f"/api/v1/iot/suggestions/{a.id}/accept", headers={"Idempotency-Key": "a2"}
        )
        assert r.status_code == 409 and r.json()["code"] == "IOT_SUGGESTION_CLOSED"
        r = await c.post(
            f"/api/v1/iot/suggestions/{b.id}/dismiss",
            json={"reason": "其实在隔壁桌", "misread": True},
            headers={"Idempotency-Key": "a3"},
        )
        assert r.status_code == 200 and r.json()["misread"]
        st = (await c.get(f"/api/v1/iot/shadow-stats?start={T0.date()}&end={T0.date()}")).json()
    assert (st["suggested"], st["accepted"], st["dismissed"], st["misread"], st["accept_rate"]) == (
        2,
        1,
        1,
        1,
        0.5,
    )
    assert (await detail(a.copy_id)).table_id == rig.tables.ids["T001"]
    assert "iot.view" in STAFF_DEFAULT_CODES


async def test_device_offline(rig: Rig) -> None:
    """I0-AC-06：超时 → 一条设备离线异常；恢复上报自动关闭；离线不改在桌记录。"""
    await register(rig.tables.ids["T001"])
    await place(rig.copy.id, rig.tables.ids["T001"])
    await rig.at(0, lambda t: sim.place(EPC, 1, t))
    await rig.at(200)
    for _ in range(2):
        async with UnitOfWork() as s:
            await health.check(s)
    await drain()
    async with UnitOfWork() as s:
        (case,) = list(
            await s.scalars(select(ExceptionCase).where(ExceptionCase.type == "DEVICE_OFFLINE"))
        )
        assert case.status == "OPEN" and case.ref_id == rig.device_id
    async with client(MANAGER) as c:
        assert not (await c.get("/api/v1/iot/devices")).json()[0]["online"]
    await tick()
    assert (await detail(rig.copy.id)).table_id == rig.tables.ids["T001"]  # 离线、MISSING 都不解绑
    async with client(None) as c:
        assert (
            await c.post("/api/v1/iot/heartbeat", headers={"X-Device-Key": rig.key})
        ).status_code == 204
    await drain()
    async with UnitOfWork() as s:
        case = await s.scalar(select(ExceptionCase).where(ExceptionCase.type == "DEVICE_OFFLINE"))
        assert case is not None and case.status == "RESOLVED"
