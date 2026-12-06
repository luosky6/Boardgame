#!/usr/bin/env python3
"""验收追溯（S11）：项目级 AC → 切片验收用例 → 引用它的自动化测试。

- 项目级 AC 来自 docs/quality/acceptance.md（"MVP 之后"、IoT、S12 的不算 MVP）。
- 切片用例来自 docs/slices/*/spec.md 的表格行：`| S4-AC-01 | ... | AC-01 |`，行内出现的 AC-xx 即它覆盖的项目级 AC；
  行内没写时，继承 spec 文件头"覆盖 AC："里列的项目级 AC。
- 测试引用来自 backend/tests、tests/smoke、apps/*/test、packages/*/test 里出现的切片用例编号，
  支持 `S4-AC-01~07`、`S10a-AC-01~04、06、07` 这种写法。

用法：
  python3 scripts/ac_trace.py            检查：每条 MVP 项目级 AC 至少有一个带测试的切片用例，否则退出码 1
  python3 scripts/ac_trace.py --markdown 输出追溯表（写进 docs/handover/testing.md）
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLICE_ID = r"S\d+[a-z]?"
ROW = re.compile(rf"^\|\s*({SLICE_ID})-AC-(\d+)\s*\|(.*)$")
PROJECT_AC = re.compile(r"(?<![\w-])AC-(\d+b?)")
REF = re.compile(rf"({SLICE_ID})-AC-(\d+)((?:\s*[~～、,，]\s*\d+)*)")
TEST_DIRS = [
    "backend/tests",
    "tests/smoke",
    "apps/miniapp/test",
    "apps/admin-web/test",
    "packages",
    ".github/workflows",
]
TEST_SUFFIXES = {".py", ".mjs", ".ts", ".tsx", ".js", ".yml"}


def project_acs() -> dict[str, tuple[str, bool]]:
    """AC 编号 → (场景, 是否 MVP)。"""
    out: dict[str, tuple[str, bool]] = {}
    for line in (ROOT / "docs/quality/acceptance.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\|\s*AC-(\d+b?)\s*\|\s*([^|]+)\|(.*)$", line)
        if m:
            mvp = "MVP 之后" not in m.group(3)
            out[m.group(1)] = (m.group(2).strip(), mvp)
    return out


def slice_cases() -> dict[str, set[str]]:
    """切片用例 → 它覆盖的项目级 AC。"""
    out: dict[str, set[str]] = {}
    for spec in sorted((ROOT / "docs/slices").glob("*/spec.md")):
        lines = spec.read_text(encoding="utf-8").splitlines()
        header: set[str] = set()
        for line in lines[:12]:
            if "覆盖 AC" in line:
                header = set(PROJECT_AC.findall(line.split("覆盖 AC", 1)[1].split("·")[0]))
        for line in lines:
            m = ROW.match(line)
            if m:
                case = f"{m.group(1)}-AC-{int(m.group(2)):02d}"
                out[case] = set(PROJECT_AC.findall(m.group(3))) or header
    return out


def _expand(sid: str, first: str, tail: str) -> list[str]:
    nums = [int(first)]
    for sep, n in re.findall(r"\s*([~～、,，])\s*(\d+)", tail):
        n = int(n)
        if sep in "~～":
            nums.extend(range(nums[-1] + 1, n + 1))
        else:
            nums.append(n)
    return [f"{sid}-AC-{x:02d}" for x in nums]


def test_refs() -> dict[str, set[str]]:
    """切片用例 → 引用它的测试文件。"""
    out: dict[str, set[str]] = defaultdict(set)
    for d in TEST_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if f.suffix not in TEST_SUFFIXES or "node_modules" in f.parts or not f.is_file():
                continue
            rel = str(f.relative_to(ROOT))
            for m in REF.finditer(f.read_text(encoding="utf-8", errors="ignore")):
                for case in _expand(*m.groups()):
                    out[case].add(rel)
    return out


def main() -> int:
    acs = project_acs()
    cases = slice_cases()
    refs = test_refs()
    by_ac: dict[str, list[str]] = defaultdict(list)
    for case, targets in cases.items():
        for ac in targets:
            by_ac[ac].append(case)
    missing = []
    rows = []
    for ac, (scene, mvp) in acs.items():
        covered = sorted(c for c in by_ac.get(ac, []) if refs.get(c))
        files = sorted({f for c in covered for f in refs[c]})
        if mvp and not covered:
            missing.append(ac)
        rows.append((ac, scene, mvp, covered, files))
    if "--markdown" in sys.argv:
        print("| AC | 场景 | 切片用例（有自动化测试的） | 测试文件 |")
        print("|---|---|---|---|")
        for ac, scene, mvp, covered, files in rows:
            if not mvp and not covered:
                print(f"| AC-{ac} | {scene} | MVP 之后 | — |")
                continue
            label = ("（MVP 之后）" if not mvp else "") + ("、".join(covered) or "**缺**")
            print(
                f"| AC-{ac} | {scene} | {label} | {'<br>'.join(f'`{f}`' for f in files) or '—'} |"
            )
        return 0
    uncovered_cases = sorted(
        c for c, t in cases.items() if t & {a for a, (_, m) in acs.items() if m} and not refs.get(c)
    )
    print(
        f"项目级 AC：{len(acs)} 条，其中 MVP {sum(1 for _, m in acs.values() if m)} 条；切片用例 {len(cases)} 条，有测试引用的 {sum(1 for c in cases if refs.get(c))} 条"
    )
    if uncovered_cases:
        print(
            "对应 MVP AC 但没有测试引用的切片用例（需要手工测试脚本覆盖或补测试）："
            + "、".join(uncovered_cases)
        )
    if missing:
        print("没有任何自动化测试覆盖的 MVP AC：" + "、".join(f"AC-{a}" for a in missing))
        return 1
    print("每条 MVP AC 都至少有一个带自动化测试的切片用例。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
