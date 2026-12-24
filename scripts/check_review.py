#!/usr/bin/env python3
"""审查记录检查：碰到高风险项的切片，标"已完成"前必须有 reviewer 的审查记录。

规则见 docs/architecture/agent-collaboration.md §5.1。从 S30、I1 开始适用，之前的切片不补。
用法：python3 scripts/check_review.py（有问题时退出码 1）
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIRST = {"S": 30, "I": 1}
ROW = re.compile(r"^\|\s*(([SI])(\d+)[a-z]?)\b[^|]*\|[^|]*\|[^|]*\|([^|]*)\|", re.M)
MIGRATION = re.compile(r"迁移\s*`?\d{4}")
RECORD = re.compile(r"reviewer.*?审到\s*`?([0-9a-f]{7,40})`?.*?必须改\s*(\d+)")


def field(card: str, name: str) -> str:
    match = re.search(rf"^- {name}：(.*)$", card, re.M)
    return match.group(1).strip() if match else ""


def commit_missing(sha: str) -> bool:
    """完整克隆里找不到这个提交时为真；浅克隆（CI）里无法判断，返回假。"""

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)

    shallow = git("rev-parse", "--is-shallow-repository")
    if shallow.returncode != 0 or shallow.stdout.strip() != "false":
        return False
    return git("cat-file", "-e", f"{sha}^{{commit}}").returncode != 0


def check(body: str) -> str | None:
    """返回问题说明；没有问题时返回 None。"""
    match = re.search(r"^## 当前状态.*?(?=^## |\Z)", body, re.S | re.M)
    card = match.group(0) if match else ""
    risk, review = field(card, "高风险项"), field(card, "审查")
    if not risk or risk.startswith("（"):
        return "状态卡没填「高风险项」"
    if risk.rstrip("。") == "无":
        if MIGRATION.search(body):
            return "「高风险项」写了无，但 tasks.md 提到了数据库迁移"
        return None
    record = RECORD.search(review)
    if not record:
        return "有高风险项，但「审查」不是「reviewer，审到 <提交号>，必须改 0」的格式"
    if int(record.group(2)) != 0:
        return f"审查还有 {record.group(2)} 条必须改"
    if commit_missing(record.group(1)):
        return f"审查记录里的提交 {record.group(1)} 不存在"
    return None


def main() -> int:
    spec = (ROOT / "SPEC.md").read_text(encoding="utf-8")
    route = spec[spec.index("## 12. ") : spec.index("## 13. ")]
    bad, checked = [], 0
    for sid, track, number, state in ROW.findall(route):
        if int(number) < FIRST[track] or "已完成" not in state:
            continue
        checked += 1
        tasks = ROOT / "docs/slices" / sid / "tasks.md"
        problem = check(tasks.read_text(encoding="utf-8")) if tasks.exists() else "没有 tasks.md"
        if problem:
            bad.append(f"{sid}：{problem}")
    if bad:
        print("审查记录有问题（规则见 docs/architecture/agent-collaboration.md §5.1）：")
        print("\n".join(bad))
        return 1
    print(f"审查记录检查通过（S30、I1 起适用，已检查 {checked} 个切片）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
