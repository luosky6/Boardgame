"""规则来源（S27f，AGT-11）：店长在工作台确认后逐个保存；下载 PDF 或只登记链接。

同一款作品的同一网址只有一份（唯一约束）；重复保存返回已有的那份，不重复下载。
"""

import asyncio
import contextlib
import ipaddress
import logging
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import UnitOfWork
from app.core.errors import AppError, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.rul.adapters import download
from app.rul.models import RuleSource
from app.rul.schemas import RuleSourceIn, RuleSourceOut

log = logging.getLogger(__name__)

URL_MAX = 1000
# 不能当作来源的网站（含子域名）：文档分享站、第三方整理站是 D 级；BGG 不读（rules-assistant §2）
BLOCKED_SITES = (
    "boardgamegeek.com",
    "scribd.com",
    "studocu.com",
    "coursehero.com",
    "pdfcoffee.com",
    "yumpu.com",
    "manualslib.com",
    "ultraboardgames.com",
    "whogoesfirst.fun",
    "fandom.com",
    "wenku.baidu.com",
    "docin.com",
    "doc88.com",
    "book118.com",
    "renrendoc.com",
    "taodocs.com",
    "cunlema.cn",
    "zhibinai.cn",
)
MESSAGES = {
    "BLOCKED": "这个网址不能由服务器下载，请自己打开链接核对",
    "UNREACHABLE": "没有下载到，可能是网站连不上；可以再试，或自己打开链接下载",
    "GONE": "链接已经失效，没有保存；可以让助手再找，或自己到官网查找",
    "TOO_BIG": f"文件超过 {download.MAX_BYTES // 1024 // 1024} MB，没有保存",
    "NOT_PDF": "这个网址给出的不是 PDF 文件，没有保存；可以改成只登记链接",
}


class BadSource(AppError):
    status_code = 422


def clean_url(url: str) -> str | None:
    """统一写法（去掉 # 后面的部分，主机名小写），用来比较和去重；不是普通网址时返回 None。"""
    try:
        p = urlsplit(url.strip())
        host, port = p.hostname, p.port
    except ValueError:
        return None
    if p.scheme.lower() not in ("http", "https") or not host or p.username is not None:
        return None
    if any(c.isspace() or ord(c) < 32 for c in url.strip()) or "\\" in url:
        return None
    if port not in (None, 80 if p.scheme.lower() == "http" else 443):
        return None
    with contextlib.suppress(ValueError):
        ipaddress.ip_address(host)
        return None  # 直接写地址的不是官方网站
    if "." not in host.strip("."):
        return None  # localhost 和内部主机名
    out = urlunsplit((p.scheme.lower(), host, p.path or "/", p.query, ""))
    return out if len(out) <= URL_MAX else None


def site_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


def blocked_site(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return any(host == d or host.endswith("." + d) for d in BLOCKED_SITES)


async def gone_links(urls: list[str]) -> set[str]:
    """已经失效的链接（出卡片前先探一下，搜索结果里常有改版后的旧链接）。"""
    got = await asyncio.gather(*(download.link_gone(u) for u in urls))
    return {u for u, gone in zip(urls, got, strict=True) if gone}


def _root() -> Path:
    return Path(get_settings().agt_file_dir) / str(current_store_id()) / "rules"


def _path(sid: uuid.UUID) -> Path:
    return _root() / str(sid)


async def _out(session: AsyncSession, rows: list[RuleSource]) -> list[RuleSourceOut]:
    names = await gam.title_names(session, [r.title_id for r in rows]) if rows else {}
    return [
        RuleSourceOut(
            id=r.id,
            title_id=r.title_id,
            title=names.get(r.title_id, ""),
            kind=r.kind,
            level=r.level,
            name=r.name,
            url=r.url,
            publisher=r.publisher,
            language=r.language,
            version=r.version,
            license=r.license,
            basis=r.basis,
            size=r.size,
            created_at=r.created_at,
        )
        for r in rows
    ]


async def list_sources(
    session: AsyncSession, title_id: uuid.UUID | None = None
) -> list[RuleSourceOut]:
    q = select(RuleSource).where(RuleSource.store_id == current_store_id())
    if title_id is not None:
        q = q.where(RuleSource.title_id == title_id)
    rows = await session.scalars(q.order_by(RuleSource.created_at.desc(), RuleSource.id))
    return await _out(session, list(rows))


async def _existing(session: AsyncSession, title_id: uuid.UUID, url: str) -> RuleSourceOut | None:
    row = await session.scalar(
        select(RuleSource).where(
            RuleSource.store_id == current_store_id(),
            RuleSource.title_id == title_id,
            RuleSource.url == url,
        )
    )
    return (await _out(session, [row]))[0] if row else None


async def save(data: RuleSourceIn, *, actor: Principal) -> RuleSourceOut:
    """自己管理事务：下载可能要几十秒，期间不占数据库连接。"""
    assert actor.staff_id is not None  # 只有店员账号有 rul.manage
    url = clean_url(data.url)
    if url is None or blocked_site(url):
        raise BadSource("RUL_SOURCE_URL", "这个网址不能作为规则来源")
    async with UnitOfWork() as s:
        if data.title_id not in await gam.title_names(s, [data.title_id]):
            raise NotFound("RUL_SOURCE_TITLE", "作品不存在")
        if old := await _existing(s, data.title_id, url):
            return old

    sid, path, saved = new_id(), None, None
    if data.download:
        path = _path(sid)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            saved = await download.fetch_rulebook(url, path)
        except download.DownloadError as e:
            raise BadSource(f"RUL_SOURCE_{e.reason}", MESSAGES[e.reason]) from e
    try:
        async with UnitOfWork() as s:
            level = "B" if data.kind == "REPLY" else "A"
            fields = data.model_dump(exclude={"url", "download"})
            added = await s.scalar(
                insert(RuleSource)
                .values(
                    id=sid,
                    store_id=current_store_id(),
                    url=url,
                    level=level,
                    size=saved.size if saved else None,
                    sha256=saved.sha256 if saved else None,
                    created_by=actor.staff_id,
                    created_at=clock.now(),
                    **fields,
                )
                .on_conflict_do_nothing()
                .returning(RuleSource.id)
            )
            if added:
                await audit.record(
                    s,
                    actor=actor,
                    action="rul.source.save",
                    target_type="rule_source",
                    target_id=sid,
                    after={
                        **data.model_dump(mode="json"),
                        "url": url,
                        "level": level,
                        "sha256": saved.sha256 if saved else None,
                    },
                )
            out = await _existing(s, data.title_id, url)
    except BaseException:
        if path:
            path.unlink(missing_ok=True)
        raise
    if not added and path:  # 另一次确认先保存了
        path.unlink(missing_ok=True)
    assert out is not None
    return out


async def _mine(session: AsyncSession, sid: uuid.UUID, *, lock: bool = False) -> RuleSource:
    row = await session.get(RuleSource, sid, with_for_update=lock)
    if row is None or row.store_id != current_store_id():
        raise NotFound("RUL_SOURCE_NOT_FOUND", "没有这份规则资料")
    return row


async def file_of(session: AsyncSession, sid: uuid.UUID) -> tuple[Path, str]:
    row = await _mine(session, sid)
    path = _path(sid)
    if row.size is None or not path.is_file():
        raise NotFound("RUL_SOURCE_NO_FILE", "这份资料没有保存文件")
    return path, f"{row.name.removesuffix('.pdf').replace('/', '-')}.pdf"


async def remove(sid: uuid.UUID, *, actor: Principal) -> None:
    async with UnitOfWork() as s:
        row = await _mine(s, sid, lock=True)
        await audit.record(
            s,
            actor=actor,
            action="rul.source.delete",
            target_type="rule_source",
            target_id=sid,
            before={"name": row.name, "url": row.url, "sha256": row.sha256},
        )
        await s.delete(row)
    try:
        _path(sid).unlink(missing_ok=True)
    except OSError:
        log.warning("rule_source_file_left id=%s", sid)  # 记录已删，文件要手工清理
