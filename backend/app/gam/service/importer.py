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
from app.gam.service import import_columns
from app.gam.service.copies import add_copy
from app.plt.service import audit, events
from app.str import service as str_service

COLUMNS = import_columns.COLUMNS
REQUIRED = ["作品名", "版本名", "语言"]
MAX_ROWS = 5000

_EXAMPLES = {
    "zh": {"作品名": "示例作品", "版本名": "中文版", "语言": "中文", "出版社": "示例出版社"},
    "en": {
        "作品名": "Sample game",
        "版本名": "Chinese edition",
        "语言": "Chinese",
        "出版社": "Sample publisher",
    },
    "ja": {
        "作品名": "サンプルゲーム",
        "版本名": "中国語版",
        "语言": "中国語",
        "出版社": "サンプル出版社",
    },
}
_EXAMPLE_REST = {
    "盒序号": "1",
    "人数下限": "2",
    "人数上限": "4",
    "时长": "60",
    "难度": "2",
    "归属货架层": "R001-L01",
}


def template(lang: str = "zh") -> str:
    """CSV 模板；lang 为表头语言（zh / en / ja），其它按中文。"""
    lang = lang if lang in import_columns.LANGS else "zh"
    example = {**_EXAMPLES[lang], **_EXAMPLE_REST}
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([import_columns.display_name(c, lang) for c in COLUMNS])
    w.writerow([example.get(c, "") for c in COLUMNS])
    return "﻿" + buf.getvalue()


class _Header:
    """上传文件的表头：标准列 -> 用户写的原表头，以及文件的表头语言。"""

    def __init__(self) -> None:
        self.original: dict[str, str] = {}
        self.lang = "zh"

    def col(self, std: str) -> str:
        """报错里显示的列名：用户原表头；文件里没有这一列时用本文件语言的标准名。"""
        return self.original.get(std) or import_columns.display_name(std, self.lang)


def _detect_lang(matched: list[str]) -> str:
    """按各列表头所属的别名语言投票；同票时中文 > 英文 > 日文。"""
    votes = dict.fromkeys(import_columns.LANGS, 0)
    for header in matched:
        for lang in import_columns.langs_of(header):
            votes[lang] += 1
    return max(import_columns.LANGS, key=lambda lang: votes[lang])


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


Params = dict[str, str | int | list[str]]


class _RowError(Exception):
    def __init__(self, _code: str, _message: str, /, **params: str | int | list[str]) -> None:
        super().__init__(_message)
        self.code = _code
        self.params: Params = params


def _issue(line: int, _code: str, _message: str, /, **params: str | int | list[str]) -> ImportIssue:
    """message 是中文原文（列名为标准中文名，向后兼容）；params 里的列名是用户的原表头。"""
    return ImportIssue(line=line, message=_message, code=_code, params=params)


def _counts(row: dict[str, str], hd: _Header, col: str) -> list[int]:
    """可选的人数列表，用 | 分隔；空 = 没填。"""
    return sorted({_int({col: x}, hd, col, 1, 99) for x in _split(row.get(col, ""))})


def _int(row: dict[str, str], hd: _Header, col: str, lo: int, hi: int) -> int:
    raw = row.get(col, "").strip()
    try:
        v = int(raw)
    except ValueError:
        raise _RowError(
            "IMPORT_NOT_INTEGER", f"「{col}」应为整数，实际为「{raw}」", col=hd.col(col), raw=raw
        ) from None
    if not lo <= v <= hi:
        raise _RowError(
            "IMPORT_OUT_OF_RANGE",
            f"「{col}」应在 {lo}~{hi} 之间，实际为 {v}",
            col=hd.col(col),
            lo=lo,
            hi=hi,
            v=v,
        )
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
    reader = csv.reader(io.StringIO(content))
    header = [h.strip() for h in next(reader, [])]
    # 逐列按别名匹配（中 / 英 / 日可混用）；pos 是标准列在每行里的位置，重复的列只认第一个
    hd = _Header()
    pos: dict[str, int] = {}
    unknown: list[str] = []
    duplicate: list[str] = []
    for i, h in enumerate(header):
        if not h:
            continue
        hit = import_columns.lookup(h)
        if hit is None:
            unknown.append(h)
        elif hit[0] in pos:
            duplicate.append(h)
        else:
            pos[hit[0]] = i
            hd.original[hit[0]] = h
    hd.lang = _detect_lang(list(hd.original.values()))
    missing = [c for c in REQUIRED if c not in pos]
    if missing:
        plan.errors.append(
            _issue(
                1,
                "IMPORT_MISSING_COLUMN",
                f"缺少列：{'、'.join(missing)}",
                cols=[import_columns.display_name(c, hd.lang) for c in missing],
            )
        )
        return plan
    if unknown:
        plan.warnings.append(
            _issue(1, "IMPORT_UNKNOWN_COLUMN", f"忽略未知的列：{'、'.join(unknown)}", cols=unknown)
        )
    if duplicate:
        plan.warnings.append(
            _issue(
                1,
                "IMPORT_DUPLICATE_COLUMN",
                f"忽略重复的列（只用第一个）：{'、'.join(duplicate)}",
                cols=duplicate,
            )
        )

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
        row = {std: (r[j] if j < len(r) else "").strip() for std, j in pos.items()}
        if any(row.values()):
            raw_rows.append((i, row))
    plan.rows = len(raw_rows)
    if plan.rows == 0:
        plan.errors.append(_issue(1, "IMPORT_NO_ROWS", "文件里没有数据行"))
        return plan
    if plan.rows > MAX_ROWS:
        plan.errors.append(
            _issue(1, "IMPORT_TOO_MANY_ROWS", f"一次最多导入 {MAX_ROWS} 行", n=MAX_ROWS)
        )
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
                hd,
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
            plan.errors.append(
                ImportIssue(line=line, message=str(exc), code=exc.code, params=exc.params)
            )
    plan.errors.sort(key=lambda e: e.line)
    plan.warnings.sort(key=lambda e: e.line)
    return plan


def _plan_row(
    plan: Plan,
    line: int,
    row: dict[str, str],
    hd: _Header,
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
            raise _RowError("IMPORT_EMPTY", f"「{col}」不能为空", col=hd.col(col))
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
            raise _RowError(
                "IMPORT_TOO_LONG", f"「{col}」超过 {limit} 个字", col=hd.col(col), limit=limit
            )

    # ----- 作品 -----
    base_key: str | None = None
    if base_name:
        base_key = f"B:{base_name}"
        if base_key not in plan.titles:
            existing_base = title_by_name.get((None, base_name))
            if existing_base is None or existing_base.kind != BASE:
                raise _RowError(
                    "IMPORT_BASE_NOT_FOUND",
                    f"找不到基础作品「{base_name}」（文件中也没有）",
                    name=base_name,
                )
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
                raise _RowError(
                    "IMPORT_TITLE_CODE_TAKEN",
                    f"作品编号 {title_code} 已属于「{existing.name}」",
                    code=title_code,
                    name=existing.name,
                )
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
                            raise _RowError(
                                "IMPORT_EXPANSION_CODE_FORMAT",
                                f"扩展作品编号 {title_code} 格式不对",
                                code=title_code,
                            )
                elif not codes.BASE_RE.match(title_code):
                    raise _RowError(
                        "IMPORT_TITLE_CODE_FORMAT",
                        f"作品编号 {title_code} 格式不对，应形如 G0001",
                        code=title_code,
                    )
            tp.attrs = {
                "min_players": _int(row, hd, "人数下限", 1, 99),
                "max_players": _int(row, hd, "人数上限", 1, 99),
                "best_players": _counts(row, hd, "最佳人数"),
                "skip_players": _counts(row, hd, "不支持人数"),
                "duration_min": _int(row, hd, "时长", 1, 1440),
                "difficulty": _int(row, hd, "难度", 1, 5),
                "aliases": [a[:64] for a in _split(row.get("别名", ""))][:10],
                "cover_url": row.get("封面图链接") or None,
                "rules_summary": row.get("规则简介") or None,
            }
            if tp.attrs["min_players"] > tp.attrs["max_players"]:  # type: ignore[operator]
                raise _RowError(
                    "IMPORT_PLAYERS_RANGE",
                    "人数下限不能大于上限",
                    min=hd.col("人数下限"),
                    max=hd.col("人数上限"),
                )
            lo, hi = tp.attrs["min_players"], tp.attrs["max_players"]
            skip, best = tp.attrs["skip_players"], tp.attrs["best_players"]
            for col, bad in (
                ("不支持人数", [n for n in skip if not lo < n < hi]),  # type: ignore
                ("最佳人数", [n for n in best if not lo <= n <= hi or n in skip]),  # type: ignore
            ):
                if bad:
                    raise _RowError(
                        "IMPORT_PLAYERS_RANGE",
                        f"「{col}」里的 {bad[0]} 不在支持的人数范围里",
                        min=hd.col("人数下限"),
                        max=hd.col("人数上限"),
                    )
            for col, kind in (("机制", MECHANIC), ("推荐标签", STAFF_TAG)):
                for word in _split(row.get(col, "")):
                    term = term_by_name.get((kind, word))
                    if term is None or not term.active:
                        raise _RowError(
                            "IMPORT_TERM_NOT_FOUND",
                            f"「{col}」中的「{word}」不在词表里（或已停用）",
                            col=hd.col(col),
                            word=word,
                        )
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
                    _issue(
                        line,
                        "IMPORT_ROW_MISMATCH",
                        f"「{name}」的「{col}」与前面的行不一致，以第一行为准",
                        name=name,
                        col=hd.col(col),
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
            raise _RowError(
                "IMPORT_EDITION_CODE_OWNER",
                f"版本编号 {ed_code} 不属于作品「{name}」",
                code=ed_code or "",
                name=name,
            )
        if existing_ed is None and ed_code and tp.existing is not None:
            if not codes.edition_re(tp.existing.code).match(ed_code):
                raise _RowError(
                    "IMPORT_EDITION_CODE_FORMAT", f"版本编号 {ed_code} 格式不对", code=ed_code
                )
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
    box_no = _int(row, hd, "盒序号", 1, 999) if box_raw else None
    if copy_code is None and box_no is not None and ep.existing is not None:
        copy_code = codes.copy_code(ep.existing.code, box_no)
    if copy_code is not None:
        if copy_code in seen_copy_codes:
            raise _RowError(
                "IMPORT_COPY_CODE_DUPLICATE",
                f"库存编号 {copy_code} 与第 {seen_copy_codes[copy_code]} 行重复",
                code=copy_code,
                line=seen_copy_codes[copy_code],
            )
        seen_copy_codes[copy_code] = line
        if copy_code in asset_codes:
            plan.matched_copies += 1
            return
        if ep.existing is not None and not codes.copy_re(ep.existing.code).match(copy_code):
            raise _RowError(
                "IMPORT_COPY_CODE_FORMAT", f"库存编号 {copy_code} 格式不对", code=copy_code
            )
    elif box_no is not None:
        dup = f"{ekey}#{box_no}"
        if dup in seen_copy_codes:
            raise _RowError(
                "IMPORT_BOX_DUPLICATE",
                f"盒序号 {box_no} 与第 {seen_copy_codes[dup]} 行重复",
                box=box_no,
                line=seen_copy_codes[dup],
            )
        seen_copy_codes[dup] = line
    else:
        plan.warnings.append(
            _issue(
                line,
                "IMPORT_NO_COPY_KEY",
                "没有库存编号和盒序号：重复导入这一行会再建一盒",
                copy=hd.col("库存编号"),
                box=hd.col("盒序号"),
            )
        )
    shelf_id = None
    if shelf_code := row.get("归属货架层"):
        shelf = shelf_by_code.get(shelf_code)
        if shelf is None:
            raise _RowError(
                "IMPORT_SHELF_NOT_FOUND", f"货架层 {shelf_code} 不存在", code=shelf_code
            )
        if shelf.parent_id is None:  # type: ignore[attr-defined]
            raise _RowError(
                "IMPORT_SHELF_NOT_LEVEL", f"{shelf_code} 是货架，请填写它的某一层", code=shelf_code
            )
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
