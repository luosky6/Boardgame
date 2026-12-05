"""S3 批量导入：校验、整批不导入、重复导入不重复建、扩展归属（S3-AC-01、02、03、12）。"""

import pytest

from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam import service
from app.gam.models import Asset, GameEdition, GameTitle, ImportBatch
from app.gam.schemas import ImportIn
from tests.gam.helpers import MANAGER, make_world
from tests.plt.helpers import client, count

HEAD = (
    "作品名,所属基础作品,版本名,语言,盒序号,人数下限,人数上限,时长,难度,机制,推荐标签,归属货架层\n"
)
GOOD = HEAD + (
    "星港贸易,,中文版,中文,1,2,4,60,2,合作,新手友好,R001-L01\n"
    "星港贸易,,中文版,中文,2,2,4,60,2,,,R001-L02\n"
    "星港贸易：深空,星港贸易,中文版,中文,1,2,5,30,3,推理,,R002-L01\n"
    "雾镇谜案,,英文版,英文,1,3,6,45,1,推理,,\n"
)


def _in(content: str) -> ImportIn:
    return ImportIn(file_name="games.csv", content=content)


async def test_preview_and_import_then_reimport_matches():
    await make_world()
    async with UnitOfWork() as s:
        rep = await service.preview(s, _in("﻿" + GOOD))
    assert (rep.rows, rep.new_titles, rep.new_editions, rep.new_copies) == (4, 3, 3, 4)
    assert rep.errors == []
    assert await count(GameTitle) == 0  # 预览不写库

    async with UnitOfWork() as s:
        res = await service.run_import(s, _in(GOOD), actor=MANAGER)
    assert res.new_copies == 4
    async with UnitOfWork() as s:
        titles = {t.name: t for t in await service.search_titles(s)}
        assert titles["星港贸易：深空"].code == "G0001-E01"
        assert titles["星港贸易：深空"].kind == "EXPANSION"
        assert titles["星港贸易"].mechanics == ["合作"]
        assert titles["星港贸易"].available_count == 2
        codes_ = sorted(c.code for c in await service.list_copies(s))
    assert codes_ == ["G0001-E01-V01-C001", "G0001-V01-C001", "G0001-V01-C002", "G0002-V01-C001"]

    async with UnitOfWork() as s:  # 同一文件再导一次：全部匹配，不新建
        again = await service.run_import(s, _in(GOOD), actor=MANAGER)
    assert (again.new_titles, again.new_editions, again.new_copies, again.matched_copies) == (
        0,
        0,
        0,
        4,
    )
    assert await count(Asset) == 4
    assert await count(GameEdition) == 3
    assert await count(ImportBatch) == 2


async def test_errors_reject_whole_batch():
    await make_world()
    bad = HEAD + (
        "好游戏,,中文版,中文,1,2,4,60,2,,,R001-L01\n"
        "坏游戏,,中文版,中文,1,5,2,60,2,,,R001-L01\n"  # 人数下限大于上限
        "坏扩展,不存在,中文版,中文,1,2,4,60,2,,,\n"  # 找不到基础作品
        "词错,,中文版,中文,1,2,4,60,9,飞行棋,,\n"  # 难度超范围
        "货架错,,中文版,中文,1,2,4,60,2,,,R001\n"  # 货架不是层
        "好游戏,,中文版,中文,1,2,4,60,2,,,R001-L01\n"  # 盒序号重复
    )
    with pytest.raises(AppError) as exc:
        async with UnitOfWork() as s:
            await service.run_import(s, _in(bad), actor=MANAGER)
    assert exc.value.code == "GAM_IMPORT_INVALID"
    lines = [e["line"] for e in exc.value.details["errors"]]
    assert lines == [3, 4, 5, 6, 7]
    assert await count(GameTitle) == 0


async def test_missing_columns_and_empty():
    await make_world()
    async with UnitOfWork() as s:
        rep = await service.preview(s, _in("作品名,语言\n卡坦,中文\n"))
        assert rep.errors[0].line == 1 and "版本名" in rep.errors[0].message
        rep = await service.preview(s, _in(HEAD))
        assert rep.errors[0].message == "文件里没有数据行"


async def test_template_and_http_import():
    await make_world()
    assert service.template().startswith("﻿作品名,")
    async with client(principal=MANAGER) as m:
        r = await m.get("/api/v1/gam/imports/template")
        assert r.status_code == 200 and "text/csv" in r.headers["content-type"]
        r = await m.post(
            "/api/v1/gam/imports/preview", json={"file_name": "a.csv", "content": GOOD}
        )
        assert r.status_code == 200 and r.json()["new_copies"] == 4
        r = await m.post(
            "/api/v1/gam/imports",
            json={"file_name": "a.csv", "content": GOOD},
            headers={"Idempotency-Key": "imp-1"},
        )
        assert r.status_code == 201, r.text
        r = await m.post(
            "/api/v1/gam/imports",
            json={"file_name": "a.csv", "content": "作品名\n"},
            headers={"Idempotency-Key": "imp-2"},
        )
        assert r.status_code == 400 and r.json()["code"] == "GAM_IMPORT_INVALID"


async def test_optional_alias_cover_summary_columns():
    await make_world()
    csv_ = (
        "作品名,版本名,语言,盒序号,人数下限,人数上限,时长,难度,别名,封面图链接,规则简介\n"
        "星港贸易,中文版,中文,1,2,4,60,2,Star Port|星港,https://img.example.com/a.jpg,轮流交易货物。\n"
    )
    async with UnitOfWork() as s:
        await service.run_import(s, _in(csv_), actor=MANAGER)
    async with UnitOfWork() as s:
        (brief,) = await service.search_titles(s, q="star port")
        detail = await service.get_title(s, brief.id)
    assert detail.aliases == ["Star Port", "星港"]
    assert detail.cover_url == "https://img.example.com/a.jpg"
    assert detail.rules_summary == "轮流交易货物。"
