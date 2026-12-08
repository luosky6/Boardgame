"""门店 logo：上传、读取、清除、格式校验、权限、审计。"""

import base64
import struct
import zlib

from sqlalchemy import select

from app.core.db import UnitOfWork
from app.plt.models import AuditLog
from tests.iam.helpers import make_staff
from tests.plt.helpers import client
from tests.str.helpers import make_store_with_table


def _png() -> bytes:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\x00\x00")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _url(mime: str, raw: bytes) -> dict[str, str]:
    return {"data_url": f"data:{mime};base64,{base64.b64encode(raw).decode()}"}


async def test_upload_get_clear():
    await make_store_with_table()
    _, staff = await make_staff("x")
    _, mgr = await make_staff("m", role="manager")
    png = _png()
    async with client(None) as c:
        assert (await c.get("/api/v1/str/store/logo")).status_code == 404
        r = await c.put(
            "/api/v1/str/store/logo", json=_url("image/png", png), headers={"Idempotency-Key": "a"}
        )
        assert r.status_code == 401
    async with client(staff) as c:
        r = await c.put(
            "/api/v1/str/store/logo", json=_url("image/png", png), headers={"Idempotency-Key": "a"}
        )
        assert r.status_code == 403
    async with client(mgr) as c:
        r = await c.put(
            "/api/v1/str/store/logo", json=_url("image/png", png), headers={"Idempotency-Key": "a"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["logo_url"] == "/api/v1/str/store/logo?v=1"
        assert "logo_mime" not in r.json()
        store = (await c.get("/api/v1/str/store")).json()
        assert store["logo_url"] == "/api/v1/str/store/logo?v=1"
    async with client(None) as c:
        r = await c.get("/api/v1/str/store/logo?v=1")
        assert r.status_code == 200 and r.content == png
        assert r.headers["content-type"] == "image/png"
        assert "immutable" in r.headers["cache-control"]
    async with client(mgr) as c:
        r = await c.delete("/api/v1/str/store/logo")
        assert r.status_code == 200 and r.json()["logo_url"] is None
        assert (await c.get("/api/v1/str/store/logo")).status_code == 404
    async with UnitOfWork() as s:
        logs = (
            (await s.execute(select(AuditLog).where(AuditLog.action == "str.store.logo")))
            .scalars()
            .all()
        )
    assert len(logs) == 2  # 审计只记格式和大小，不存图片


async def test_rejects_bad_files():
    await make_store_with_table()
    _, mgr = await make_staff("m", role="manager")
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
    cases = [
        ({"data_url": "not-a-data-url"}, "STR_LOGO_FORMAT"),
        (_url("image/svg+xml", svg), "STR_LOGO_TYPE"),
        (_url("image/png", svg), "STR_LOGO_TYPE"),  # 声明 png 但内容不是
        (_url("image/png", _png() + b"\x00" * (300 * 1024)), "STR_LOGO_SIZE"),
    ]
    async with client(mgr) as c:
        for i, (body, code) in enumerate(cases):
            r = await c.put(
                "/api/v1/str/store/logo", json=body, headers={"Idempotency-Key": f"b{i}"}
            )
            assert r.status_code in (400, 422), r.text
            if r.status_code == 400:
                assert r.json()["code"] == code, r.text
