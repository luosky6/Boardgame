"""模拟模型的建库回答（S24c）：开发演示和测试用，按提示词里的字段认出是哪一步，内容直接取自资料。

不是建库的提示词时返回 None。示例题统一以"示例题"开头，答题时按题目里的原句去资料里找。
"""

import re
from typing import Any

_PAGE = re.compile(r"【第 (\d+) 页】\n(.*?)(?=\n\n【第 \d+ 页】|\Z)", re.S)
_SECTION = re.compile(r"\[(S\d+)\] [^\n]*\n(.*?)(?=\n\n\[|\Z)", re.S)
_NEXT = re.compile(r"[。！？!?\n]|\.\s")


def _sentences(text: str) -> list[str]:
    return [x.strip() for x in _NEXT.split(text) if len(x.strip()) >= 8]


def _split(user: str) -> dict[str, Any]:
    out = []
    for page, text in _PAGE.findall(user):
        for block in re.split(r"\n\s*\n", text):
            lines = [x.strip() for x in block.splitlines() if x.strip()]
            if lines:
                out.append({"page": int(page), "title": lines[0][:20], "start": block.strip()[:30]})
    return {"sections": out, "groups": []}


def _patches(system: str, user: str) -> dict[str, Any]:
    out = []
    for code, text in _SECTION.findall(user)[:2]:
        for quote in _sentences(text)[:1]:
            row = {"text": quote[:100], "quote": quote[:60]}
            if '"source"' in system:
                out.append(row | {"source": code, "sections": [], "replaces": None})
            else:
                out.append(row | {"section": code})
    return {"patches": out, "synonyms": []}


def _tests(system: str, user: str) -> dict[str, Any]:
    asked = re.search(r"一共 (\d+) 道", system)
    count = int(asked[1]) if asked else 10
    if "规则书没有写到的" in system:
        return {
            "tests": [
                {"question": f"示例题：没写到的事 {i}", "expect": "规则没有写", "refs": []}
                for i in range(1, count + 1)
            ]
        }
    kind = "易错" if "容易答错" in system else "普通"
    found = [(c, x) for c, text in _SECTION.findall(user) for x in _sentences(text)]
    rows = [
        {
            "question": f"示例题：{kind}{i + 1}「{found[i % len(found)][1][:14]}」",
            "expect": found[i % len(found)][1][:60],
            "refs": [found[i % len(found)][0]],
        }
        for i in range(count if found else 0)
    ]
    return {"tests": rows}


def _lesson(user: str) -> dict[str, Any]:
    found = [
        (c, x)
        for c, text in re.findall(r"\[(S\d+)\] [^\n]*\n(.*?)(?=\n\n\[|\Z)", user, re.S)
        for x in _sentences(text)
    ]
    parts = ("GOAL", "SETUP", "TURN", "ACTION", "END", "PITFALL")
    return {
        "steps": [
            {"kind": k, "title": f"示例讲稿 {i + 1}", "text": x[:200], "refs": [c]}
            for i, k in enumerate(parts if found else ())
            for c, x in [found[i % len(found)]]
        ]
    }


def _numbered(key: str, user: str, row: dict[str, Any]) -> dict[str, Any]:
    numbers = re.findall(r"^第 (\d+) (?:条说明|题)：", user, re.M)
    return {key: [{"n": int(n), **row} for n in numbers]}


# 旧流程看 reason，整本规则（S29）看 verdict
NOTHING = {"reason": "NOT_IN_RULES", "verdict": "NOT_IN_RULES", "check": False}


def _answer(system: str, user: str) -> dict[str, Any]:
    m = re.search(r"示例题[:：][^「\n]*「([^」\n]+)」", user)
    if m:
        for code, text in re.findall(r"\[([SP]\d+)\] [^\n]*\n(.*?)(?=\n\n\[|\Z)", system, re.S):
            for x in _sentences(text):
                if m[1] in x:
                    return {
                        "reason": "ANSWERED",
                        "verdict": "ANSWERED",
                        "check": False,
                        "cites": [{"id": code, "quote": x[:60]}],
                        "conclusion": "示例结论",
                        "answer": x[:100],
                        "details": [],
                    }
    return NOTHING


def reply(system: str, user: str) -> dict[str, Any] | None:
    if '{"sections":[' in system:
        return _split(user)
    if '{"patches":[' in system:
        return _patches(system, user)
    if '{"steps":[' in system:
        return _lesson(user)
    if '{"tests":[' in system:
        return _tests(system, user)
    if '"grade"' in system:
        return _numbered("results", user, {"grade": "RIGHT", "note": "模拟判分"})
    if '"ok":true' in system:
        return _numbered("results", user, {"ok": True, "reason": ""})
    if "示例题:" in user:  # 提问前的隐私处理会把全角冒号变成半角
        return _answer(system, user)
    return None
