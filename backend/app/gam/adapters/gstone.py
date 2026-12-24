"""集石作品页解析与读取（GAM-17，S19；硬性规则 6）。

- 用户已取得集石授权（2026-12-05 抓取许可；2026-12-09 确认后台填表可用封面和简介）。
- 后台「新增作品」粘贴集石链接时，只读这一款的详情页（公开页面，不需要登录），
  解析后由店长确认再保存。
- gstone：真实请求；mock：返回固定的示例作品，只用于开发和测试（GAME_LOOKUP_PROVIDER）。
- 解析规则与本机种子脚本 seeds/gstone_fetch.py 共用。
"""

import html
import json
import re
from typing import Protocol

import httpx

from app.core.config import get_settings

SITE = "https://www.gstonegames.com"


def _text(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", "\n", fragment)
    fragment = html.unescape(re.sub(r"<[^>]+>", "", fragment))
    lines = [ln.strip() for ln in fragment.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def parse_page(page: str, game_id: str) -> dict | None:
    """解析集石作品详情页；页面结构不符时返回 None。"""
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
    summary = _text(desc.group(1))[:2000] if desc else ""
    if summary.startswith("暂时没") or summary.startswith("暂无"):  # 集石的空简介占位
        summary = ""
    typical = max(recommended)
    duration = int(per.group(1)) * typical if per else 60
    return {
        "id": game_id,
        "name": (zh or en)[:64],
        "alias": en[:64] if zh and en and en != zh else "",
        "min": lo,
        "max": hi,
        "best": [k for k, v in sorted(support.items()) if v == 2],
        "skip": [k for k in range(lo, hi) if k not in support],
        "duration": min(1440, max(10, round(duration / 5) * 5)),
        "level": int(level.group(1)) if level else 0,
        "modes": list(dict.fromkeys(modes)),
        "categories": list(dict.fromkeys(categories)),
        "cover": ("https:" + cover.group(1)) if cover else "",
        "summary": summary,
        "publisher": _text(publisher.group(1))[:64] if publisher else "",
    }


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


def game_id_from(text: str) -> str | None:
    """从集石链接（电脑版或手机版）或纯编号里取作品编号。"""
    text = text.strip()
    if re.fullmatch(r"\d{1,9}", text):
        return text
    m = re.search(r"gstonegames\.com/.*?info-(\d{1,9})", text)
    return m.group(1) if m else None


class GstoneProvider(Protocol):
    async def page(self, game_id: str) -> str | None: ...


class HttpProvider:
    async def page(self, game_id: str) -> str | None:
        async with httpx.AsyncClient(
            headers={"User-Agent": "boardgame-store/1.0"}, timeout=10, follow_redirects=True
        ) as client:
            r = await client.get(f"{SITE}/game/info-{game_id}.html")
        return r.text if r.status_code == 200 else None


MOCK_PAGE = "\n".join(
    [
        '<div class="details-title"><h2><a href="#">示例桌游</a></h2>',
        '<h3><a href="#">Sample Game</a></h3></div>',
        '<script>var data = {playerNumList: {"1":0,"2":1,"3":2,"4":2,"5":1}};</script>',
        "<p>人均时长：15分钟 上手难度：4级</p>",
        '<li><span>游戏类别：</span><a href="/game/?gc=1">聚会</a></li>',
        '<li><a href="/game/?mode=1">合作</a> <a href="/game/?mode=2">骰子</a>',
        '<a href="/game/?mode=3">太空</a></li>',
        '<li>出版社：<a href="#">示例出版社</a></li>',
        '<div class="infor-ad x"><img src="//oss.gstonegames.com/static/image/sample.jpg"></div>',
        "<p v-if=\"(curtLang=='sch')\">这是一款示例桌游。<br>用来演示从集石填表。</p>",
    ]
)


class MockProvider:
    """任意编号都返回同一款示例作品；编号 404 模拟不存在。"""

    async def page(self, game_id: str) -> str | None:
        return None if game_id == "404" else MOCK_PAGE


def gstone_provider() -> GstoneProvider:
    if get_settings().game_lookup_provider == "mock":
        return MockProvider()
    return HttpProvider()
