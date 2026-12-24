"""模拟模型的建库回答（S24c）：开发演示和测试用，按提示词里的字段认出是哪一步，内容直接取自资料。

不是建库的提示词时返回 None。示例题统一以"示例题"开头，答题时按题目里的原句去资料里找。
"""

import re
from typing import Any

# 整本规则的段落（S29）：[R3-2]（扩展：某某） 正文；旧格式是 [S001] 标题，换行后才是正文
_SEGMENT = re.compile(
    r"^\[([RGEFA][A-Z]?\d+-\d+)\](（扩展：[^）]*）)? (.*?)(?=\n\n|\Z)", re.S | re.M
)
_SECTION = re.compile(r"\[([SP]\d+)\] [^\n]*\n(.*?)(?=\n\n\[|\Z)", re.S)
_NEXT = re.compile(r"[。！？!?\n]|\.\s")


def _sentences(text: str) -> list[str]:
    return [x.strip() for x in _NEXT.split(text) if len(x.strip()) >= 8]


def _found(text: str) -> list[tuple[str, str]]:
    """资料里的 (编号, 正文)。"""
    return [(code, body) for code, _, body in _SEGMENT.findall(text)] or _SECTION.findall(text)


def _pitfalls(system: str) -> dict[str, Any]:
    return {
        "patches": [
            {"text": x[:100], "example": "", "refs": [code], "quote": x[:60]}
            for code, text in _found(system)[:3]
            for x in _sentences(text)[:1]
        ]
    }


def _notes(system: str, user: str) -> dict[str, Any]:
    about = [code for code, _ in _found(system)[:1]]
    return {
        "patches": [
            {"text": x[:100], "source": c, "quote": x[:60], "sections": about, "replaces": None}
            for c, text in re.findall(r"\[([A-Z]+\d+-\d+)\][^\n]*\n(.*?)(?=\n\n\[|\Z)", user, re.S)
            for x in _sentences(text)[:1]
        ]
    }


def _diffs(system: str) -> dict[str, Any]:
    codes = [code for code, _ in _found(system)]
    row = {"topic": "示例差别", "zh": "中文版这样写", "other": "外文版那样写"}
    return {"diffs": [{**row, "zh_ref": codes[0], "other_ref": codes[-1]}] if codes else []}


def _tests(system: str, user: str) -> dict[str, Any]:
    asked = re.search(r"一共 (\d+) 道", user)
    count = int(asked[1]) if asked else 10
    if "规则书没有写到的" in user:
        return {
            "tests": [
                {"question": f"示例题：没写到的事 {i}", "expect": "规则没有写", "refs": []}
                for i in range(1, count + 1)
            ]
        }
    ext = re.search(r"扩展“([^”]+)”", user)
    kind = (
        f"扩展{ext[1]}"
        if ext
        else next((v for k, v in (("容易答错", "易错"), ("合起来", "组合")) if k in user), "普通")
    )
    mark = f"（扩展：{ext[1]}）" if ext else ""
    found = [
        (code, x)
        for code, of, text in _SEGMENT.findall(system)
        if of == mark
        for x in _sentences(text)
    ]
    rows = [
        {
            "question": f"示例题：{kind}{i + 1}「{found[i % len(found)][1][:14]}」",
            "expect": found[i % len(found)][1][:60],
            "refs": [found[i % len(found)][0]],
        }
        for i in range(count if found else 0)
    ]
    return {"tests": rows}


def _outline(system: str) -> dict[str, Any]:
    codes = [c for c, text in _found(system) for _ in _sentences(text)]
    parts: list[tuple[str, str, str | None]] = [
        (k, "OPENING", None) for k in ("GOAL", "SETUP", "TURN", "ACTION", "END", "DEMO")
    ]
    parts.append(("PITFALL", "LATER", "示例情况"))
    return {
        "roles": [],
        "units": [
            {
                "kind": kind,
                "stage": stage,
                "title": f"示例讲解 {i + 1}",
                "trigger": trigger,
                "refs": [codes[i % len(codes)]],
            }
            for i, (kind, stage, trigger) in enumerate(parts if codes else ())
        ],
    }


def _units(system: str, user: str) -> dict[str, Any]:
    texts = dict(_found(system))
    return {
        "steps": [
            {"n": int(n), "text": _sentences(texts[c])[0][:150], "example": None, "refs": [c]}
            for n, c in re.findall(r"^第 (\d+) 个（.*（([A-Z0-9-]+)）$", user, re.M)
            if _sentences(texts.get(c, ""))
        ]
    }


def _quiz(system: str) -> dict[str, Any]:
    found = [(c, x) for c, text in _found(system) for x in _sentences(text)[:1]][:3]
    return {
        "quiz": [
            {"question": f"学完示例 {i + 1}", "expect": x[:60], "refs": [c]}
            for i, (c, x) in enumerate(found)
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
        for code, text in _found(system):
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
    # 建库：资料在 system，任务在 user。旧格式判分的任务在 system
    if '{"diffs":[' in user:
        return _diffs(system)
    if '{"points":[' in user:
        return {
            "points": [
                {"text": "示例：这里没有写清楚", "refs": [code]} for code, _ in _found(system)[:1]
            ]
        }
    if '{"synonyms":[' in user:
        return {"synonyms": []}
    if '{"patches":[' in user:
        return _notes(system, user) if '"source"' in user else _pitfalls(system)
    if '{"units":[' in user:
        return _outline(system)
    if '{"steps":[' in user:
        return _units(system, user)
    if '{"quiz":[' in user:
        return _quiz(system)
    if '{"answers":[' in system:
        return _numbered("answers", user, {"answer": "示例回答", "used": [1]})
    if '{"tests":[' in user:
        return _tests(system, user)
    if '"grade"' in system + user:
        return _numbered("results", user, {"grade": "RIGHT", "note": "模拟判分"})
    if '"ok":true' in user:
        return _numbered("results", user, {"ok": True, "reason": ""})
    if "示例题:" in user:  # 提问前的隐私处理会把全角冒号变成半角
        return _answer(system, user)
    return None
