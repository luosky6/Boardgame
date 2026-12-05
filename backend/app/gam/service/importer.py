"""批量导入（S3 spec §4.7）：UTF-8 CSV，一行一盒。先校验和预览，确认后整批导入。

匹配规则：
- 作品：有编号按编号，否则按"所属基础作品 + 作品名"；
- 版本：有编号按编号，否则按"作品 + 版本名 + 语言"；
- 库存：有编号按编号；否则有盒序号时编号为"版本编号-C<盒序号>"；两者都没有时每行都是新的一盒。
已存在的作品、版本、库存不会被修改。
"""

import csv
import hashlib
import io
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.auth import Principal
from app.core.errors import AppError
from app.core.ids import new_id
from app.core.store import current_store_id
from app.gam import codes
from app.gam.models import (
    BASE,
    EXPANSION,
    MECHANIC,
    STAFF_TAG,
    Asset,
    GameEdition,
    GameTitle,
    ImportBatch,
    TitleTerm,
    VocabularyTerm,
)
from app.gam.schemas import ImportIn, ImportIssue, ImportReport, ImportResult
from app.gam.service.copies import add_copy
from app.plt.service import audit, events
from app.str import service as str_service

COLUMNS = [
    "作品名",
    "所属基础作品",
    "作品编号",
    "版本名",
    "语言",
    "出版社",
    "版本编号",
    "库存编号",
    "盒序号",
    "人数下限",
    "人数上限",
    "时长",
    "难度",
    "机制",
    "推荐标签",
    "归属货架层",
    "备注",
    "别名",
    "封面图链接",
    "规则简介",
]
REQUIRED = ["作品名", "版本名", "语言"]
MAX_ROWS = 5000


def template() -> str:
    example = [
        "示例作品",
        "",
        "",
        "中文版",
        "中文",
        "示例出版社",
        "",
        "",
        "1",
        "2",
        "4",
        "60",
        "2",
        "",
        "",
        "R001-L01",
        "",
        "",
        "",
        "",
    ]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(COLUMNS)
    w.writerow(example)
    return "﻿" + buf.getvalue()


# ---------- 计划 ----------


@dataclass
class TitlePlan:
    key: str
    name: str
    base_key: str | None
    code: str | None
    existing: GameTitle | None = None
    attrs: dict[str, object] = field(default_factory=dict)
    term_ids: list[uuid.UUID] = field(default_factory=list)
    line: int = 0


@dataclass
class EditionPlan:
    key: str
    title_key: str
    name: str
    language: str
    publisher: str | None
    code: str | None
    existing: GameEdition | None = None


@dataclass
class CopyPlan:
    line: int
    edition_key: str
    code: str | None
    box_no: int | None
    shelf_id: uuid.UUID | None
    note: str | None


@dataclass
class Plan:
    rows: int = 0
    titles: dict[str, TitlePlan] = field(default_factory=dict)
    editions: dict[str, EditionPlan] = field(default_factory=dict)
    copies: list[CopyPlan] = field(default_factory=list)
    matched_copies: int = 0
    errors: list[ImportIssue] = field(default_factory=list)
    warnings: list[ImportIssue] = field(default_factory=list)

    def report(self) -> ImportReport:
        return ImportReport(
            rows=self.rows,
            new_titles=sum(1 for t in self.titles.values() if t.existing is None),
            new_editions=sum(1 for e in self.editions.values() if e.existing is None),
            new_copies=len(self.copies),
            matched_copies=self.matched_copies,
            errors=self.errors,
            warnings=self.warnings,
        )


class _RowError(Exception):
    pass


def _int(row: dict[str, str], col: str, lo: int, hi: int) -> int:
    raw = row.get(col, "").strip()
    try:
        v = int(raw)
    except ValueError:
        raise _RowError(f"「{col}」应为整数，实际为「{raw}」") from None
    if not lo <= v <= hi:
        raise _RowError(f"「{col}」应在 {lo}~{hi} 之间，实际为 {v}")
    return v


def _split(raw: str) -> list[str]:
    return [x.strip() for x in raw.split("|") if x.strip()]


async def _load_context(session: AsyncSession) -> dict[str, object]:
    store_id = current_store_id()
    titles = list(await session.scalars(select(GameTitle).where(GameTitle.store_id == store_id)))
    editions = list(
        await session.scalars(select(GameEdition).where(GameEdition.store_id == store_id))
    )
    asset_codes = set(await session.scalars(select(Asset.code).where(Asset.store_id == store_id)))
    terms = list(
        await session.scalars(select(VocabularyTerm).where(VocabularyTerm.store_id == store_id))
    )
    shelves = await str_service.list_shelves(session)
    return {
        "titles": titles,
        "editions": editions,
        "asset_codes": asset_codes,
        "terms": terms,
        "shelves": shelves,
    }


async def build_plan(session: AsyncSession, data: ImportIn) -> Plan:
    plan = Plan()
    content = data.content.lstrip("﻿")
    reader = csv.DictReader(io.StringIO(content))
    header = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        plan.errors.append(ImportIssue(line=1, message=f"缺少列：{'、'.join(missing)}"))
        return plan
    unknown = [h for h in header if h and h not in COLUMNS]
    if unknown:
        plan.warnings.append(ImportIssue(line=1, message=f"忽略未知的列：{'、'.join(unknown)}"))

    ctx = await _load_context(session)
    titles: list[GameTitle] = ctx["titles"]  # type: ignore[assignment]
    editions: list[GameEdition] = ctx["editions"]  # type: ignore[assignment]
    asset_codes: set[str] = ctx["asset_codes"]  # type: ignore[assignment]
    terms: list[VocabularyTerm] = ctx["terms"]  # type: ignore[assignment]
    shelf_list = ctx["shelves"]
    title_by_code = {t.code: t for t in titles}
    title_by_id = {t.id: t for t in titles}
    title_by_name = {
        (title_by_id[t.base_title_id].name if t.base_title_id else None, t.name): t for t in titles
    }
    edition_by_code = {e.code: e for e in editions}
    edition_by_key = {(e.title_id, e.name, e.language): e for e in editions}
    term_by_name = {(t.kind, t.name): t for t in terms}
    shelf_by_code = {s.code: s for s in shelf_list}  # type: ignore[attr-defined]

    raw_rows: list[tuple[int, dict[str, str]]] = []
    for i, r in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "").strip() for k, v in r.items() if k}
        if any(row.values()):
            raw_rows.append((i, row))
    plan.rows = len(raw_rows)
    if plan.rows == 0:
        plan.errors.append(ImportIssue(line=1, message="文件里没有数据行"))
        return plan
    if plan.rows > MAX_ROWS:
        plan.errors.append(ImportIssue(line=1, message=f"一次最多导入 {MAX_ROWS} 行"))
        return plan
    # 基础作品的行先处理，扩展行才能找到文件里新出现的基础作品
    raw_rows.sort(key=lambda x: (bool(x[1].get("所属基础作品")), x[0]))

    seen_copy_codes: dict[str, int] = {}
    for line, row in raw_rows:
        try:
            _plan_row(
                plan,
                line,
                row,
                title_by_code=title_by_code,
                title_by_name=title_by_name,
                edition_by_code=edition_by_code,
                edition_by_key=edition_by_key,
                asset_codes=asset_codes,
                term_by_name=term_by_name,
                shelf_by_code=shelf_by_code,
                seen_copy_codes=seen_copy_codes,
            )
        except _RowError as exc:
            plan.errors.append(ImportIssue(line=line, message=str(exc)))
    plan.errors.sort(key=lambda e: e.line)
    plan.warnings.sort(key=lambda e: e.line)
    return plan


def _plan_row(
    plan: Plan,
    line: int,
    row: dict[str, str],
    *,
    title_by_code: dict[str, GameTitle],
    title_by_name: dict[tuple[str | None, str], GameTitle],
    edition_by_code: dict[str, GameEdition],
    edition_by_key: dict[tuple[uuid.UUID, str, str], GameEdition],
    asset_codes: set[str],
    term_by_name: dict[tuple[str, str], VocabularyTerm],
    shelf_by_code: dict[str, object],
    seen_copy_codes: dict[str, int],
) -> None:
    for col in REQUIRED:
        if not row.get(col):
            raise _RowError(f"「{col}」不能为空")
    name = row["作品名"]
    base_name = row.get("所属基础作品") or None
    for col, limit in (
        ("作品名", 64),
        ("版本名", 64),
        ("语言", 32),
        ("出版社", 64),
        ("备注", 200),
        ("封面图链接", 500),
        ("规则简介", 2000),
    ):
        if len(row.get(col, "")) > limit:
            raise _RowError(f"「{col}」超过 {limit} 个字")

    # ----- 作品 -----
    base_key: str | None = None
    if base_name:
        base_key = f"B:{base_name}"
        if base_key not in plan.titles:
            existing_base = title_by_name.get((None, base_name))
            if existing_base is None or existing_base.kind != BASE:
                raise _RowError(f"找不到基础作品「{base_name}」（文件中也没有）")
            plan.titles[base_key] = TitlePlan(
                key=base_key, name=base_name, base_key=None, code=None, existing=existing_base
            )
    title_code = row.get("作品编号") or None
    tkey = f"E:{base_name}:{name}" if base_name else f"B:{name}"
    tp = plan.titles.get(tkey)
    if tp is None:
        existing = None
        if title_code and title_code in title_by_code:
            existing = title_by_code[title_code]
            if existing.name != name:
                raise _RowError(f"作品编号 {title_code} 已属于「{existing.name}」")
        elif title_code is None:
            existing = title_by_name.get((base_name, name))
        tp = TitlePlan(key=tkey, name=name, base_key=base_key, code=title_code, existing=existing)
        tp.line = line
        if existing is None:
            if title_code:
                if base_name:
                    base_plan = plan.titles[base_key]  # type: ignore[index]
                    if base_plan.existing is not None:
                        pattern = codes.expansion_re(base_plan.existing.code)
                        if not pattern.match(title_code):
                            raise _RowError(f"扩展作品编号 {title_code} 格式不对")
                elif not codes.BASE_RE.match(title_code):
                    raise _RowError(f"作品编号 {title_code} 格式不对，应形如 G0001")
            tp.attrs = {
                "min_players": _int(row, "人数下限", 1, 99),
                "max_players": _int(row, "人数上限", 1, 99),
                "duration_min": _int(row, "时长", 1, 1440),
                "difficulty": _int(row, "难度", 1, 5),
                "aliases": [a[:64] for a in _split(row.get("别名", ""))][:10],
                "cover_url": row.get("封面图链接") or None,
                "rules_summary": row.get("规则简介") or None,
            }
            if _int(row, "人数下限", 1, 99) > _int(row, "人数上限", 1, 99):
                raise _RowError("人数下限不能大于上限")
            for col, kind in (("机制", MECHANIC), ("推荐标签", STAFF_TAG)):
                for word in _split(row.get(col, "")):
                    term = term_by_name.get((kind, word))
                    if term is None or not term.active:
                        raise _RowError(f"「{col}」中的「{word}」不在词表里（或已停用）")
                    tp.term_ids.append(term.id)
        plan.titles[tkey] = tp
    elif tp.existing is None and tp.line != line:
        for col, attr in (
            ("人数下限", "min_players"),
            ("人数上限", "max_players"),
            ("时长", "duration_min"),
            ("难度", "difficulty"),
        ):
            if row.get(col) and row[col] != str(tp.attrs.get(attr)):
                plan.warnings.append(
                    ImportIssue(
                        line=line, message=f"「{name}」的「{col}」与前面的行不一致，以第一行为准"
                    )
                )
                break

    # ----- 版本 -----
    ed_name, lang = row["版本名"], row["语言"]
    ed_code = row.get("版本编号") or None
    ekey = f"{tkey}|{ed_name}|{lang}"
    ep = plan.editions.get(ekey)
    if ep is None:
        existing_ed = None
        if ed_code and ed_code in edition_by_code:
            existing_ed = edition_by_code[ed_code]
        elif ed_code is None and tp.existing is not None:
            existing_ed = edition_by_key.get((tp.existing.id, ed_name, lang))
        if (
            existing_ed is not None
            and tp.existing is not None
            and existing_ed.title_id != tp.existing.id
        ):
            raise _RowError(f"版本编号 {ed_code} 不属于作品「{name}」")
        if existing_ed is None and ed_code and tp.existing is not None:
            if not codes.edition_re(tp.existing.code).match(ed_code):
                raise _RowError(f"版本编号 {ed_code} 格式不对")
        ep = EditionPlan(
            key=ekey,
            title_key=tkey,
            name=ed_name,
            language=lang,
            publisher=row.get("出版社") or None,
            code=ed_code,
            existing=existing_ed,
        )
        plan.editions[ekey] = ep

    # ----- 库存 -----
    copy_code = row.get("库存编号") or None
    box_raw = row.get("盒序号") or ""
    box_no = _int(row, "盒序号", 1, 999) if box_raw else None
    if copy_code is None and box_no is not None and ep.existing is not None:
        copy_code = codes.copy_code(ep.existing.code, box_no)
    if copy_code is not None:
        if copy_code in seen_copy_codes:
            raise _RowError(f"库存编号 {copy_code} 与第 {seen_copy_codes[copy_code]} 行重复")
        seen_copy_codes[copy_code] = line
        if copy_code in asset_codes:
            plan.matched_copies += 1
            return
        if ep.existing is not None and not codes.copy_re(ep.existing.code).match(copy_code):
            raise _RowError(f"库存编号 {copy_code} 格式不对")
    elif box_no is not None:
        dup = f"{ekey}#{box_no}"
        if dup in seen_copy_codes:
            raise _RowError(f"盒序号 {box_no} 与第 {seen_copy_codes[dup]} 行重复")
        seen_copy_codes[dup] = line
    else:
        plan.warnings.append(
            ImportIssue(line=line, message="没有库存编号和盒序号：重复导入这一行会再建一盒")
        )
    shelf_id = None
    if shelf_code := row.get("归属货架层"):
        shelf = shelf_by_code.get(shelf_code)
        if shelf is None:
            raise _RowError(f"货架层 {shelf_code} 不存在")
        if shelf.parent_id is None:  # type: ignore[attr-defined]
            raise _RowError(f"{shelf_code} 是货架，请填写它的某一层")
        shelf_id = shelf.id  # type: ignore[attr-defined]
    plan.copies.append(
        CopyPlan(
            line=line,
            edition_key=ekey,
            code=copy_code,
            box_no=box_no,
            shelf_id=shelf_id,
            note=row.get("备注") or None,
        )
    )


# ---------- 执行 ----------


async def preview(session: AsyncSession, data: ImportIn) -> ImportReport:
    return (await build_plan(session, data)).report()


async def run_import(session: AsyncSession, data: ImportIn, *, actor: Principal) -> ImportResult:
    """整批导入：有任何错误则整批不导入（400，details 中带逐行错误）。"""
    store_id = current_store_id()
    await codes.lock(session, store_id)
    plan = await build_plan(session, data)
    report = plan.report()
    if plan.errors:
        raise AppError(
            "GAM_IMPORT_INVALID",
            f"文件有 {len(plan.errors)} 处错误，未导入",
            details={"errors": [e.model_dump() for e in plan.errors[:200]]},
        )
    now = clock.now()
    title_codes = await codes.title_codes(session, store_id)
    used = set(title_codes)

    # 作品：基础作品先建
    title_rows: dict[str, GameTitle] = {}
    for tp in sorted(plan.titles.values(), key=lambda t: t.base_key is not None):
        if tp.existing is not None:
            title_rows[tp.key] = tp.existing
            continue
        base = title_rows[tp.base_key] if tp.base_key else None
        if tp.code:
            code = tp.code
            used.add(code)
        elif base is None:
            code = codes.base_code(codes.max_number(list(used), codes.BASE_RE) + 1)
            used.add(code)
        else:
            pattern = codes.expansion_re(base.code)
            code = codes.expansion_code(base.code, codes.max_number(list(used), pattern) + 1)
            used.add(code)
        row = GameTitle(
            id=new_id(),
            store_id=store_id,
            code=code,
            kind=EXPANSION if base else BASE,
            base_title_id=base.id if base else None,
            name=tp.name,
            tutorial_links=[],
            **tp.attrs,
        )
        session.add(row)
        await session.flush()
        for tid in dict.fromkeys(tp.term_ids):
            session.add(TitleTerm(title_id=row.id, term_id=tid))
        title_rows[tp.key] = row

    # 版本
    edition_rows: dict[str, GameEdition] = {}
    ed_codes_used: dict[uuid.UUID, list[str]] = {}
    for ep in plan.editions.values():
        if ep.existing is not None:
            edition_rows[ep.key] = ep.existing
            continue
        title = title_rows[ep.title_key]
        if title.id not in ed_codes_used:
            ed_codes_used[title.id] = await codes.edition_codes(session, title.id)
        taken = ed_codes_used[title.id]
        pattern = codes.edition_re(title.code)
        if ep.code:
            if not pattern.match(ep.code):
                raise AppError("GAM_IMPORT_INVALID", f"版本编号 {ep.code} 格式不对")
            code = ep.code
        else:
            code = codes.edition_code(title.code, codes.max_number(taken, pattern) + 1)
        taken.append(code)
        row_ed = GameEdition(
            id=new_id(),
            store_id=store_id,
            title_id=title.id,
            code=code,
            name=ep.name,
            language=ep.language,
            publisher=ep.publisher,
        )
        session.add(row_ed)
        edition_rows[ep.key] = row_ed
    await session.flush()

    # 库存
    copy_used: dict[uuid.UUID, list[str]] = {}
    created_copies = 0
    for cp in plan.copies:
        edition = edition_rows[cp.edition_key]
        if edition.id not in copy_used:
            copy_used[edition.id] = await codes.asset_codes_like(
                session, store_id, edition.code + "-C"
            )
        taken = copy_used[edition.id]
        pattern = codes.copy_re(edition.code)
        if cp.code:
            code = cp.code
        elif cp.box_no is not None:
            code = codes.copy_code(edition.code, cp.box_no)
        else:
            code = codes.copy_code(edition.code, codes.max_number(taken, pattern) + 1)
        if not pattern.match(code):
            raise AppError("GAM_IMPORT_INVALID", f"第 {cp.line} 行：库存编号 {code} 格式不对")
        if code in taken:
            report.matched_copies += 1  # 新版本里按盒序号算出的编号恰好已存在（同一文件内不会出现）
            continue
        taken.append(code)
        await add_copy(session, edition, code, shelf_id=cp.shelf_id, note=cp.note, now=now)
        created_copies += 1
    await session.flush()

    batch = ImportBatch(
        id=new_id(),
        store_id=store_id,
        file_name=data.file_name,
        file_sha256=hashlib.sha256(data.content.encode()).hexdigest(),
        row_count=plan.rows,
        created_titles=report.new_titles,
        created_editions=report.new_editions,
        created_copies=created_copies,
        actor_id=actor.actor_id,
        created_at=now,
    )
    session.add(batch)
    await session.flush()
    counts = {
        "created_titles": report.new_titles,
        "created_editions": report.new_editions,
        "created_copies": created_copies,
    }
    await audit.record(
        session,
        actor=actor,
        action="gam.import",
        target_type="import_batch",
        target_id=batch.id,
        after={"file_name": data.file_name, "rows": plan.rows, **counts},
    )
    await events.publish(
        session,
        "GAME_CATALOG_IMPORTED",
        {"batch_id": str(batch.id), **counts},
        entity_refs={"batch_id": str(batch.id)},
        entity_key=f"import:{batch.id}",
        actor=actor,
    )
    return ImportResult(**{**report.model_dump(), "new_copies": created_copies}, batch_id=batch.id)
