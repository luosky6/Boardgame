"""S35 §4.5 结算照片：谁能看、什么能传、附加信息去掉、删除时一起删（S35-AC-20、22、23）。"""

import base64
import uuid

import pytest
from sqlalchemy import func, select

from app.core.db import UnitOfWork
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅 USER_DELETED
from app.gam.models import MatchPhoto
from app.gam.schemas import MatchIn
from app.gam.service import match_photos, matches
from app.gam.service.match_photos import PHOTO_BYTES, strip_metadata
from tests.gam.helpers import make_copy, make_world
from tests.plt.helpers import client
from tests.ses.helpers import customer, error

HEAD = "data:image/jpeg;base64,"


def seg(mark: int, body: bytes) -> bytes:
    return bytes([0xFF, mark]) + (len(body) + 2).to_bytes(2, "big") + body


SCAN = seg(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\x12\xff\x00\x34\xff\xd0\x56"
KEEP = seg(0xE0, b"JFIF\x00"), seg(0xDB, b"\x00" * 65), seg(0xEE, b"Adobe")
RAW = (
    b"\xff\xd8"
    + KEEP[0]
    + seg(0xE1, b"Exif\x00\x00GPS-SECRET \xff\xd9")
    + KEEP[1]
    + seg(0xFE, b"COMMENT-SECRET")
    + KEEP[2]
    + SCAN
    + seg(0xE2, b"MID-SECRET")
    + SCAN
    + b"\xff\xd9"
    + b"TAIL-SECRET"
)
CLEAN = b"\xff\xd8" + b"".join(KEEP) + SCAN + SCAN + b"\xff\xd9"


def url(raw: bytes, head: str = HEAD) -> str:
    return head + base64.b64encode(raw).decode()


PHOTO = url(RAW)


def test_strip_metadata() -> None:
    """S35-AC-23：拍摄地点、备注、结尾多余内容都去掉，图像数据不变。"""
    assert strip_metadata(RAW) == CLEAN and strip_metadata(CLEAN) == CLEAN
    no_scan = b"\xff\xd8" + KEEP[0] + b"\xff\xd9"
    for bad in (b"", b"\xff\xd8", RAW[:40], CLEAN[:-2], b"\x89PNG" + RAW, no_scan):
        with pytest.raises(ValueError):
            strip_metadata(bad)


async def count() -> int:
    async with UnitOfWork() as s:
        return await s.scalar(select(func.count()).select_from(MatchPhoto)) or 0


@pytest.mark.asyncio
async def test_only_recorder_and_only_jpeg() -> None:
    """S35-AC-20、22：只有记录人能传、看、删；格式和大小有限制；胜率只算有照片的。"""
    title, _, _ = await make_copy(await make_world())
    alice, dave = await customer("alice"), await customer("dave")
    ids = []
    for result in ("WIN", "LOSE"):
        async with UnitOfWork() as s:
            data = MatchIn(title_id=title.id, players=2, result=result)
            ids.append((await matches.record(s, alice.user_id, data)).id)  # type: ignore[arg-type]
    path = f"/api/v1/gam/me/matches/{ids[0]}/photo"
    async with client(alice) as c:
        assert (await c.get(path)).status_code == 404
        for bad in (url(b"\x89PNG"), url(RAW, "data:image/png;base64,"), HEAD + "不是图片"):
            r = await c.put(path, json={"data_url": bad})
            assert r.status_code == 422 and r.json()["code"] == "GAM_PHOTO_FORMAT"
        big = b"\xff\xd8" + SCAN + b"\x00" * PHOTO_BYTES + b"\xff\xd9"
        assert (await c.put(path, json={"data_url": url(big)})).json()["code"] == "GAM_PHOTO_SIZE"
        assert (await c.get("/api/v1/gam/me/matches")).json()["stats"]["decided"] == 0
        for _ in range(2):  # 重复提交结果相同
            assert (await c.put(path, json={"data_url": PHOTO})).status_code == 204
        assert (await c.get(path)).json()["data_url"] == url(CLEAN)
        got = (await c.get("/api/v1/gam/me/matches")).json()
        assert (got["stats"]["total"], got["stats"]["decided"], got["stats"]["win_rate"]) == (
            2,
            1,
            1.0,
        )
        assert sorted((m["has_photo"], m["counted"]) for m in got["items"]) == [
            (False, False),
            (True, True),
        ]
    async with client(dave) as c:
        assert (await c.get(path)).status_code == 404
        assert (await c.put(path, json={"data_url": PHOTO})).status_code == 404
        assert (await c.delete(path)).status_code == 404
    assert await count() == 1
    async with client(alice) as c:
        assert (await c.delete(path)).status_code == 204
    assert await count() == 0


@pytest.mark.asyncio
async def test_photo_goes_with_match_and_account() -> None:
    """删除对局、注销账号时照片一起删；删掉的对局不能再传。"""
    title, _, _ = await make_copy(await make_world())
    alice = await customer("alice")
    uid: uuid.UUID = alice.user_id  # type: ignore[assignment]
    ids = []
    for _ in range(2):
        async with UnitOfWork() as s:
            m = await matches.record(s, uid, MatchIn(title_id=title.id, players=2))
            await match_photos.put(s, uid, m.id, PHOTO)
            ids.append(m.id)
    async with UnitOfWork() as s:
        await matches.leave(s, uid, ids[0])
    assert await count() == 1

    async def again() -> None:
        async with UnitOfWork() as s:
            await match_photos.put(s, uid, ids[0], PHOTO)

    assert (await error(again())).status_code == 404
    async with UnitOfWork() as s:
        await matches.delete_user(s, uid)
    assert await count() == 0
