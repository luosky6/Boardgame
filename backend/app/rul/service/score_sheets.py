"""按桌游算分（S35，GAM-18）：取计分表、计算、存成对局；店长发布和停用。

计算在 app/rul/score.py；对局归 GAM，这里算完调用它的公开接口保存。不调用模型。
"""

import base64
import binascii
import hashlib
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError, Conflict, Forbidden, NotFound
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import service as gam
from app.plt.service import audit
from app.rul import score
from app.rul.adapters.score_photo import score_photo_reader
from app.rul.models import DRAFT, PUBLISHED, RETIRED, RuleKb, RulePatch, RuleSection, ScoreSheet
from app.rul.score import BadInput, ScoreInput, ScoreResult, Sheet, SheetFile
from app.rul.score_schemas import (
    ScoreMatchIn,
    ScorePhotoIn,
    ScorePhotoOut,
    SheetCaseRow,
    SheetCite,
    SheetOut,
    SheetRow,
)
from app.rul.service import art
from app.rul.service import kb as kbs
from app.rul.service.retrieval import USABLE_PATCH, load_index
from app.rul.service.settings import get_settings
from app.ses import service as ses
from app.str import service as str_service

REVIEW, DISABLED = "REVIEW", "DISABLED"


async def available(session: AsyncSession) -> set[uuid.UUID]:
    """有已发布计分表的桌游版本。"""
    return set(
        await session.scalars(
            select(ScoreSheet.edition_id).where(
                ScoreSheet.store_id == current_store_id(), ScoreSheet.status == PUBLISHED
            )
        )
    )


# ---------- 玩家使用 ----------


async def _enter(
    session: AsyncSession,
    principal: Principal,
    edition_id: uuid.UUID | None = None,
    visit: uuid.UUID | None = None,
) -> None:
    """和规则问答一样要入座，但当天离桌后仍能把分算完（spec §7）。

    visit：给哪次到店登分，用当时的玩家编号；更早的到店只能算那次玩过的桌游（spec §4.4）。
    """
    if not (await get_settings(session)).enabled:
        raise Forbidden("RUL_DISABLED", "桌游助手没有开启")
    if principal.has("rul.ask"):
        return
    if edition_id is not None and visit is not None and principal.user_id is not None:
        kb = await _kb(session, edition_id)
        if await gam.visit(session, principal.user_id, visit, kb.title_id) is None:
            raise Forbidden("RUL_NOT_PLAYED", "只能算自己那次到店玩过的桌游")
        return
    day = await str_service.business_day(session)
    if principal.user_id is None or not await ses.was_seated(session, principal.user_id, day):
        raise Forbidden("RUL_NOT_SEATED", "入桌后才能使用桌游助手")


async def _published(session: AsyncSession, edition_id: uuid.UUID) -> ScoreSheet | None:
    return await session.scalar(
        select(ScoreSheet).where(
            ScoreSheet.store_id == current_store_id(),
            ScoreSheet.edition_id == edition_id,
            ScoreSheet.status == PUBLISHED,
        )
    )


async def _usable(session: AsyncSession, sheet_id: uuid.UUID) -> ScoreSheet:
    """在用的，或刚被新版取代、玩家填到一半的。"""
    x = await session.get(ScoreSheet, sheet_id)
    if x is None or x.store_id != current_store_id():
        raise NotFound("RUL_SHEET_NOT_FOUND", "没有这张计分表")
    if x.status == PUBLISHED or (
        x.status == RETIRED and await _published(session, x.edition_id) is not None
    ):
        return x
    raise Conflict("RUL_SHEET_OFF", "这款桌游的计分表已停用，暂时不能算分")


async def _open(
    session: AsyncSession, sheet_id: uuid.UUID, principal: Principal, visit: uuid.UUID | None
) -> ScoreSheet:
    """先查能不能用，再查计分表的状态。"""
    x = await session.get(ScoreSheet, sheet_id)
    mine = x is not None and x.store_id == current_store_id()
    await _enter(session, principal, x.edition_id if x and mine else None, visit)
    return await _usable(session, sheet_id)


async def _kb(session: AsyncSession, edition_id: uuid.UUID) -> RuleKb:
    kb = await kbs.published(session, edition_id)
    if kb is None:
        raise NotFound("RUL_SHEET_NOT_FOUND", "这款桌游暂时不能算分")
    return kb


async def _visit(session: AsyncSession, user_id: uuid.UUID) -> uuid.UUID | None:
    """现在这次到店；已经离桌的取今天最近一次。"""
    here = await ses.get_active_seat(session, user_id)
    if here:
        return here.seat_id
    seats = await ses.user_seats(session, user_id, await str_service.business_day(session))
    return seats[-1].seat_id if seats else None


async def _counts(session: AsyncSession, kb: RuleKb) -> list[int]:
    from app.rul.service import lesson as lessons

    seats = await lessons.players_of(session, kb, frozenset(lessons.ext_keys(kb)))
    return sorted(seats.counts)


async def get(
    session: AsyncSession,
    edition_id: uuid.UUID,
    *,
    principal: Principal,
    table_id: uuid.UUID | None = None,
    visit: uuid.UUID | None = None,
) -> SheetOut:
    await _enter(session, principal, edition_id, visit)
    x = await _published(session, edition_id)
    if x is None:
        raise NotFound("RUL_SHEET_NOT_FOUND", "这款桌游暂时不能算分")
    kb = await _kb(session, edition_id)
    sheet = Sheet.model_validate(x.content)
    if not principal.has("rul.ask") or table_id is None:
        seat = await ses.get_active_seat(session, principal.user_id) if principal.user_id else None
        table_id = seat.table_id if seat else None
        if principal.user_id:  # 店员自己当顾客玩时也要记到这次到店
            now = await _visit(session, principal.user_id)
            if visit not in (None, now):
                table_id = None  # 给以前的到店登分，不看现在这桌的人数和扩展
            visit = visit or now
    here = (await ses.people_at_tables(session)).get(table_id) if table_id else None
    counts = await _counts(session, kb)
    exts = await gam.expansions_on_table(session, table_id, kb.title_id) if table_id else {}
    docs = (await load_index(session, kb)).docs
    return SheetOut(
        id=x.id,
        edition_id=x.edition_id,
        seat_id=visit,
        name=sheet.name,
        mode=sheet.mode,
        win=sheet.win,
        items=sheet.items,
        ties=sheet.ties,
        tie_note=sheet.tie_note,
        end=sheet.end,
        scope=sheet.scope,
        counts=counts,
        players=here if here in counts else None,
        expansions=sorted(set(exts.values())),
        cites=[
            SheetCite(code=c, label=docs[c].label, title=docs[c].title, text=docs[c].text)
            for c in sheet.all_refs()
            if c in docs
        ],
        art=await art.listed(session, kb, names=sheet.all_art()),
        photo=score_photo_reader() is not None,
    )


def _calculate(sheet: Sheet, data: ScoreInput) -> ScoreResult:
    try:
        return score.calculate(sheet, data)
    except BadInput as e:
        raise AppError(
            "RUL_SCORE_INPUT",
            e.message,
            status_code=422,
            details={"item": e.item, "player": e.player},
        ) from None


async def calculate(
    session: AsyncSession,
    sheet_id: uuid.UUID,
    data: ScoreInput,
    *,
    principal: Principal,
    visit: uuid.UUID | None = None,
) -> ScoreResult:
    x = await _open(session, sheet_id, principal, visit)
    await _check_count(session, x, data)
    return _calculate(Sheet.model_validate(x.content), data)


async def _check_count(session: AsyncSession, x: ScoreSheet, data: ScoreInput) -> RuleKb:
    kb = await _kb(session, x.edition_id)
    if len(data.rounds[0]) not in await _counts(session, kb):
        raise AppError("RUL_SCORE_PLAYERS", "这款桌游不支持这个人数", status_code=422)
    return kb


async def save_match(
    session: AsyncSession, sheet_id: uuid.UUID, data: ScoreMatchIn, *, principal: Principal
) -> gam.MatchOut:
    """按提交的数量重新算一遍再存，不接收前端的总分。第一列是本人。"""
    x = await _open(session, sheet_id, principal, data.seat_id)
    if principal.user_id is None:
        raise Forbidden("RUL_NOT_SEATED", "登录后才能保存对局")
    kb = await _check_count(session, x, data.input)
    sheet = Sheet.model_validate(x.content)
    got = _calculate(sheet, data.input)
    if got.missing or got.ask:
        raise AppError("RUL_SCORE_UNFINISHED", "还没有填完，不能保存", status_code=422)
    if not got.ended and not data.early:
        raise AppError(
            "RUL_SCORE_NOT_ENDED", "这一局还没有结束，请确认是否提前结束", status_code=422
        )
    n = len(got.players)
    columns = [m.column for m in data.mates]
    users = [m.user_id for m in data.mates]
    if (
        len(data.labels) != n
        or any(c >= n for c in columns)
        or len(set(columns)) != len(columns)
        or len(set(users)) != len(users)
        or principal.user_id in users
    ):
        raise AppError("RUL_SCORE_PLAYERS", "玩家和得分对不上，请重新选择", status_code=422)
    detail = gam.ScoreDetail(
        items=[i.name for i in sheet.items],
        columns=[
            gam.ScoreColumn(
                label=label, parts=[v or 0 for v in p.parts], total=p.total or 0, rank=p.rank
            )
            for label, p in zip(data.labels, got.players, strict=True)
        ],
    )
    me = got.players[0]
    return await gam.record_scored(
        session,
        principal.user_id,
        gam.MatchIn(
            title_id=kb.title_id,
            players=n,
            result=me.result,
            score=me.total,
            mates=users,
            seat_id=data.seat_id,
        ),
        sheet_id=x.id,
        detail=detail,
        results={
            m.user_id: (m.column, got.players[m.column].result, got.players[m.column].total or 0)
            for m in data.mates
        },
    )


async def read_photo(
    session: AsyncSession, sheet_id: uuid.UUID, data: ScorePhotoIn, *, principal: Principal
) -> ScorePhotoOut:
    """拍照识别（预留）：接上识别之前一律不能用。识别结果只用来预先填好，由玩家核对。"""
    await _enter(session, principal)
    x = await _usable(session, sheet_id)
    reader = score_photo_reader()
    if reader is None:
        raise Conflict("RUL_PHOTO_OFF", "拍照识别还没有开放，请手动填写")
    head, _, payload = data.data_url.partition(",")
    mime = head.removeprefix("data:").removesuffix(";base64")
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as e:
        raise AppError("RUL_PHOTO_FORMAT", "照片格式不对，请重新拍一张") from e
    if mime not in ("image/jpeg", "image/png", "image/webp"):
        raise AppError("RUL_PHOTO_FORMAT", "照片格式不对，请重新拍一张")
    sheet = Sheet.model_validate(x.content)
    got = await reader.read(raw, mime, sheet)
    keys = {i.key for i in sheet.items}
    return ScorePhotoOut(
        cells={k: v for k, v in got.cells.items() if k in keys},
        unsure=[k for k in got.unsure if k in keys],
    )


# ---------- 编写和发布 ----------


async def import_sheet(session: AsyncSession, data: SheetFile, *, actor: Principal) -> ScoreSheet:
    """导入为草稿（命令行）。"""
    found = await gam.edition_by_code(session, data.edition_code)
    if found is None:
        raise NotFound("RUL_EDITION_NOT_FOUND", f"没有版本编号 {data.edition_code}")
    await kbs._lock_edition(session, found[0])
    last = await session.scalar(
        select(func.max(ScoreSheet.version_no)).where(
            ScoreSheet.store_id == current_store_id(), ScoreSheet.edition_id == found[0]
        )
    )
    x = ScoreSheet(
        id=new_id(),
        store_id=current_store_id(),
        edition_id=found[0],
        version_no=(last or 0) + 1,
        status=DRAFT,
        content=data.model_dump(mode="json", exclude={"edition_code"}),
        created_at=clock.now(),
    )
    session.add(x)
    await session.flush()
    await _audit(session, "import", x, actor)
    return x


async def _basis(session: AsyncSession, kb_id: uuid.UUID, codes: list[str]) -> dict[str, str]:
    """引用的规则条目 → 内容指纹；规则库里没有的不在结果里。"""
    rows = [
        *await session.execute(
            select(RuleSection.code, RuleSection.text).where(
                RuleSection.kb_id == kb_id, RuleSection.code.in_(codes)
            )
        ),
        *await session.execute(
            select(RulePatch.code, RulePatch.text).where(
                RulePatch.kb_id == kb_id,
                RulePatch.code.in_(codes),
                RulePatch.status.in_(USABLE_PATCH),  # 还没核对的不能当依据
            )
        ),
    ]
    return {code: hashlib.sha256(text.encode()).hexdigest()[:16] for code, text in rows}


async def _problems(
    session: AsyncSession, x: ScoreSheet, sheet: Sheet
) -> tuple[list[str], dict[str, str]]:
    kb = await kbs.published(session, x.edition_id)
    if kb is None:
        return ["这款桌游还没有已发布的规则库"], {}
    basis = await _basis(session, kb.id, sheet.all_refs())
    bad = [
        f"{i.name}：规则库里没有条目 {'、'.join(lost)}"
        for i in (*sheet.items, *sheet.ties, sheet)
        if (lost := [r for r in i.refs if r not in basis])
    ]
    return bad + score.failures(sheet), basis


async def listed(session: AsyncSession) -> list[SheetRow]:
    """后台列表：不含已被取代的旧版。"""
    out = []
    for x in await session.scalars(
        select(ScoreSheet)
        .where(ScoreSheet.store_id == current_store_id(), ScoreSheet.status != RETIRED)
        .order_by(ScoreSheet.content["name"].astext, ScoreSheet.version_no.desc())
    ):
        sheet = Sheet.model_validate(x.content)
        problems, basis = await _problems(session, x, sheet)
        out.append(
            SheetRow(
                id=x.id,
                edition_id=x.edition_id,
                name=sheet.name,
                version_no=x.version_no,
                status=x.status,  # type: ignore[arg-type]
                items=sheet.items,
                tie_note=sheet.tie_note,
                scope=sheet.scope,
                cases=[
                    SheetCaseRow(name=c.name, totals=c.expect.totals, winners=c.expect.winners)
                    for c in sheet.cases
                ],
                problems=problems,
                changed=[c for c, h in x.basis.items() if basis.get(c, h) != h],
                created_at=x.created_at,
                published_at=x.published_at,
            )
        )
    return out


async def _own(session: AsyncSession, sheet_id: uuid.UUID) -> ScoreSheet:
    x = await session.get(ScoreSheet, sheet_id)
    if x is None or x.store_id != current_store_id():
        raise NotFound("RUL_SHEET_NOT_FOUND", "没有这张计分表")
    await kbs._lock_edition(session, x.edition_id)  # 和规则库发布排队
    await session.refresh(x)
    return x


async def publish(session: AsyncSession, sheet_id: uuid.UUID, *, actor: Principal) -> None:
    """发布草稿，或在复核后恢复。依据和试算题都要通过。"""
    x = await _own(session, sheet_id)
    if x.status not in (DRAFT, REVIEW, DISABLED):
        raise Conflict("RUL_SHEET_STATE", "这张计分表已经发布，或已被新版取代")
    problems, basis = await _problems(session, x, Sheet.model_validate(x.content))
    if problems:
        raise Conflict("RUL_SHEET_PROBLEMS", problems[0], details={"problems": problems})
    old = await _published(session, x.edition_id)
    if old is not None and old.version_no > x.version_no:
        raise Conflict("RUL_SHEET_OLDER", "已经有更新的版本在用，不能换回旧版")
    if old is not None:
        old.status = RETIRED
        await session.flush()  # 先退役再发布，满足部分唯一索引
    x.status, x.basis, x.published_at = PUBLISHED, basis, clock.now()
    await _audit(session, "publish", x, actor)
    await session.flush()


async def disable(session: AsyncSession, sheet_id: uuid.UUID, *, actor: Principal) -> None:
    x = await _own(session, sheet_id)
    if x.status not in (PUBLISHED, REVIEW):
        raise Conflict("RUL_SHEET_STATE", "只有在用的计分表可以停用")
    x.status = DISABLED
    await _audit(session, "disable", x, actor)
    await session.flush()


async def recheck(session: AsyncSession, kb: RuleKb, *, actor: Principal) -> None:
    """规则库发布新版时：引用的条目改了或没有了，计分表停下来等店长复核。"""
    x = await _published(session, kb.edition_id)
    if x is None or await _basis(session, kb.id, list(x.basis)) == x.basis:
        return
    x.status = REVIEW
    await _audit(session, "review", x, actor)


async def _audit(session: AsyncSession, what: str, x: ScoreSheet, actor: Principal) -> None:
    await audit.record(
        session,
        actor=actor,
        action=f"rul.sheet.{what}",
        target_type="score_sheet",
        target_id=str(x.id),
        after={"edition_id": str(x.edition_id), "version_no": x.version_no, "status": x.status},
    )
