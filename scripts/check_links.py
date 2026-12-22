#!/usr/bin/env python3
"""文档链接检查（S11）：仓库里 Markdown 文件中的相对链接必须指向存在的文件或目录。

只检查相对路径（不检查 http(s)、mailto、纯锚点）；链接里的 `#锚点` 和 `:行号` 会去掉后再检查。
用法：python3 scripts/check_links.py（有失效链接时退出码 1）
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"node_modules", ".git", "dist", "backups", ".venv", ".pytest_cache", ".temp", "worktrees"}  # worktrees：.claude/worktrees 下其他会话的本地副本
LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
FENCE = re.compile(r"^\s*(```|~~~)")


def md_files() -> list[Path]:
    return [p for p in ROOT.rglob("*.md") if not SKIP_DIRS.intersection(p.relative_to(ROOT).parts)]


def main() -> int:
    bad: list[str] = []
    files = md_files()
    for f in files:
        in_fence = False
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if FENCE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for target in LINK.findall(re.sub(r"`[^`]*`", "", line)):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
                    continue
                path = re.sub(r"(#.*|:\d+(-\d+)?)$", "", target)
                if not path:
                    continue
                if not (f.parent / path).exists():
                    bad.append(f"{f.relative_to(ROOT)}:{n}: {target}")
    if bad:
        print("失效的相对链接：")
        print("\n".join(bad))
        return 1
    print(f"文档链接检查通过（{len(files)} 个 Markdown 文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
