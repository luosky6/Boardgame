"""作品的最佳人数和中间不支持的人数（GAM-01、GAM-17）。"""

import pytest
from pydantic import ValidationError

from app.core.db import UnitOfWork
from app.core.errors import AppError
from app.gam import service
from app.gam.adapters.gstone import parse_page
from app.gam.schemas import ImportIn, TitleIn, TitleUpdate
from tests.gam.helpers import MANAGER, make_world, title_in

HEAD = "作品名,版本名,语言,人数下限,人数上限,最佳人数,不支持人数,时长,难度\n"


def test_counts_must_fit_the_range():
    ok = title_in("甲").model_dump() | {"min_players": 2, "max_players": 4}
    got = TitleIn(**ok | {"best_players": [4, 2, 2], "skip_players": [3]})
    assert (got.best_players, got.skip_players) == ([2, 4], [3])
    for bad in (
        {"best_players": [5]},
        {"best_players": [3], "skip_players": [3]},
        {"skip_players": [2]},  # 下限本身不支持就该改下限
        {"skip_players": [4]},
    ):
        with pytest.raises(ValidationError):
            TitleIn(**ok | bad)


def test_gstone_page_marks_recommended_and_missing():
    """集石页面上 0 不支持、1 支持、2 推荐。"""
    page = (
        '<div class="details-title"><h2><a>甲</a></h2><h3><a>A</a></h3></div>'
        'playerNumList: {"1":0,"2":2,"3":0,"4":1,"5":0}'
    )
    g = parse_page(page, "1")
    assert g and (g["min"], g["max"], g["best"], g["skip"]) == (2, 4, [2], [3])


async def test_filter_import_and_update():
    await make_world()
    async with UnitOfWork() as s:
        rows = HEAD + "甲,中文版,中文,2,4,2|4,3,30,2\n乙,中文版,中文,1,5,,,30,2\n"
        await service.run_import(s, ImportIn(file_name="a.csv", content=rows), actor=MANAGER)
    async with UnitOfWork() as s:
        assert [t.name for t in await service.search_titles(s, players=3)] == ["乙"]
        two = await service.search_titles(s, players=2)
        assert {t.name: t.best_players for t in two} == {"甲": [2, 4], "乙": []}
        t = await service.get_title(s, next(x.id for x in two if x.name == "甲"))
        body = {k: v for k, v in t.model_dump().items() if k in TitleUpdate.model_fields}
        got = await service.update_title(
            s, t.id, TitleUpdate(**body | {"skip_players": []}), actor=MANAGER
        )
        assert got.skip_players == []
    bad = ImportIn(file_name="a.csv", content=HEAD + "丙,中文版,中文,2,4,6,,30,2\n")
    async with UnitOfWork() as s:
        with pytest.raises(AppError):
            await service.run_import(s, bad, actor=MANAGER)
