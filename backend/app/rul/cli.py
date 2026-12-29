"""规则助手命令行（plan §8）。规则资料只从本机目录读取，不进仓库。

python -m app.rul.cli import <kb.json>    校验并导入为草稿，算好向量
python -m app.rul.cli list                列出知识库
python -m app.rul.cli eval <知识库 ID> <测试题.json> --out <结果.json> --max-yuan 0.5
                                          用当前模型答题；结果含原文，只留在本机
                                          加 --common 把常问问题也当测试题
python -m app.rul.cli judge <知识库 ID> <结果.json> --max-yuan 0.5
                                          模型先判一遍，打印要人看的
python -m app.rul.cli compare <结果A> <结果B>  逐题对比两次结果
python -m app.rul.cli grade <知识库 ID> <结果.json>
                                          填好 grade 后按门槛记录是否达标；可以给几份，以后面的为准
python -m app.rul.cli publish <知识库 ID>  发布（最近一次测试达标才行）
python -m app.rul.cli art <版本编号> <目录>  导入讲解图片素材，文件名就是素材名称，同名的替换
python -m app.rul.cli sheet <计分表.json>…  导入计分表草稿（S35），店长在后台核对后发布
"""

import argparse
import asyncio
import base64
import uuid
from pathlib import Path

from sqlalchemy import select

from app.core import db
from app.core.auth import Principal
from app.core.errors import AppError, NotFound
from app.core.store import current_store_id
from app.gam import service as gam
from app.rul.models import RuleKb
from app.rul.schemas import KbFile, RuleArtIn
from app.rul.score import SheetFile
from app.rul.service import art, evaluate, score_sheets
from app.rul.service import kb as kbs

CLI = Principal(actor_type="SYSTEM", actor_id="rul-cli")


async def _import(path: Path) -> None:
    data = KbFile.model_validate_json(path.read_text(encoding="utf-8"))
    async with db.UnitOfWork() as s:
        kb = await kbs.import_kb(s, data, actor=CLI)
    vectors = kb.embed_model or "没有向量模型，只能用关键词检索"
    print(
        f"已导入草稿 {kb.id}：{kb.name} 第 {kb.version_no} 版，"
        f"小节 {len(data.sections)}、补丁卡 {len(data.patches)}，向量：{vectors}"
    )


async def _art(code: str, folder: Path) -> None:
    files = [x for x in sorted(folder.iterdir()) if x.suffix in (".png", ".webp")]
    async with db.UnitOfWork() as s:
        found = await gam.edition_by_code(s, code)
        if found is None:
            raise NotFound("RUL_EDITION_NOT_FOUND", f"没有版本编号 {code}")
        for x in files:
            url = f"data:image/{x.suffix[1:]};base64,{base64.b64encode(x.read_bytes()).decode()}"
            data = RuleArtIn(name=x.stem, data_url=url)
            await art.put(s, current_store_id(), found[0], data, actor=CLI)
    print(f"{code} 已导入 {len(files)} 张素材")


async def _sheets(files: list[Path]) -> None:
    for f in files:
        data = SheetFile.model_validate_json(f.read_text(encoding="utf-8"))
        async with db.UnitOfWork() as s:
            x = await score_sheets.import_sheet(s, data, actor=CLI)
            print(f"已导入计分表草稿 {x.id}：{data.name} 第 {x.version_no} 版")


async def _list() -> None:
    async with db.UnitOfWork() as s:
        for kb in await s.scalars(
            select(RuleKb)
            .where(RuleKb.store_id == current_store_id())
            .order_by(RuleKb.name, RuleKb.version_no)
        ):
            tested = "已达标" if (kb.eval_result or {}).get("passed") else "未达标"
            print(kb.id, kb.name, f"第 {kb.version_no} 版", kb.status, f"测试{tested}")


async def _publish(kb_id: uuid.UUID) -> None:
    async with db.UnitOfWork() as s:
        kb = await kbs.publish(s, kb_id, actor=CLI)
    print(f"已发布 {kb.name} 第 {kb.version_no} 版")


async def _main(args: argparse.Namespace) -> None:
    try:
        if args.command == "import":
            await _import(args.file)
        elif args.command == "publish":
            await _publish(args.kb_id)
        elif args.command == "art":
            await _art(args.code, args.folder)
        elif args.command == "sheet":
            await _sheets(args.files)
        elif args.command == "eval":
            await evaluate.run(
                args.kb_id, args.questions, args.out, args.max_yuan, args.runs, common=args.common
            )
        elif args.command == "judge":
            await evaluate.judge(args.kb_id, args.results, args.max_yuan)
        elif args.command == "compare":
            evaluate.compare(args.a, args.b)
        elif args.command == "grade":
            await evaluate.grade(args.kb_id, args.results)
        else:
            await _list()
    except AppError as e:
        raise SystemExit(f"{e.code}：{e.message}") from None
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.rul.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import").add_argument("file", type=Path)
    sub.add_parser("publish").add_argument("kb_id", type=uuid.UUID)
    sub.add_parser("list")
    p = sub.add_parser("art")
    p.add_argument("code")
    p.add_argument("folder", type=Path)
    sub.add_parser("sheet").add_argument("files", type=Path, nargs="+")
    p = sub.add_parser("eval")
    p.add_argument("kb_id", type=uuid.UUID)
    p.add_argument("questions", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--max-yuan", type=float, required=True)
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--common", action="store_true")
    p = sub.add_parser("judge")
    p.add_argument("kb_id", type=uuid.UUID)
    p.add_argument("results", type=Path)
    p.add_argument("--max-yuan", type=float, required=True)
    p = sub.add_parser("compare")
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path)
    p = sub.add_parser("grade")
    p.add_argument("kb_id", type=uuid.UUID)
    p.add_argument("results", type=Path, nargs="+")
    asyncio.run(_main(parser.parse_args()))
