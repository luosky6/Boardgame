"""工作台上传的文件（S27d plan §6）。

文件存在 AGT_FILE_DIR/<门店>/<文件编号>，原名只存在库里。类型按扩展名和文件头一起判断。
xlsx、csv 的内容由 sheets.py 读（S27e）；图片、PDF 只保存。
"""

import contextlib
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agt.models import AgtFile, AgtSession
from app.agt.service.settings import get_settings
from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings as app_settings
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id

# 扩展名 → (MIME, 文件头检查)
TYPES: dict[str, tuple[str, str]] = {
    "jpg": ("image/jpeg", "jpg"),
    "jpeg": ("image/jpeg", "jpg"),
    "png": ("image/png", "png"),
    "webp": ("image/webp", "webp"),
    "pdf": ("application/pdf", "pdf"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "zip"),
    "xls": ("application/vnd.ms-excel", "ole"),
    "csv": ("text/csv", "text"),
}


def _head_ok(kind: str, head: bytes) -> bool:
    if kind == "jpg":
        return head.startswith(b"\xff\xd8\xff")
    if kind == "png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if kind == "pdf":
        return head.startswith(b"%PDF")
    if kind == "zip":
        return head.startswith(b"PK\x03\x04")
    if kind == "ole":
        return head.startswith(b"\xd0\xcf\x11\xe0")
    # csv：不能有空字节，前面能按 UTF-8 或 GBK 解出来（截断处可能切在多字节中间）
    if b"\x00" in head:
        return False
    for enc in ("utf-8", "gbk"):
        try:
            head[:-4].decode(enc)
            return True
        except UnicodeDecodeError:
            continue
    return False


def _root() -> Path:
    return Path(app_settings().agt_file_dir) / str(current_store_id())


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


class BadFile(AppError):
    status_code = 422


async def upload(
    session: AsyncSession,
    sid: uuid.UUID,
    principal: Principal,
    *,
    name: str,
    body: AsyncIterator[bytes],
) -> AgtFile:
    """边收边写到临时文件，超过大小上限立刻停；文件头不符就删掉。"""
    from app.agt.service.workbench import own  # noqa: PLC0415  workbench 也依赖本模块

    await own(session, sid, principal)
    name = Path(name.replace("\\", "/")).name.strip()[:120]
    ext = _ext(name)
    if not name or ext not in TYPES:
        raise BadFile("AGT_FILE_TYPE", "只能上传 jpg、png、webp、pdf、xlsx、xls、csv")
    mime, kind = TYPES[ext]
    limit = (await get_settings(session)).wb_file_mb * 1024 * 1024
    fid = new_id()
    root = _root()
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f"{fid}.part"
    size = 0
    head = b""
    try:
        with tmp.open("wb") as f:
            async for chunk in body:
                size += len(chunk)
                if size > limit:
                    raise BadFile("AGT_FILE_TOO_BIG", f"文件不能超过 {limit // 1024 // 1024} MB")
                if len(head) < 4096:
                    head += chunk[: 4096 - len(head)]
                f.write(chunk)
        if size == 0 or not _head_ok(kind, head):
            raise BadFile("AGT_FILE_TYPE", "文件内容和扩展名对不上")
        tmp.rename(root / str(fid))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    now = clock.now()
    keep = (await get_settings(session)).wb_keep_days
    row = AgtFile(
        id=fid,
        store_id=current_store_id(),
        session_id=sid,
        owner_staff_id=principal.staff_id,
        name=name,
        mime=mime,
        size=size,
        path=str(fid),
        created_at=now,
        expires_at=now + timedelta(days=keep),
    )
    session.add(row)
    await session.flush()
    return row


async def list_files(session: AsyncSession, sid: uuid.UUID) -> list[AgtFile]:
    return list(
        await session.scalars(
            select(AgtFile).where(AgtFile.session_id == sid).order_by(AgtFile.created_at)
        )
    )


async def mine(session: AsyncSession, fid: uuid.UUID, principal: Principal) -> AgtFile:
    row = await session.get(AgtFile, fid)
    if (
        row is None
        or row.store_id != current_store_id()
        or row.owner_staff_id != principal.staff_id
    ):
        raise NotFound("AGT_FILE_NOT_FOUND", "文件不存在")
    return row


def path_of(row: AgtFile) -> Path:
    return _root() / row.path


async def remove(session: AsyncSession, row: AgtFile) -> None:
    await session.delete(row)
    with contextlib.suppress(OSError):
        path_of(row).unlink(missing_ok=True)


async def drop_session(session: AsyncSession, sid: uuid.UUID) -> None:
    """删会话时一起删它的文件。"""
    for row in await list_files(session, sid):
        await remove(session, row)


async def purge(session: AsyncSession) -> int:
    """过了保留期的文件和会话（会话按最后使用时间）。"""
    now = clock.now()
    n = 0
    for row in await session.scalars(
        select(AgtFile).where(AgtFile.store_id == current_store_id(), AgtFile.expires_at < now)
    ):
        await remove(session, row)
        n += 1
    keep = (await get_settings(session)).wb_keep_days
    old = list(
        await session.scalars(
            select(AgtSession.id).where(
                AgtSession.store_id == current_store_id(),
                AgtSession.last_used_at < now - timedelta(days=keep),
            )
        )
    )
    from app.agt.service import workbench  # noqa: PLC0415  workbench 也依赖本模块

    for sid in old:
        await workbench.drop(session, sid)
    return n
