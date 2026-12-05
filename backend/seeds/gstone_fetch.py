"""从集石（gstonegames.com）生成本地测试用桌游目录（make gstone-catalog）。

- 用户已取得集石的抓取许可（2026-12-05）。请求间隔 2 秒，页面缓存在本机，重复运行不再请求。
- 抓到的简介和图片版权属于原作者 / 集石：**只存本机，不进仓库**（.gitignore），
  图片只保存集石 CDN 的链接，不下载。CI 和他人环境没有这些文件时，种子数据退回虚构作品。
- 输出 seeds/data/gstone-catalog.csv（与店长导入的 CSV 同格式），seeds/gam.py 经导入 service 写库。
"""

import csv
import html
import json
import re
import sys
import time
from pathlib import Path

import httpx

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
    "时长", "难度", "机制", "推荐标签", "归属货架层", "别名", "封面图链接", "规则简介",
)  # fmt: skip

# 集石的"模式"标签 → 本店词表（seeds/gam.py MECHANICS）；没列出的不导入。
# 集石没有可用的细分机制（页面上的"游戏机制"是所有游戏相同的占位），机制大多留空，由店长在后台补。
MODE_MAP = {
    "合作": "合作",
    "推理": "推理",
    "拍卖": "拍卖竞价",
    "竞价": "拍卖竞价",
    "工人放置": "工人放置",
    "区域控制": "区域控制",
    "区域影响": "区域控制",
    "卡牌构筑": "卡牌构筑",
    "牌库构筑": "卡牌构筑",
    "骰子": "掷骰",
    "掷骰": "掷骰",
    "引擎构筑": "引擎构建",
    "板块放置": "板块放置",
    "拼放板块": "板块放置",
    "收集": "收集组合",
    "成套收集": "收集组合",
    "卡组构建": "卡牌构筑",
    "牌组构建": "卡牌构筑",
    "掷骰子": "掷骰",
    "骰子投掷": "掷骰",
    "区域多数": "区域控制",
    "区域占领": "区域控制",
    "拍卖/竞价": "拍卖竞价",
    "暗标拍卖": "拍卖竞价",
    "合作游戏": "合作",
    "团队合作": "合作",
    "隐藏角色": "隐藏身份",
    "背叛者": "隐藏身份",
    "交易/谈判": "交易谈判",
    "网络和路线建设": "路线建造",
    "路线建设": "路线建造",
    "版图放置": "板块放置",
    "板块拼放": "板块放置",
    "科技树": "引擎构建",
    "引擎构建": "引擎构建",
    "记忆力": "记忆",
    "组合收集": "收集组合",
    "对抗": "正面对抗",
    "直接对抗": "正面对抗",
    "身份隐藏": "隐藏身份",
    "隐藏身份": "隐藏身份",
    "阵营": "隐藏身份",
    "交易": "交易谈判",
    "谈判": "交易谈判",
    "路线": "路线建造",
    "铺路": "路线建造",
    "记忆": "记忆",
}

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


def _text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", "\n", fragment)
    fragment = html.unescape(re.sub(r"<[^>]+>", "", fragment))
    lines = [ln.strip() for ln in fragment.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse(game_id: str) -> dict | None:
    page = get(f"/game/info-{game_id}.html")
    if not page:
        return None
    page = re.sub(r"<!--.*?-->", "", page, flags=re.S)
    name = re.search(
        r'<div class="details-title">\s*<h2><a[^>]*>(.*?)</a></h2>\s*<h3><a[^>]*>(.*?)</a></h3>',
        page,
        re.S,
    )
    nums = re.search(r"playerNumList:\s*(\{.*?\})", page)
    if not name or not nums:
        return None
    zh, en = _text(name.group(1)), _text(name.group(2))
    support = {int(k): v for k, v in json.loads(nums.group(1)).items() if v}
    if not support:
        return None
    lo, hi = min(support), max(support)
    recommended = [k for k, v in support.items() if v == 2] or [round((lo + hi) / 2)]
    per = re.search(r"人均时长：(\d+)分钟", page)
    level = re.search(r"上手难度：(\d+)级", page)
    modes = [_text(m) for m in re.findall(r'href="/game/\?mode=\d+"[^>]*>(.*?)</a>', page)]
    categories = [_text(m) for m in re.findall(r'href="/game/\?gc=\d+"[^>]*>(.*?)</a>', page)]
    cover = re.search(
        r'class="infor-ad[^"]*".*?<img[^>]*src="(//oss\.gstonegames\.com/[^"]+)"', page, re.S
    )
    desc = re.search(r"<p v-if=\"\(curtLang=='sch'\)\">(.*?)</p>", page, re.S)
    publisher = re.search(r"出版社：.*?<a[^>]*>(.*?)</a>", page, re.S)
    typical = max(recommended)
    duration = int(per.group(1)) * typical if per else 60
    return {
        "id": game_id,
        "name": (zh or en)[:64],
        "alias": en[:64] if zh and en and en != zh else "",
        "min": lo,
        "max": hi,
        "duration": min(1440, max(10, round(duration / 5) * 5)),
        "level": int(level.group(1)) if level else 0,
        "modes": modes,
        "categories": categories,
        "cover": ("https:" + cover.group(1)) if cover else "",
        "summary": _text(desc.group(1))[:2000] if desc else "",
        "publisher": _text(publisher.group(1))[:64] if publisher else "",
    }


def expansions_of(game_id: str) -> list[str]:
    page = get(f"/game/info-{game_id}-2.html")
    items = re.findall(r'<li><a href="/game/info-(\d+)\.html">(.*?)</a></li>', page, re.S)
    return [gid for gid, inner in items if "exp_sch.png" in inner or "exp_eng.png" in inner]


def difficulty(level: int) -> int:
    """集石"上手难度"是 1~10 级，换算成本店的 1~5。"""
    return min(5, max(1, (level + 1) // 2)) if level else 2


def tags(g: dict, diff: int) -> list[str]:
    out = []
    if diff <= 2:
        out.append("新手友好")
    if g["max"] >= 6 and diff <= 2:
        out.append("聚会热场")
    if g["max"] == 2:
        out.append("两人佳作")
    if diff >= 4:
        out.append("烧脑重策")
    if g["duration"] <= 30:
        out.append("快速一局")
    if g["max"] >= 8:
        out.append("适合大团")
    if "聚会" in g["categories"] and "聚会热场" not in out:
        out.append("聚会热场")
    if "扮演" in g["categories"]:
        out.append("剧情沉浸")
    return out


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
        mechs = sorted({MODE_MAP[m] for m in g["modes"] if m in MODE_MAP})
        unmapped.update(m for m in g["modes"] if m not in MODE_MAP)
        lang = "中文" if re.search(r"[一-鿿]", g["name"]) else "英文"
        for box in range(1, n + 1):
            rows.append([
                g["name"], base, f"{lang}版", lang, g["publisher"], str(box), str(g["min"]),
                str(g["max"]), str(g["duration"]), str(diff), "|".join(mechs),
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
