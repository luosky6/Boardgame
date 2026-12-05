"""用 BoardGameGeek 官方 XML API 生成种子目录 seeds/data/bgg-catalog.csv（make bgg-catalog）。

- 令牌：在仓库根目录 `.env` 写 `BGG_TOKEN=...`（.env 不进仓库），或设置同名环境变量。
  令牌在 BGG 注册 XML API 应用后获得；脚本不打印、不记录令牌。
- 只取事实字段：名称（优先中文别名）、人数、时长、重度 → 难度、机制、扩展关系；
  **不取简介、图片等有版权的内容**。数据来源注明 "Powered by BGG"（BGG API 使用条款）。
- 遵守限流：每批最多 20 个 ID，批次之间等待，202（排队中）时稍后重试。
- 输出与店长导入用的 CSV 同一格式，seeds/gam.py 通过批量导入 service 写库。
"""

import csv
import os
import re
import sys
import time
from pathlib import Path
from xml.etree.ElementTree import Element

import httpx
from defusedxml import ElementTree as ET

API = "https://boardgamegeek.com/xmlapi2/thing"
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent / "data" / "bgg-catalog.csv"

# 基础作品（BGG ID）：常见于桌游店的作品，覆盖不同人数、时长和重度
BASE_IDS = [
    13, 822, 9209, 30549, 230802, 148228, 68448, 36218, 178900, 39856, 31260, 3076, 167791,
    266192, 204583, 128882, 129622, 131357, 133473, 70323, 40692, 2651, 110327, 34635, 163412,
    54043, 98778, 284083, 254640, 92415, 295947, 199792, 124361, 224517, 169786, 237182, 162886,
    193738, 148949, 209685, 194655, 181304, 150376, 123540, 70919, 153938, 143884, 25669, 2453,
    11, 478, 173346, 225694, 262543, 342942, 316554, 366013, 312484, 244521, 201808, 84876,
    126163, 164928, 182028, 183394,
]  # fmt: skip
EXPANSIONS_TOTAL = 15  # 从前面的基础作品里各取 1 个扩展，凑够这个数
MAX_PER_BASE = 1

# BGG 机制 → 本店词表（seeds/gam.py MECHANICS）
MECHANIC_MAP = {
    "Cooperative Game": "合作",
    "Deduction": "推理",
    "Auction/Bidding": "拍卖竞价",
    "Auction: Sealed Bid": "拍卖竞价",
    "Worker Placement": "工人放置",
    "Area Majority / Influence": "区域控制",
    "Deck, Bag, and Pool Building": "卡牌构筑",
    "Dice Rolling": "掷骰",
    "Tech Trees / Tech Tracks": "引擎构建",
    "Tile Placement": "板块放置",
    "Set Collection": "收集组合",
    "Take That": "正面对抗",
    "Player Elimination": "正面对抗",
    "Hidden Roles": "隐藏身份",
    "Traitor Game": "隐藏身份",
    "Trading": "交易谈判",
    "Negotiation": "交易谈判",
    "Network and Route Building": "路线建造",
    "Memory": "记忆",
}
STORY = {"Narrative Choice / Paragraph", "Campaign / Battle Card Driven", "Storytelling"}
CJK = re.compile(r"[一-鿿]")
HEADER = (
    "作品名", "所属基础作品", "版本名", "语言", "出版社", "盒序号", "人数下限", "人数上限",
    "时长", "难度", "机制", "推荐标签", "归属货架层",
)  # fmt: skip
RACK_LAYERS = [f"R{r:03d}-L{lv:02d}" for r in range(1, 5) for lv in range(1, 5)]


def _token() -> str:
    if tok := os.environ.get("BGG_TOKEN"):
        return tok
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("BGG_TOKEN="):
                if tok := line.split("=", 1)[1].strip().strip("\"'"):
                    return tok
    sys.exit("没有找到 BGG_TOKEN：请在仓库根目录 .env 中添加 BGG_TOKEN=<你的令牌>")


def fetch(client: httpx.Client, ids: list[int]) -> list[Element]:
    items: list[Element] = []
    for i in range(0, len(ids), 20):
        batch = ids[i : i + 20]
        for attempt in range(6):
            r = client.get(API, params={"id": ",".join(map(str, batch)), "stats": 1})
            if r.status_code == 200:
                items += ET.fromstring(r.content).findall("item")
                break
            if r.status_code in (202, 429, 503):
                time.sleep(5 * (attempt + 1))
                continue
            sys.exit(f"BGG 返回 {r.status_code}（401 表示令牌无效或未生效）")
        else:
            sys.exit("BGG 一直在排队，请稍后重试")
        time.sleep(5)
    return items


def _val(item: Element, path: str, default: str = "0") -> str:
    el = item.find(path)
    return el.get("value", default) if el is not None else default


def parse(item: Element) -> dict:
    names = item.findall("name")
    primary = next((n.get("value", "") for n in names if n.get("type") == "primary"), "")
    zh = next((n.get("value", "") for n in names if CJK.search(n.get("value", ""))), "")
    mechs = [lk.get("value", "") for lk in item.findall("link[@type='boardgamemechanic']")]
    weight = float(_val(item, "statistics/ratings/averageweight") or 0)
    minp, maxp = int(_val(item, "minplayers")), int(_val(item, "maxplayers"))
    duration = int(_val(item, "playingtime")) or int(_val(item, "maxplaytime"))
    expansions = [
        int(lk.get("id", "0"))
        for lk in item.findall("link[@type='boardgameexpansion']")
        if lk.get("inbound") != "true"
    ]
    publisher = item.find("link[@type='boardgamepublisher']")
    return {
        "id": int(item.get("id", "0")),
        "type": item.get("type"),
        "name": (zh or primary)[:64],
        "min": max(1, minp),
        "max": max(1, minp, maxp),
        "duration": min(max(duration, 5), 1440),
        "weight": weight,
        "difficulty": min(5, max(1, round(weight or 1))),
        "mechanics": sorted({MECHANIC_MAP[m] for m in mechs if m in MECHANIC_MAP}),
        "story": bool(STORY & set(mechs)),
        "expansions": expansions,
        "publisher": (publisher.get("value", "") if publisher is not None else "")[:64],
    }


def tags(g: dict) -> list[str]:
    out = []
    if g["weight"] and g["weight"] < 1.8:
        out.append("新手友好")
    if g["max"] >= 6 and g["weight"] < 2.2:
        out.append("聚会热场")
    if g["max"] == 2:
        out.append("两人佳作")
    if g["weight"] >= 3.5:
        out.append("烧脑重策")
    if g["duration"] <= 30:
        out.append("快速一局")
    if g["max"] >= 8:
        out.append("适合大团")
    if g["story"]:
        out.append("剧情沉浸")
    return out


def main() -> None:
    headers = {"Authorization": f"Bearer {_token()}", "User-Agent": "boardgame-store-seed/1.0"}
    with httpx.Client(headers=headers, timeout=30) as client:
        bases = [parse(i) for i in fetch(client, BASE_IDS) if i.get("type") == "boardgame"]
        exp_ids: list[tuple[int, dict]] = []
        for b in bases:
            for eid in b["expansions"][:MAX_PER_BASE]:
                if len(exp_ids) < EXPANSIONS_TOTAL:
                    exp_ids.append((eid, b))
        exps = {g["id"]: g for g in map(parse, fetch(client, [e for e, _ in exp_ids]))}
    seen: set[str] = set()
    rows: list[tuple[str, ...]] = []
    shelf = 0

    def add(g: dict, base: str, n: int) -> None:
        nonlocal shelf
        layer = RACK_LAYERS[shelf % len(RACK_LAYERS)]
        shelf += 1
        for box in range(1, n + 1):
            rows.append((
                g["name"], base, "中文版" if CJK.search(g["name"]) else "英文版",
                "中文" if CJK.search(g["name"]) else "英文", g["publisher"], str(box),
                str(g["min"]), str(g["max"]), str(g["duration"]), str(g["difficulty"]),
                "|".join(g["mechanics"]), "|".join(tags(g)), layer,
            ))  # fmt: skip

    for i, b in enumerate(bases):
        if b["name"] in seen:
            continue
        seen.add(b["name"])
        add(b, "", 2 + i % 5)
    for eid, base in exp_ids:
        e = exps.get(eid)
        if e is None or e["name"] in seen:
            continue
        seen.add(e["name"])
        e = {**e, "min": e["min"] or base["min"], "max": max(e["max"], base["min"])}
        add(e, base["name"], 1)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(HEADER)
        w.writerows(rows)
    titles = len(seen)
    print(f"已写入 {OUT.relative_to(ROOT)}：{titles} 款作品，{len(rows)} 盒（Powered by BGG）")


if __name__ == "__main__":
    main()
