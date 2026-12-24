"""讲解正文的排版标记（S31，写法见 docs/domain/teaching-template.md §4）。"""

import re

_GRID = re.compile(r"^\s*▦.*$", re.M)  # 讲解里的格子示意图
_LAYOUT = re.compile(r"^\s*(?:[①-⑳·]|！)\s*|\n|｜", re.M)


def spoken(text: str) -> str:
    """讲解正文里要读的字：去掉示意图、分行和行首的标记（写法见 teaching-template.md §4）。"""
    return _LAYOUT.sub("", _GRID.sub("", text))
