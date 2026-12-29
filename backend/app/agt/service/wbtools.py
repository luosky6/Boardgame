"""店长工作台另加的工具（S27d plan §4）。只在工作台交给模型（Tool.workbench）。

读：设置、价格版本、预约、异常、审计。改：只出待确认卡片，浏览器确认后带卡片编号调用原接口
（原接口写审计、走幂等）。卡片做不了的事（退款、调账、权限……）用 open_page 给后台页面入口。
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

from app.agt.models import MANAGER
from app.agt.schemas import AgtSettings, Card
from app.agt.service import purchase, rulefind, rulekb, tools
from app.agt.service import settings as agt_settings
from app.agt.service.subject import Subject
from app.agt.service.tools import WORKERS, Ctx, Result, Tool, _Args, _propose
from app.core import clock
from app.core.db import UnitOfWork
from app.iam import service as iam
from app.ops import service as ops
from app.plt.service import audit, dicts, llm_price
from app.rsv import service as rsv
from app.rul import service as rul
from app.str import service as str_service
from app.txn import service as txn

# ---------- 设置 ----------

ConfigTarget = Literal["agt", "rul", "rul.basic", "llm_price", "rsv", "ops"]


@dataclass(frozen=True)
class Target:
    label: str
    permission: str
    path: str  # 原保存接口（PUT）
    schema: type[BaseModel]
    read: Callable[[Any], Awaitable[BaseModel]]


TARGETS: dict[str, Target] = {
    "agt": Target(
        "门店助手设置", "rul.manage", "/agt/settings", AgtSettings, agt_settings.get_settings
    ),
    "rul": Target(
        "规则助手设置", "rul.manage", "/rul/settings", rul.RulSettings, rul.get_rul_settings
    ),
    "rul.basic": Target(
        "基础查询设置",
        "rul.manage",
        "/rul/basic/settings",
        rul.BasicSettings,
        rul.get_basic_settings,
    ),
    "llm_price": Target(
        "模型单价", "rul.manage", "/plt/llm-price", llm_price.LlmPrice, llm_price.get_price
    ),
    "rsv": Target(
        "预约设置", "plt.config.manage", "/rsv/settings", rsv.RsvSettings, rsv.get_settings
    ),
    "ops": Target(
        "运营设置", "plt.config.manage", "/ops/settings", ops.OpsSettings, ops.get_settings
    ),
}


def may(who: Subject, permission: str) -> bool:
    if who.kind == MANAGER:
        return True
    return who.principal is not None and who.principal.has(permission)


async def current_config(target: str) -> dict[str, Any]:
    async with UnitOfWork() as s:
        return (await TARGETS[target].read(s)).model_dump(mode="json")


def _fields(schema: type[BaseModel]) -> dict[str, Any]:
    """给模型看的字段说明：类型、范围、可选值（不含标题）。"""
    out: dict[str, Any] = {}
    for name, prop in schema.model_json_schema().get("properties", {}).items():
        if name == "schema_version":
            continue
        keep = {k: prop[k] for k in ("type", "minimum", "maximum", "enum", "maxItems") if k in prop}
        if "items" in prop and "enum" in prop["items"]:
            keep["items"] = prop["items"]["enum"]
        if "description" in prop:
            keep["description"] = prop["description"]
        out[name] = keep
    return out


class ConfigArgs(_Args):
    target: ConfigTarget = Field(
        description="agt 门店助手、rul 规则助手、rul.basic 基础查询、"
        "llm_price 模型单价（微元 / 千 token）、rsv 预约、ops 运营"
    )


async def _read_config(ctx: Ctx, a: ConfigArgs) -> Result:
    t = TARGETS[a.target]
    if not may(ctx.who, t.permission):
        return Result(None, {"target": a.target}, error="DENIED")
    return Result(
        None,
        {
            "target": a.target,
            "label": t.label,
            "current": await current_config(a.target),
            "fields": _fields(t.schema),
        },
    )


class ProposeConfigArgs(ConfigArgs):
    changes: dict[str, Any] = Field(
        description="要改的字段和新值（只写要改的字段；先用 read_config 看当前值和字段说明）",
        min_length=1,
        max_length=20,
    )


async def _propose_config(ctx: Ctx, a: ProposeConfigArgs) -> Result:
    t = TARGETS[a.target]
    if not may(ctx.who, t.permission):
        return Result(None, {"target": a.target}, error="DENIED")
    before = await current_config(a.target)
    unknown = [k for k in a.changes if k not in before or k == "schema_version"]
    if unknown:
        return Result(None, {"unknown_fields": unknown}, error="INVALID")
    try:
        after = t.schema.model_validate({**before, **a.changes}).model_dump(mode="json")
    except ValidationError as e:
        msgs = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()][:5]
        return Result(None, {"problems": msgs}, error="INVALID")
    changed = [
        {"field": k, "before": before[k], "after": after[k]} for k in after if before[k] != after[k]
    ]
    if not changed:
        return Result(None, {"current": before}, error="NO_CHANGE")
    display = {"target": a.target, "label": t.label, "changes": changed}
    params = {"target": a.target, "path": t.path, "before": before, "after": after}
    return await _propose(ctx, "CONFIG", params, display)


# ---------- 价格 ----------


def _active(rows: list[Any]) -> Any:
    now = clock.now()
    return next(
        (
            r
            for r in rows
            if r.status == "PUBLISHED"
            and r.effective_from is not None
            and r.effective_from <= now
            and (r.effective_to is None or r.effective_to > now)
        ),
        None,
    )


async def _read_pricing(ctx: Ctx, _: tools.NoArgs) -> Result:
    async with UnitOfWork() as s:
        rows = await txn.list_versions(s)
    current = _active(rows)
    now = clock.now()
    # 现行和已排好的版本都要给，剩下的名额才给草稿
    live = [
        r
        for r in rows
        if r.status == "PUBLISHED" and (r.effective_to is None or r.effective_to > now)
    ]
    drafts = [r for r in rows if r.status == "DRAFT"]
    rows = live + drafts[: max(0, 6 - len(live))]
    return Result(
        None,
        {
            "unit": "分",
            "versions": [
                {
                    "version_no": r.version_no,
                    "name": r.name,
                    "status": "现行" if r is current else r.status,
                    "effective_from": r.effective_from,
                    "config": r.config.model_dump(mode="json"),
                }
                for r in rows
            ],
            "note": "改价格只能存成草稿版本，发布要到后台「规则配置 · 价格」页面",
        },
    )


class PricingDraftArgs(_Args):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] = (
        Field(description="草稿名称")
    )
    config: dict[str, Any] = Field(
        description="完整的价格配置，结构和 read_pricing 返回的 config 相同（金额单位：分）"
    )


async def _propose_pricing(ctx: Ctx, a: PricingDraftArgs) -> Result:
    try:
        body = txn.PricingVersionIn.model_validate({"name": a.name, "config": a.config})
    except ValidationError as e:
        msgs = [f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()][:5]
        return Result(None, {"problems": msgs}, error="INVALID")
    async with UnitOfWork() as s:
        rows = await txn.list_versions(s)
    active = _active(rows)
    display = {
        "name": body.name,
        "base": active.name if active else None,
        "base_config": active.config.model_dump(mode="json") if active else None,
        "config": body.config.model_dump(mode="json"),
        "note": "只保存为草稿，现行价格不变",
    }
    return await _propose(ctx, "PRICING_DRAFT", body.model_dump(mode="json"), display)


# ---------- 预约、异常、审计 ----------


class DayArgs(_Args):
    day: date | None = Field(default=None, description="营业日 YYYY-MM-DD，默认今天")


async def _reservations(ctx: Ctx, a: DayArgs) -> Result:
    async with UnitOfWork() as s:
        d = a.day or await str_service.business_day(s)
        start, end = await str_service.day_bounds(s, d)
        rows = await rsv.list_by_day(s, start, end)
    return Result(
        None,
        {
            "day": str(d),
            "reservations": [
                {
                    "start": r.start_at,
                    "end": r.end_at,
                    "party_size": r.party_size,
                    "status": r.status,
                    "table": r.held_table_code,
                    "games": [t.name for t in r.wish_titles],
                    "deposit_fen": r.deposit_fen,
                    "by_staff": r.by_staff,
                }
                for r in rows
            ],
        },
    )


async def _exceptions(ctx: Ctx, _: tools.NoArgs) -> Result:
    async with UnitOfWork() as s:
        rows = await ops.list_exceptions(s, "open")
        types = await dicts.labels(s, "ops.exception_type")
    return Result(
        None,
        {
            "exceptions": [
                {
                    "id": str(r.id),
                    "type": types.get(r.type, r.type),
                    "table": r.table_code,
                    "amount_fen": r.amount_fen,
                    "opened_at": r.opened_at,
                }
                for r in rows[:30]
            ],
            "total": len(rows),
        },
    )


class AuditArgs(_Args):
    days: int = Field(default=1, ge=1, le=30, description="最近几天")
    action: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] | None
    ) = Field(default=None, description="动作前缀，如 txn.、rul.settings")


async def _audit(ctx: Ctx, a: AuditArgs) -> Result:
    async with UnitOfWork() as s:
        rows = await audit.query(
            s, action_prefix=a.action, since=clock.now() - timedelta(days=a.days), limit=50
        )
    return Result(
        None,
        {
            "entries": [
                {
                    "at": r.occurred_at,
                    "action": r.action,
                    "target": r.target_type,
                    "by": "系统" if r.actor_type == "SYSTEM" else "员工",
                    "reason": r.reason,
                    "from_assistant": (r.request_id or "").startswith("agtcard-"),
                }
                for r in rows
            ],
            "note": "不含改前改后的原文；要看细节请到后台「审计」页面",
        },
    )


# ---------- 工单、异常 ----------


class AssignArgs(_Args):
    table: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)] = (
        Field(description="桌号")
    )
    staff: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)] = (
        Field(description="店员显示名")
    )
    type: tools.TicketKind | None = Field(default=None, description="工单类型")


async def _open_tickets(ctx: Ctx, table: str, type_: str | None) -> list[Any]:
    assert ctx.who.principal is not None
    async with UnitOfWork() as s:
        rows = await ops.list_tickets(s, "open", viewer=ctx.who.principal)
    want = table.upper()
    return [
        r
        for r in rows
        if r.status in ("OPEN", "CLAIMED")
        and (r.table_code or "").upper() == want
        and (type_ is None or r.type == type_)
    ]


async def _propose_assign(ctx: Ctx, a: AssignArgs) -> Result:
    hits = await _open_tickets(ctx, a.table, a.type)
    if not hits:
        return Result(None, {"found": False}, error="NOT_FOUND")
    if len(hits) > 1:
        return Result(None, {"types": sorted({r.type for r in hits})}, error="AMBIGUOUS")
    async with UnitOfWork() as s:
        staff = [x for x in await iam.list_staff(s) if x.status == "ACTIVE"]
    who = [x for x in staff if x.display_name == a.staff]
    if len(who) != 1:
        return Result(None, {"staff": [x.display_name for x in staff]}, error="STAFF_NOT_FOUND")
    r = hits[0]
    display = {
        "type": r.type,
        "table": r.table_code,
        "staff": who[0].display_name,
        "waiting_minutes": tools._mins(r.created_at),
    }
    params = {"ticket_id": r.id, "staff_id": who[0].id}
    return await _propose(ctx, "ASSIGN_TICKET", params, display)


class CompleteArgs(_Args):
    table: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)] = (
        Field(description="桌号")
    )
    type: tools.TicketKind | None = Field(default=None, description="工单类型")


async def _propose_complete(ctx: Ctx, a: CompleteArgs) -> Result:
    hits = await _open_tickets(ctx, a.table, a.type)
    if not hits:
        return Result(None, {"found": False}, error="NOT_FOUND")
    if len(hits) > 1:
        return Result(None, {"types": sorted({r.type for r in hits})}, error="AMBIGUOUS")
    r = hits[0]
    display = {"type": r.type, "table": r.table_code, "waiting_minutes": tools._mins(r.created_at)}
    return await _propose(ctx, "COMPLETE_TICKET", {"ticket_id": r.id}, display)


class DismissArgs(_Args):
    exception: uuid.UUID = Field(description="异常编号（list_exceptions 返回的 id）")
    reason: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)
    ] = Field(description="关闭原因（必填）")


async def _propose_dismiss(ctx: Ctx, a: DismissArgs) -> Result:
    async with UnitOfWork() as s:
        rows = await ops.list_exceptions(s, "open")
    r = next((x for x in rows if x.id == a.exception), None)
    if r is None:
        return Result(None, {"found": False}, error="NOT_FOUND")
    display = {
        "type": r.type,
        "table": r.table_code,
        "amount_fen": r.amount_fen,
        "reason": a.reason,
    }
    return await _propose(ctx, "DISMISS_EXCEPTION", {"case_id": r.id, "reason": a.reason}, display)


# ---------- 页面入口 ----------

PAGES: dict[str, tuple[str, str]] = {
    "FINANCE": ("finance", "财务：订单、退款、对账"),
    "PRICING": ("rules", "规则配置：价格版本发布、促销、优惠券、储值档位"),
    "MEMBERS": ("members", "用户与会员：会员卡、储值、调账、学生资格"),
    "STAFF": ("staff", "员工：员工、角色与权限点"),
    "STORE": ("store", "门店：营业时间、桌位、货架、标签"),
    "GAMES": ("games", "桌游：作品、库存、批量导入"),
    "ANALYTICS": ("analytics", "运营分析：各类报表"),
    "OVERVIEW": ("overview", "店铺状况：桌况和营业日报"),
    "FLOOR": ("floor", "现场管理"),
    "AUDIT": ("audit", "审计日志"),
    "SYSTEM": ("system", "系统：数据导出、备份"),
}


class PageArgs(_Args):
    page: Literal[
        "FINANCE",
        "PRICING",
        "MEMBERS",
        "STAFF",
        "STORE",
        "GAMES",
        "ANALYTICS",
        "OVERVIEW",
        "FLOOR",
        "AUDIT",
        "SYSTEM",
    ] = Field(description="后台页面")
    why: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = Field(
        default="", description="要在那里做什么（一句话）"
    )


async def _open_page(ctx: Ctx, a: PageArgs) -> Result:
    path, label = PAGES[a.page]
    data = {"page": a.page, "path": f"/admin/{path}", "label": label, "why": a.why}
    return Result(
        Card(kind="LINK", data=data),
        {"link": label, "note": "已给出页面入口，请店长到该页面操作"},
    )


# ---------- 文件 ----------


async def _list_files(ctx: Ctx, _: tools.NoArgs) -> Result:
    from app.agt.service import files  # noqa: PLC0415

    assert ctx.session_id is not None
    async with UnitOfWork() as s:
        rows = await files.list_files(s, ctx.session_id)
    return Result(
        None,
        {
            "files": [{"name": r.name, "type": r.mime, "kb": max(1, r.size // 1024)} for r in rows],
            "note": "xlsx 和 csv 用 read_file 读；图片和 xls 读不了；PDF 用 propose_rule_kb 建库",
        },
    )


# ---------- 后台任务 ----------


class JobArgs(_Args):
    kind: Literal["MONTH_SUMMARY"] = Field(description="MONTH_SUMMARY 月度经营小结")
    month: Annotated[str, StringConstraints(pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")] = Field(
        description="月份 YYYY-MM"
    )


async def _start_job(ctx: Ctx, a: JobArgs) -> Result:
    from app.agt.service import jobs  # noqa: PLC0415

    assert ctx.who.principal is not None and ctx.who.principal.staff_id is not None
    async with UnitOfWork() as s:
        today = await str_service.business_day(s)
        if jobs.month_range(a.month)[0] > today:
            return Result(None, {"month": a.month}, error="FUTURE_MONTH")
        job = await jobs.create(
            s,
            owner=ctx.who.principal.staff_id,
            kind=a.kind,
            params={"month": a.month},
            session_id=ctx.session_id,
        )
    await jobs.kick()
    data = {"job_id": str(job.id), "kind": a.kind, "month": a.month}
    return Result(
        Card(kind="JOB", data=data),
        {"job": "已开始", "note": "后台任务在跑，完成后工作台会提醒，可以先问别的"},
    )


# ---------- 登记 ----------

WB_TOOLS = [
    Tool(
        "read_config",
        "读一项设置的当前值和字段说明（门店助手、规则助手、基础查询、预约、运营）",
        ConfigArgs,
        WORKERS,
        _read_config,
        workbench=True,
    ),
    Tool(
        "propose_config",
        "出一张“修改设置”的待确认卡片（列出改前改后）；店长确认后才保存",
        ProposeConfigArgs,
        WORKERS,
        _propose_config,
        mutates=True,
        workbench=True,
    ),
    Tool(
        "read_pricing",
        "价格版本：现行、已排期、草稿的名称和完整价格配置（金额单位：分）",
        tools.NoArgs,
        WORKERS,
        _read_pricing,
        permission="txn.pricing.manage",
        workbench=True,
    ),
    Tool(
        "propose_pricing_draft",
        "出一张“新建价格草稿版本”的待确认卡片；只存草稿，现行价格不变，发布要到价格页面",
        PricingDraftArgs,
        WORKERS,
        _propose_pricing,
        permission="txn.pricing.manage",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "list_reservations",
        "某个营业日的预约：时间、人数、状态、留的桌、想玩的桌游（不含联系人）",
        DayArgs,
        WORKERS,
        _reservations,
        permission="rsv.manage",
        workbench=True,
    ),
    Tool(
        "list_exceptions",
        "未关闭的异常：类型、桌号、金额、开始时间",
        tools.NoArgs,
        WORKERS,
        _exceptions,
        permission="ops.exception.handle",
        workbench=True,
    ),
    Tool(
        "audit_log",
        "最近的审计记录：时间、动作、对象类型、是否来自助手卡片（不含改动原文）",
        AuditArgs,
        WORKERS,
        _audit,
        permission="plt.audit.view",
        workbench=True,
    ),
    Tool(
        "propose_assign_ticket",
        "出一张“把某张桌的工单指派给某位店员”的待确认卡片",
        AssignArgs,
        WORKERS,
        _propose_assign,
        permission="ops.ticket.assign",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "propose_complete_ticket",
        "出一张“把某张桌的工单标为完成”的待确认卡片",
        CompleteArgs,
        WORKERS,
        _propose_complete,
        permission="ops.ticket.handle",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "propose_dismiss_exception",
        "出一张“关闭某个异常”的待确认卡片（原因必填）",
        DismissArgs,
        WORKERS,
        _propose_dismiss,
        permission="ops.exception.handle",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "open_page",
        "给出后台页面入口：退款、调账、储值、改权限、发布价格、导出等卡片做不了的事",
        PageArgs,
        WORKERS,
        _open_page,
        workbench=True,
    ),
    Tool(
        "list_files",
        "本会话上传过的文件：名字、类型、大小",
        tools.NoArgs,
        WORKERS,
        _list_files,
        workbench=True,
    ),
    Tool(
        "start_job",
        "开始一个后台任务（目前只有“月度经营小结”），跑完在工作台提醒；不用等它",
        JobArgs,
        WORKERS,
        _start_job,
        permission="dat.report.view",
        workbench=True,
    ),
    Tool(
        "read_file",
        "读本会话上传的 xlsx 或 csv 的内容（按行返回；收货人、电话、地址已隐藏）",
        purchase.ReadFileArgs,
        WORKERS,
        purchase.read_file,
        workbench=True,
    ),
    Tool(
        "propose_purchase",
        "采购录入：把采购单整理成一张整单入库的待确认卡片，自动在库里查重",
        purchase.PurchaseArgs,
        WORKERS,
        purchase.propose_purchase,
        permission="gam.catalog.manage",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "search_rules",
        "在公开网页上搜桌游的官方规则书、勘误、FAQ（每次计费，先想好搜索词）",
        rulefind.SearchArgs,
        WORKERS,
        rulefind.search_rules,
        permission="rul.manage",
        workbench=True,
    ),
    Tool(
        "read_rule_page",
        "读一个网页的文字和链接，用来确认是不是官方来源、找 PDF 链接和授权说明（每次计费）",
        rulefind.ReadPageArgs,
        WORKERS,
        rulefind.read_rule_page,
        permission="rul.manage",
        workbench=True,
    ),
    Tool(
        "propose_rule_sources",
        "找规则：把找到的官方来源整理成一张待确认卡片；店长确认后才下载和登记",
        rulefind.SourcesArgs,
        WORKERS,
        rulefind.propose_rule_sources,
        permission="rul.manage",
        mutates=True,
        workbench=True,
    ),
    Tool(
        "list_rule_sources",
        "某款桌游在不在库里、已经保存过哪些规则来源；找规则前先调用",
        rulefind.SavedArgs,
        WORKERS,
        rulefind.list_rule_sources,
        permission="rul.manage",
        workbench=True,
    ),
    Tool(
        "propose_rule_kb",
        "规则书建库：用已保存的规则来源和本会话上传的 PDF 出一张待确认卡片，确认后在后台建库",
        rulekb.RuleKbArgs,
        WORKERS,
        rulekb.propose_rule_kb,
        permission="rul.manage",
        mutates=True,
        workbench=True,
    ),
]

# 确认卡片时按哪个工具重新检查权限
TOOL_OF = {
    "CONFIG": "propose_config",
    "PRICING_DRAFT": "propose_pricing_draft",
    "ASSIGN_TICKET": "propose_assign_ticket",
    "COMPLETE_TICKET": "propose_complete_ticket",
    "DISMISS_EXCEPTION": "propose_dismiss_exception",
    "PURCHASE": "propose_purchase",
    "RULE_SOURCES": "propose_rule_sources",
    "RULE_KB": "propose_rule_kb",
}

for _t in WB_TOOLS:
    tools.TOOLS[_t.name] = _t
