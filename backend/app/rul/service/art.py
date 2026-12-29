"""讲解的图片素材（S31 §4a）。图片随讲解单元返回，没有公开地址。"""

import base64
import binascii
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.plt.service import audit
from app.rul.layout import art_names
from app.rul.models import RuleArt, RuleKb
from app.rul.schemas import RuleArtIn, RuleArtOut

ART_BYTES, ART_MAX = 120_000, 300


def _decode(data_url: str) -> tuple[str, bytes]:
    head, _, payload = data_url.partition(",")
    mime = head.removeprefix("data:").removesuffix(";base64")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as e:
        raise AppError("RUL_ART_FORMAT", "图片格式不对，请重新选择") from e
    png = mime == "image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n")
    webp = mime == "image/webp" and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    if not (png or webp):
        raise AppError("RUL_ART_FORMAT", "只支持 PNG、WebP 图片")
    if len(raw) > ART_BYTES:
        raise AppError("RUL_ART_SIZE", "图片太大，请换一张小于 120KB 的图片")
    return mime, raw


def _out(x: RuleArt) -> RuleArtOut:
    return RuleArtOut(
        name=x.name, src=f"data:{x.mime};base64,{base64.b64encode(x.data).decode('ascii')}"
    )


async def listed(
    session: AsyncSession,
    kb: RuleKb,
    *,
    texts: tuple[str, ...] | None = None,
    names: set[str] | None = None,
) -> list[RuleArtOut]:
    """这个版本的素材；给了 texts 就只取里面用到的，给了 names 就只取这几张。"""
    q = select(RuleArt).where(RuleArt.store_id == kb.store_id, RuleArt.edition_id == kb.edition_id)
    if texts is not None:
        names = set().union(*(art_names(t) for t in texts))
    if names is not None:
        if not names:
            return []
        q = q.where(RuleArt.name.in_(names))
    return [_out(x) for x in await session.scalars(q.order_by(RuleArt.name))]


async def load_kb(session: AsyncSession, kb_id: uuid.UUID) -> RuleKb:
    kb = await session.get(RuleKb, kb_id)
    if kb is None or kb.store_id != current_store_id():
        raise NotFound("RUL_KB_NOT_FOUND", "没有这份知识库")
    return kb


async def put(
    session: AsyncSession,
    store_id: uuid.UUID,
    edition_id: uuid.UUID,
    data: RuleArtIn,
    *,
    actor: Principal,
) -> None:
    """上传或替换一张；重复提交结果相同。审计只记名称和大小。"""
    mime, raw = _decode(data.data_url)
    mine = (RuleArt.store_id == store_id, RuleArt.edition_id == edition_id)
    # 同一版本的上传排队，数量上限和同名替换才算得准
    await session.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"art:{edition_id}"))))
    x = await session.scalar(select(RuleArt).where(*mine, RuleArt.name == data.name))
    if x is None:
        count = await session.scalar(select(func.count()).select_from(RuleArt).where(*mine))
        if (count or 0) >= ART_MAX:
            raise AppError("RUL_ART_FULL", f"每个版本最多 {ART_MAX} 张图片素材")
        x = RuleArt(id=new_id(), store_id=store_id, edition_id=edition_id, name=data.name)
        session.add(x)
    x.mime, x.data, x.updated_at = mime, raw, clock.now()
    await session.flush()
    await audit.record(
        session,
        actor=actor,
        action="rul.art.put",
        target_type="rule_art",
        target_id=str(x.id),
        after={"edition_id": str(edition_id), "name": data.name, "bytes": len(raw)},
    )


async def drop(session: AsyncSession, kb: RuleKb, name: str, *, actor: Principal) -> None:
    x = await session.scalar(
        select(RuleArt).where(
            RuleArt.store_id == kb.store_id,
            RuleArt.edition_id == kb.edition_id,
            RuleArt.name == name,
        )
    )
    if x is None:
        raise NotFound("RUL_ART_NOT_FOUND", "没有这张图片素材")
    await session.delete(x)
    await audit.record(
        session,
        actor=actor,
        action="rul.art.drop",
        target_type="rule_art",
        target_id=str(x.id),
        before={"edition_id": str(kb.edition_id), "name": name, "bytes": len(x.data)},
    )
