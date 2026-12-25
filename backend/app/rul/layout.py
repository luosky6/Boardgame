"""讲解正文的排版标记（S31，写法见 docs/domain/teaching-template.md §4）。"""

import re

_GRID = re.compile(r"^\s*[▦▶].*$", re.M)  # 讲解里的格子示意图和动画
_LAYOUT = re.compile(r"^\s*(?:[①-⑳·]|！)\s*|\n|｜|[{}]", re.M)
_SCENE = re.compile(r"^▶ *(?:牌|格|骰|轨|物) +([^｜]+)｜([^｜]{0,24})｜([^｜]{0,40})$")
_INLINE = re.compile(r"\{([^{}\s]{1,12})\}")
FRAMES_MAX, ITEMS_MAX = 10, 12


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
            for item in row[1:].split("｜")[0].split():
                out.update(item.strip("[]()").split("@"))
                if item.startswith("["):
                    out.add("背面")
    return {x.strip("[]()") for x in out} - {""}
