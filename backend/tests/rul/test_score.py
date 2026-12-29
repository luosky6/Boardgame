"""S35 算分的计算核心（纯函数）：S35-AC-01~06。5 款计分表的答案按规则人工算出。"""

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.rul.score import BadInput, ScoreInput, Sheet, SheetFile, calculate, failures

FOLDER = Path(__file__).parents[2] / "seeds" / "score_sheets"
FILES = sorted(FOLDER.glob("*.json"))


def load(name: str) -> SheetFile:
    return SheetFile.model_validate_json((FOLDER / f"{name}.json").read_text(encoding="utf-8"))


def one(*cells: dict[str, Any], **kw: Any) -> ScoreInput:
    return ScoreInput.model_validate({"rounds": [list(cells)], **kw})


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_sheets_pass_their_cases(path: Path) -> None:
    """S35-AC-01：5 款计分表的全部试算题都对；答案改错会被查出来。"""
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert failures(SheetFile.model_validate(raw)) == []
    wrong = copy.deepcopy(raw)
    wrong["cases"][0]["expect"]["totals"][0] += 1
    assert len(failures(SheetFile.model_validate(wrong))) == 1


def test_five_sheets() -> None:
    assert len(FILES) == 5


def wonders(coins: int, blue: int) -> dict[str, Any]:
    zero = {"wonder": 0, "military": 0, "yellow": 0, "green": [0, 0, 0], "purple": 0}
    return zero | {"coins": coins, "blue": blue}


def test_tie_uses_filled_item() -> None:
    """S35-AC-02：同分比金币，不追问；金币也相同就共同获胜。"""
    got = calculate(load("seven-wonders"), one(wonders(4, 10), wonders(5, 10), wonders(0, 0)))
    assert got.ask is None and got.winners == [1]
    assert [p.rank for p in got.players] == [2, 1, 3]
    assert [p.result for p in got.players] == ["LOSE", "WIN", "LOSE"]
    got = calculate(load("seven-wonders"), one(wonders(4, 10), wonders(4, 10), wonders(0, 0)))
    assert got.winners == [0, 1]
    assert [(p.rank, p.result) for p in got.players] == [(1, "DRAW"), (1, "DRAW"), (3, "LOSE")]


def birds(n: int) -> dict[str, Any]:
    return {"birds": n, "bonus": 0, "goals": 0, "eggs": 0, "cached": 0, "tucked": 0}


def test_tie_asks_only_tied_players() -> None:
    """S35-AC-03：只追问同分的两人；没问完不给名次。"""
    cells = [birds(50), birds(20), birds(50)]
    got = calculate(load("wingspan"), one(*cells))
    assert got.ask and got.ask.key == "food" and got.ask.players == [0, 2]
    assert [p.rank for p in got.players] == [None] * 3 and got.winners == []
    got = calculate(load("wingspan"), one(*cells, ties={"food": [1, None, 3]}))
    assert got.ask is None and got.winners == [2]


def test_rounds_end_and_low_wins() -> None:
    """S35-AC-04：65 分继续，66 分结束，分数最少的获胜；目标分数和固定轮数可以改。"""
    sheet = load("six-nimmt")

    def play(*rounds: tuple[int, int], end: dict[str, int] | None = None) -> Any:
        rows = [[{"heads": h} for h in r] for r in rounds]
        return calculate(sheet, ScoreInput.model_validate({"rounds": rows, "end": end}))

    assert not play((40, 1), (25, 9)).ended
    got = play((40, 1), (26, 9))
    assert got.ended and got.winners == [1]
    assert got.players[0].rounds == [40, 26] and got.players[0].total == 66
    assert play((40, 1), end={"points": 40}).ended
    assert not play((70, 1), end={"rounds": 2}).ended
    assert play((1, 1), (2, 1), end={"rounds": 2}).ended


def test_missing_is_not_zero() -> None:
    """S35-AC-05：没填的不当作 0，不给名次；成套符号缺一种也算没填。"""
    a = wonders(3, 1) | {"green": [1, None, 0]}
    b = wonders(3, 1)
    del b["yellow"]
    got = calculate(load("seven-wonders"), one(a, b))
    assert got.missing == 2 and not got.ended and got.winners == []
    assert [p.total for p in got.players] == [None, None]
    assert got.players[0].parts == [0, 1, 0, 1, 0, None, 0]


def city(state: str) -> dict[str, Any]:
    return {"cost": 10, "types": False, "city": state, "extra": 0}


def test_bad_input_names_the_item() -> None:
    """S35-AC-06：两人都选第一个完成；数量超范围、类型不对、多出的项都指明哪一项。"""
    sheet = load("citadels")
    with pytest.raises(BadInput) as e:
        calculate(sheet, one(city("first"), city("first")))
    assert e.value.item == "city" and "最多 1 人" in e.value.message
    for change, item in (
        ({"cost": -1}, "cost"),
        ({"cost": True}, "cost"),
        ({"types": 1}, "types"),
        ({"city": "second"}, "city"),
        ({"other": 1}, "other"),
    ):
        with pytest.raises(BadInput) as e:
            calculate(sheet, one(city("none"), city("none") | change))
        assert (e.value.item, e.value.player) == (item, 1)
    with pytest.raises(ValidationError):
        one({"cost": 1.5})
    with pytest.raises(BadInput):
        calculate(sheet, ScoreInput.model_validate({"rounds": [[city("none")]] * 2}))


def test_table_item() -> None:
    """查表：超出的按最后一格，或不能填。"""

    def sheet(over: str) -> Sheet:
        raw = load("azul").model_dump(exclude={"edition_code"})
        raw["items"][3] = {
            "kind": "TABLE",
            "key": "colors",
            "name": "名次",
            "how": "按表",
            "refs": ["R4"],
            "scores": [0, 1, 3, 6],
            "over": over,
        }
        return Sheet.model_validate(raw)

    cells = {"track": 0, "rows": 0, "columns": 0}
    got = [
        calculate(sheet("LAST"), one(cells | {"colors": n})).players[0].total for n in (0, 2, 3, 9)
    ]
    assert got == [0, 3, 6, 6]
    with pytest.raises(BadInput):
        calculate(sheet("REJECT"), one(cells | {"colors": 4}))


def test_solo_has_no_rank() -> None:
    got = calculate(load("wingspan"), one(birds(30)))
    p = got.players[0]
    assert (p.total, p.rank, p.result, got.ended) == (30, None, "NONE", True)


@pytest.mark.parametrize(
    "change",
    [
        {"items": []},
        {"cases": []},
        {"end": {"points": 10}},
        {"mode": "ROUNDS"},
        {"refs": []},
        {"ties": [{"item": "colour", "name": "x", "refs": ["R1"]}]},
        {"ties": [{"ask": "rows", "name": "x", "how": "y", "refs": ["R1"]}]},
        {"formula": "a+b"},
    ],
)
def test_sheet_is_checked(change: dict[str, Any]) -> None:
    raw = load("azul").model_dump()
    with pytest.raises(ValidationError):
        SheetFile.model_validate(raw | change)
