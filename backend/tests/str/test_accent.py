"""S25 全局强调色：权限、保存、审计、编号和前端一致。"""

import re
from pathlib import Path
from typing import get_args

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from app.str.schemas import Accent
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.str.helpers import make_store_with_table

URL = "/api/v1/str/store/accent"


async def test_set_accent():
    """S25-AC-01、02"""
    await make_store_with_table()
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    async with client(None) as c:
        assert (await c.get("/api/v1/str/store")).json()["accent"] == "indigo"
    async with client(staff) as c:
        r = await c.put(URL, json={"accent": "cyan"}, headers={"Idempotency-Key": "a"})
        assert r.status_code == 403
    async with client(mgr) as c:
        version = (await c.get("/api/v1/str/store")).json()["version"]
        r = await c.put(URL, json={"accent": "#ff0000"}, headers={"Idempotency-Key": "b"})
        assert r.status_code == 422
        for key in ("c", "c", "d"):  # 重复提交、重复设置都只记一条审计
            r = await c.put(URL, json={"accent": "cyan"}, headers={"Idempotency-Key": key})
            assert r.status_code == 200 and r.json()["accent"] == "cyan"
        assert r.json()["version"] == version  # 不影响正在编辑的门店表单
    async with client(None) as c:
        assert (await c.get("/api/v1/str/store")).json()["accent"] == "cyan"
    async with UnitOfWork() as s:
        logs = list(await s.scalars(select(AuditLog).where(AuditLog.action == "str.store.accent")))
    assert [(x.before, x.after) for x in logs] == [({"accent": "indigo"}, {"accent": "cyan"})]


def test_codes_match_frontend():
    """S25-AC-04"""
    src = Path(__file__).parents[3] / "packages/design-tokens/src/accents.ts"
    codes = re.findall(r"^  (\w+): \{ brand:", src.read_text(encoding="utf-8"), re.M)
    assert tuple(codes) == get_args(Accent)
