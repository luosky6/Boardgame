"""讲解正文的排版标记（S31，写法见 docs/domain/teaching-template.md §4）。"""

import re

_GRID = re.compile(r"^\s*[▦▶].*$", re.M)  # 讲解里的格子示意图和动画
_LAYOUT = re.compile(r"^\s*(?:[①-⑳·]|！)\s*|\n|｜|[{}]", re.M)
_SCENE = re.compile(r"^▶ *(?:牌|格|骰|轨|物|桌|图) +([^｜]+)｜([^｜]{0,40})｜([^｜]{0,60})$")
# 大图上的 名称@横,竖,大小；大小后面加 ^ 是立着的（棋子、大楼、骰子），加 _ 是有厚度的板块
_SPOT = re.compile(r"^[^@]+@\d{1,3}(?:\.\d)?,\d{1,3}(?:\.\d)?(?:,\d{1,3}(?:\.\d)?[\^_]?)?$")
_INLINE = re.compile(r"\{([^{}\s]{1,12})\}")
FRAMES_MAX, ITEMS_MAX, ZONES_MAX = 12, 12, 8


def _table(cells: str) -> list[tuple[str, list[str]]]:
    """整张桌面的区域：名称和里面的东西；写法不对返回空。"""
    out = []
    for z in cells.split():
        if z in ("/", "×"):
            continue
        name, colon, items = z.partition(":")
        if not (name and colon):
            return []
        out.append((name, [i for i in items.split(",") if i]))
    return out


def spoken(text: str) -> str:
    """讲解正文里要读的字：去掉示意图、动画、分行和行首的标记（写法见 teaching-template.md §4）。"""
    return _LAYOUT.sub("", _GRID.sub("", text))


def prose(text: str, *, captions: bool = False) -> str:
    """给模型看的讲解：不带动画画面和 {}；captions 时留下动画的结果和说明（玩家可能正在问它）。"""
    out = []
    for x in text.split("\n"):
        if not x.strip().startswith("▶"):
            out.append(x)
        elif captions and (said := "，".join(filter(None, x.split("｜")[1:]))):
            out.append(f"动画：{said}")
    return re.sub(r"[{}]", "", "\n".join(out))


def _frames(text: str) -> list[str]:
    return [x.strip() for x in text.split("\n") if x.strip().startswith("▶")]


def scene_error(text: str) -> str | None:
    """动画写得不对时说明原因；没有动画或都写对返回空。"""
    rows = _frames(text)
    if len(rows) > FRAMES_MAX:
        return f"动画最多 {FRAMES_MAX} 个画面"
    for x in rows:
        m = _SCENE.match(x)
        if m is None:
            return f"动画这一行写法不对：{x[:20]}"
        if x.startswith("▶ 桌"):
            zones = _table(m[1])
            if not zones:
                return f"桌面要写成“区域:东西,东西”：{x[:20]}"
            if len(zones) > ZONES_MAX or sum(len(i) for _, i in zones) > 2 * ITEMS_MAX:
                return f"桌面最多 {ZONES_MAX} 个区域、{2 * ITEMS_MAX} 件东西：{x[:20]}"
            continue
        if x.startswith("▶ 图"):
            base, *spots = m[1].split()
            if "@" in base or not all(_SPOT.match(i) for i in spots):
                return f"大图要写成“底图 东西@横,竖”：{x[:20]}"
            if len(spots) > 2 * ITEMS_MAX:
                return f"大图上最多 {2 * ITEMS_MAX} 件东西：{x[:20]}"
            continue
        if not [i for i in m[1].split() if i != "×"]:
            return f"动画的这个画面没有内容：{x[:20]}"
        if len(m[1].split()) > ITEMS_MAX:
            return f"一个画面最多 {ITEMS_MAX} 项：{x[:20]}"
    return None


def art_names(text: str) -> set[str]:
    """正文里可能用到素材的名称：动画和示意图里的每一项，以及句子里的 {名称}。"""
    out = set(_INLINE.findall(text))
    for x in text.split("\n"):
        row = x.strip()
        if row.startswith(("▶", "▦")):
            cells = row[1:].split("｜")[0]
            if row.startswith("▶ 桌"):
                cells = " ".join(i.replace("#", "") for _, z in _table(cells[2:]) for i in z)
            elif row.startswith("▶ 图"):
                cells = " ".join(i.rpartition("@")[0] or i for i in cells.split()[1:])
            for item in cells.split():
                out.update(item.strip("[]()").split("@"))
                if item.lstrip("(").startswith("["):
                    out.add("背面")
    return {x.strip("[]()") for x in out} - {""}
