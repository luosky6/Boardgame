"""S23 收尾：外部因素报表、工作记录的最长日期范围可配置（S23-AC-11、AC-12）。"""

from datetime import date, timedelta

from app.core.db import UnitOfWork
from app.dat.schemas import DatSettings
from app.dat.service import external, tracking
from app.ops.schemas import OpsSettings
from app.ops.service import settings as ops_settings
from app.ops.service import work
from tests.plt.helpers import client
from tests.ses.helpers import error, make_tables
from tests.txn.helpers import MANAGER

DAY = date(2026, 12, 5)


async def test_s23_ac11_external_report_range():
    async with UnitOfWork() as s:
        # 无配置版本：默认 366 天
        assert (await tracking.get_settings(s)).external_report_max_days == 366
        await external.list_weather(s, DAY, DAY + timedelta(days=365))
        e = await error(external.report(s, DAY, DAY + timedelta(days=366)))
        assert e.code == "DAT_RANGE" and e.details == {"limit": 366}
    async with UnitOfWork() as s:
        await tracking.put_settings(s, DatSettings(external_report_max_days=10), actor=MANAGER)
    async with UnitOfWork() as s:
        await external.list_weather(s, DAY, DAY + timedelta(days=9))
        e = await error(external.report(s, DAY, DAY + timedelta(days=10)))
        assert e.code == "DAT_RANGE" and e.details == {"limit": 10}
        e = await error(external.list_weather(s, DAY, DAY + timedelta(days=10)))
        assert e.details == {"limit": 10}
    async with client(MANAGER) as c:
        assert (await c.get("/api/v1/dat/settings")).json()["external_report_max_days"] == 10
        r = await c.get(
            "/api/v1/dat/external-report",
            params={"start": str(DAY), "end": str(DAY + timedelta(days=10))},
        )
        assert r.status_code == 400 and r.json()["code"] == "DAT_RANGE"


async def test_s23_ac12_work_report_range():
    await make_tables()
    async with UnitOfWork() as s:
        assert (await ops_settings.get_settings(s)).work_report_max_days == 31
        await work.report(s, DAY, DAY + timedelta(days=30))
        e = await error(work.report(s, DAY, DAY + timedelta(days=31)))
        assert e.code == "OPS_RANGE" and e.details == {"limit": 31}
    async with UnitOfWork() as s:
        await ops_settings.put_settings(s, OpsSettings(work_report_max_days=7), actor=MANAGER)
    async with UnitOfWork() as s:
        await work.report(s, DAY, DAY + timedelta(days=6))
        e = await error(work.report(s, DAY, DAY + timedelta(days=7)))
        assert e.code == "OPS_RANGE" and e.details == {"limit": 7}
        e = await error(work.report(s, DAY + timedelta(days=1), DAY))
        assert e.code == "OPS_RANGE"
    async with client(MANAGER) as c:
        assert (await c.get("/api/v1/ops/settings")).json()["work_report_max_days"] == 7
