#!/usr/bin/env python3
"""规则文件长度检查：CLAUDE.md 和 AGENTS.md 只写长期有效的规则和指向（SPEC §13.2 第 8 条）。

用法：python3 scripts/check_doc_size.py（超长时退出码 1）
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"CLAUDE.md": 100, "AGENTS.md": 100}


def main() -> int:
    bad = []
    for name, limit in LIMITS.items():
        lines = len((ROOT / name).read_text(encoding="utf-8").splitlines())
        if lines > limit:
            bad.append(f"{name} 有 {lines} 行，上限 {limit}")
    if bad:
        print("规则文件过长：")
        print("\n".join(bad))
        print("进度、范围、业务规则和一次性的决定写到 SPEC §13.2 指定的地方，这里只留链接。")
        return 1
    print("规则文件长度检查通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
