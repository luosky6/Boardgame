"""从集石（gstonegames.com）生成本地测试用桌游目录（make gstone-catalog）。

- 用户已取得集石的抓取许可（2026-12-05）。请求间隔 2 秒，页面缓存在本机，重复运行不再请求。
- 抓到的简介和图片版权属于原作者 / 集石：**只存本机，不进仓库**（.gitignore），
  图片只保存集石 CDN 的链接，不下载。CI 和他人环境没有这些文件时，种子数据退回虚构作品。
- 输出 seeds/data/gstone-catalog.csv（与店长导入的 CSV 同格式），seeds/gam.py 经导入 service 写库。
"""

import csv
import re
import sys
import time
from pathlib import Path

import httpx

from app.gam.adapters.gstone import difficulty, parse_page, tags
from app.gam.mechanic_defaults import GSTONE_MECHANICS

SITE = "https://www.gstonegames.com"
DATA = Path(__file__).parent / "data"
CACHE = DATA / "gstone"
OUT = DATA / "gstone-catalog.csv"
BASE_COUNT = 65
EXPANSION_COUNT = 15
DELAY = 2.0
RACK_LAYERS = [f"R{r:03d}-L{lv:02d}" for r in range(1, 5) for lv in range(1, 5)]
HEADER = (
    "作品名", "所属基础作品", "版本名", "语言", "出版社", "盒序号", "人数下限", "人数上限",
    "最佳人数", "不支持人数",
    "时长", "难度", "机制", "推荐标签", "归属货架层", "别名", "封面图链接", "规则简介",
)  # fmt: skip


_client: httpx.Client | None = None


def get(path: str) -> str:
    """带缓存的 GET：缓存命中不发请求；未命中时按 DELAY 限速。"""
    global _client
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / (re.sub(r"[^A-Za-z0-9_.-]", "_", path.strip("/")) or "index")
    if f.exists():
        return f.read_text(encoding="utf-8")
    if _client is None:
        _client = httpx.Client(headers={"User-Agent": "boardgame-store-seed/1.0"}, timeout=30)
    time.sleep(DELAY)
    r = _client.get(SITE + path, follow_redirects=True)
    if r.status_code != 200:
        print(f"  跳过 {path}：HTTP {r.status_code}", file=sys.stderr)
        return ""
    f.write_text(r.text, encoding="utf-8")
    return r.text


def parse(game_id: str) -> dict | None:
    return parse_page(get(f"/game/info-{game_id}.html"), game_id)


def expansions_of(game_id: str) -> list[str]:
    page = get(f"/game/info-{game_id}-2.html")
    items = re.findall(r'<li><a href="/game/info-(\d+)\.html">(.*?)</a></li>', page, re.S)
    return [gid for gid, inner in items if "exp_sch.png" in inner or "exp_eng.png" in inner]


def main() -> None:
    ranking = get("/ranking/")
    ids = list(dict.fromkeys(re.findall(r"/game/info-(\d+)\.html", ranking)))
    print(f"排行页共 {len(ids)} 款，开始取详情（未缓存的每个间隔 {DELAY} 秒）…")
    bases: list[dict] = []
    for gid in ids:
        if len(bases) >= BASE_COUNT:
            break
        g = parse(gid)
        if g and g["name"] not in {b["name"] for b in bases}:
            bases.append(g)
    exps: list[tuple[dict, dict]] = []
    for b in bases:
        if len(exps) >= EXPANSION_COUNT:
            break
        for eid in expansions_of(b["id"])[:1]:
            e = parse(eid)
            if e and e["name"] != b["name"]:
                exps.append((e, b))

    rows: list[list[str]] = []
    unmapped: set[str] = set()

    def add(g: dict, base: str, n: int, shelf: int) -> None:
        diff = difficulty(g["level"])
        mechs = sorted({GSTONE_MECHANICS[m] for m in g["modes"] if m in GSTONE_MECHANICS})
        unmapped.update(m for m in g["modes"] if m not in GSTONE_MECHANICS)
        lang = "中文" if re.search(r"[一-鿿]", g["name"]) else "英文"
        for box in range(1, n + 1):
            rows.append([
                g["name"], base, f"{lang}版", lang, g["publisher"], str(box), str(g["min"]),
                str(g["max"]), "|".join(map(str, g["best"])), "|".join(map(str, g["skip"])),
                str(g["duration"]), str(diff), "|".join(mechs),
                "|".join(tags(g, diff)), RACK_LAYERS[shelf % len(RACK_LAYERS)], g["alias"],
                g["cover"], g["summary"],
            ])  # fmt: skip

    for i, b in enumerate(bases):
        add(b, "", 2 + i % 5, i)
    for j, (e, b) in enumerate(exps):
        add({**e, "min": e["min"] or b["min"]}, b["name"], 1, len(bases) + j)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(rows)
    print(f"已写入 {OUT.name}：{len(bases)} 款基础作品、{len(exps)} 款扩展、{len(rows)} 盒")
    if unmapped:
        print("未映射到词表的集石模式：" + "、".join(sorted(unmapped)))


if __name__ == "__main__":
    main()
