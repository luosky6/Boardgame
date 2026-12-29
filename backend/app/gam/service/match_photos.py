"""对局的结算照片（S35 spec §4.5）：只有记录人能上传、查看、删除，每局一张。

胜率、得分统计和排行只算有照片的对局（`MatchOut.counted`）；首页游玩次数不要求。
只收 JPEG，存之前去掉拍摄地点等附加信息；照片不写日志和审计。
"""

import base64
import binascii
import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import AppError, NotFound
from app.gam.models import GameMatch, MatchPhoto

PHOTO_BYTES = 400_000
_HEAD = "data:image/jpeg;base64,"


def strip_metadata(raw: bytes) -> bytes:
    """去掉 JPEG 里的附加信息段（拍摄地点、设备、备注）和图片结束后的多余内容。

    保留 APP0（JFIF）和 APP14（颜色方式），其余 APPn、COM 都去掉。结构不对就报 ValueError。
    """
    if raw[:2] != b"\xff\xd8":
        raise ValueError
    out, i, scanned = bytearray(b"\xff\xd8"), 2, False
    while True:
        while raw[i : i + 2] == b"\xff\xff":  # 段之间允许有填充
            i += 1
        if len(raw) < i + 2 or raw[i] != 0xFF:
            raise ValueError
        mark = raw[i + 1]
        if mark == 0xD9:
            if not scanned:
                raise ValueError
            return bytes(out + b"\xff\xd9")
        size = int.from_bytes(raw[i + 2 : i + 4], "big")
        end = i + 2 + size
        if size < 2 or end > len(raw):
            raise ValueError
        if not (mark == 0xFE or (0xE1 <= mark <= 0xEF and mark != 0xEE)):
            out += raw[i:end]
        i = end
        if mark == 0xDA:  # 后面是图像数据，直到下一个真正的标记
            scanned = True
            while True:
                j = raw.find(b"\xff", i)
                if j < 0 or j + 1 >= len(raw):
                    raise ValueError
                step = raw[j + 1]
                if step == 0 or 0xD0 <= step <= 0xD7:
                    out += raw[i : j + 2]
                    i = j + 2
                else:
                    out += raw[i:j]
                    i = j
                    break


def _decode(data_url: str) -> bytes:
    bad = AppError("GAM_PHOTO_FORMAT", "照片格式不对，请重新拍一张", status_code=422)
    if not data_url.startswith(_HEAD):
        raise bad
    try:
        raw = strip_metadata(base64.b64decode(data_url[len(_HEAD) :], validate=True))
    except (binascii.Error, ValueError) as e:
        raise bad from e
    if len(raw) > PHOTO_BYTES:
        raise AppError("GAM_PHOTO_SIZE", "照片太大，请重新拍一张", status_code=422)
    return raw


async def _own(session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID) -> GameMatch:
    m = await session.scalar(
        select(GameMatch)
        .where(
            GameMatch.id == match_id,
            GameMatch.created_by == user_id,
            GameMatch.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if m is None:
        raise NotFound("GAM_MATCH_NOT_FOUND", "对局不存在")
    return m


async def put(
    session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID, data_url: str
) -> None:
    """上传或替换；重复提交结果相同。"""
    await _own(session, user_id, match_id)
    values = {"data": _decode(data_url), "created_at": clock.now()}
    await session.execute(
        insert(MatchPhoto)
        .values(match_id=match_id, **values)
        .on_conflict_do_update(index_elements=["match_id"], set_=values)
    )


async def get(session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID) -> str:
    await _own(session, user_id, match_id)
    raw = await session.scalar(select(MatchPhoto.data).where(MatchPhoto.match_id == match_id))
    if raw is None:
        raise NotFound("GAM_PHOTO_NOT_FOUND", "这局没有结算照片")
    return _HEAD + base64.b64encode(raw).decode("ascii")


async def drop(session: AsyncSession, user_id: uuid.UUID, match_id: uuid.UUID) -> None:
    await _own(session, user_id, match_id)
    await remove(session, [match_id])


async def remove(session: AsyncSession, match_ids: list[uuid.UUID]) -> None:
    if match_ids:
        await session.execute(delete(MatchPhoto).where(MatchPhoto.match_id.in_(match_ids)))


async def having(session: AsyncSession, match_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """其中有结算照片的。"""
    if not match_ids:
        return set()
    return set(
        await session.scalars(select(MatchPhoto.match_id).where(MatchPhoto.match_id.in_(match_ids)))
    )
