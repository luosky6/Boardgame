"""GAM 种子数据（S3-AC-10）：词表、约 80 款作品（含 15 款扩展）、约 300 盒库存。

- 数据来源按优先级：
  1. seeds/data/gstone-catalog.csv（make gstone-catalog 从集石生成，含简介和封面链接；只存本机）；
  2. seeds/data/bgg-catalog.csv（make bgg-catalog 用 BGG 官方 API 生成，Powered by BGG）；
  3. 都没有时用程序生成的虚构作品（CI 用这个）。
- 作品和库存通过 GAM 的批量导入 service 写入（和店长导入 CSV 走同一条路径）。
- 每一行都带盒序号，所以重复执行时全部匹配到已有库存，不会重复建。
"""

import csv
import io
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Principal
from app.gam import service as gam
from app.gam.schemas import ImportIn, TermIn, TitleUpdate

MECHANICS = (
    "合作", "推理", "拍卖竞价", "工人放置", "区域控制", "卡牌构筑", "掷骰", "引擎构建",
    "板块放置", "收集组合", "正面对抗", "隐藏身份", "交易谈判", "路线建造", "记忆",
)  # fmt: skip
STAFF_TAGS = (
    "新手友好", "聚会热场", "两人佳作", "烧脑重策", "快速一局", "适合大团", "剧情沉浸", "店员推荐",
)  # fmt: skip

_PLACES = (
    "星港", "雾镇", "铁轨", "深林", "潮汐", "云端", "沙丘", "琥珀", "霜原", "灯塔", "蜂巢",
    "齿轮", "月影", "火山", "珊瑚", "风车", "古堡", "极光", "竹海", "黑曜", "银河", "盐湖",
)  # fmt: skip
_THEMES = ("贸易", "谜案", "大亨", "远征", "守卫", "工坊", "庄园", "密语")
_EXPANSIONS = ("深空", "暗潮", "新大陆", "失落遗迹", "五六人扩展")
BASE_COUNT = 65
EXPANSION_COUNT = 15
RACK_LAYERS = [f"R{r:03d}-L{lv:02d}" for r in range(1, 5) for lv in range(1, 5)]
HEADER = (
    "作品名", "所属基础作品", "版本名", "语言", "出版社", "盒序号", "人数下限", "人数上限",
    "时长", "难度", "机制", "推荐标签", "归属货架层",
)  # fmt: skip


def base_names() -> list[str]:
    names: list[str] = []
    i = 0
    while len(names) < BASE_COUNT:
        name = _PLACES[i % len(_PLACES)] + _THEMES[(i * 3 + i // len(_PLACES)) % len(_THEMES)]
        if name not in names:
            names.append(name)
        i += 1
    return names


def _rows() -> list[tuple[str, ...]]:
    rows: list[tuple[str, ...]] = []
    shelf = 0
    bases = base_names()

    def boxes(title: str, base: str, edition: str, lang: str, n: int, attrs: tuple[str, ...]):  # type: ignore[no-untyped-def]
        nonlocal shelf
        for box in range(1, n + 1):
            layer = RACK_LAYERS[shelf % len(RACK_LAYERS)]
            rows.append((title, base, edition, lang, "虚构出版社", str(box), *attrs, layer))
        shelf += 1

    for i, name in enumerate(bases):
        lo = 1 + i % 3
        hi = lo + 1 + i % 5
        attrs = (
            str(lo),
            str(hi),
            str(20 + (i % 8) * 15),
            str(1 + i % 5),
            "|".join(MECHANICS[(i + k * 4) % len(MECHANICS)] for k in range(1 + i % 3)),
            "|".join(STAFF_TAGS[(i + k) % len(STAFF_TAGS)] for k in range(i % 3)),
        )
        boxes(name, "", "中文版", "中文", 2 + i % 5, attrs)
        if i % 8 == 0:
            boxes(name, "", "英文版", "英文", 1, attrs)
    for j in range(EXPANSION_COUNT):
        base = bases[j * 4 % BASE_COUNT]
        exp = f"{base}：{_EXPANSIONS[j % len(_EXPANSIONS)]}"
        attrs = ("2", str(4 + j % 3), str(30 + j % 4 * 15), str(2 + j % 4), "", "")
        boxes(exp, base, "中文版", "中文", 1 + j % 2, attrs)
    return rows


SOURCES = [
    Path(__file__).parent / "data" / "gstone-catalog.csv",
    Path(__file__).parent / "data" / "bgg-catalog.csv",
]


def catalog_csv() -> str:
    for path in SOURCES:
        if path.exists():
            return path.read_text(encoding="utf-8")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    w.writerows(_rows())
    return buf.getvalue()


async def seed_gam(session: AsyncSession, actor: Principal) -> list[str]:
    created: list[str] = []
    existing = {(t.kind, t.name) for t in await gam.list_terms(session)}
    for kind, words in (("MECHANIC", MECHANICS), ("STAFF_TAG", STAFF_TAGS)):
        for sort, word in enumerate(words):
            if (kind, word) not in existing:
                await gam.create_term(
                    session,
                    TermIn(kind=kind, name=word, sort=sort),  # type: ignore[arg-type]
                    actor=actor,
                )
                created.append(f"term:{word}")
    aliases = await gam.load_default_aliases(session, actor=actor)
    if aliases.added:
        created.append(f"gam:mechanic_alias {aliases.added}")
    data = ImportIn(file_name="seed-catalog.csv", content=catalog_csv())
    report = await gam.preview(session, data)
    if report.new_titles or report.new_editions or report.new_copies:
        res = await gam.run_import(session, data, actor=actor)
        created.append(
            f"gam:import titles={res.new_titles} editions={res.new_editions} "
            f"copies={res.new_copies}"
        )
    if filled := await _fill_counts(session, data.content, actor):
        created.append(f"gam:player_counts {filled}")
    categories = await gam.load_default_categories(session, actor=actor)
    if categories.added or categories.classified:
        created.append(f"gam:categories {categories.added} titles={categories.classified}")
    return created


async def _fill_counts(session: AsyncSession, content: str, actor: Principal) -> int:
    """给早先导入、还没有最佳人数的作品补上；导入后改过的作品不动，免得把店长清空的又填回去。"""
    rows = {r["作品名"]: r for r in csv.DictReader(io.StringIO(content))}
    filled = 0
    for t in await gam.search_titles(session, include_unlisted=True, limit=5000):
        row = rows.get(t.name, {})
        best, skip = (
            [int(x) for x in (row.get(k) or "").split("|") if x] for k in ("最佳人数", "不支持人数")
        )
        if t.best_players or t.skip_players or not (best or skip):
            continue
        if (t.min_players, t.max_players) != (int(row["人数下限"]), int(row["人数上限"])):
            continue
        now = await gam.get_title(session, t.id)
        if now.version > 1:
            continue
        data = {k: v for k, v in now.model_dump().items() if k in TitleUpdate.model_fields}
        await gam.update_title(
            session,
            t.id,
            TitleUpdate(**data | {"best_players": best, "skip_players": skip}),
            actor=actor,
        )
        filled += 1
    return filled
