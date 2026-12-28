"""S31 按本桌情况选讲解单元：纯函数（S31-AC-01~03、09、10、12）。"""

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.rul.layout import art_names, prose, scene_error, spoken
from app.rul.schemas import LessonEdit
from app.rul.service import lesson_path as paths
from app.rul.service.lesson_path import Situation


def unit(title: str, kind: str, stage: str = "OPENING", **kw: Any) -> Any:
    base = {"text": title, "example": None, "trigger": None, "refs": ["S01"], "confirmed_at": 1}
    base["note"] = None
    when = {k: kw.pop(k) for k in list(kw) if k not in base}
    return SimpleNamespace(id=title, title=title, kind=kind, stage=stage, when=when, **(base | kw))


STEPS = [
    unit("目标", "GOAL"),
    unit("两人布置", "SETUP", max_players=2, min_players=2),
    unit("多人布置", "SETUP", min_players=3),
    unit("基础回合", "TURN", not_exts=["SEA"]),
    unit("海洋回合", "TURN", exts=["SEA"]),
    unit("休息", "ACTION", "LATER", trigger="标记走到头"),
    unit("猫族", "ROLE", "ROLE", roles=["CAT"]),
    unit("鹰族", "ROLE", "ROLE", roles=["EAGLE"], exts=["SEA"]),
    unit("容易错", "PITFALL", "LATER", trigger="停靠时"),
    unit("结束", "END"),
]


def names(at: Situation) -> list[str]:
    return [x.title for x in paths.choose(STEPS, at)]


def test_players_and_expansions():
    """AC-01、02：只有本桌人数的布置；扩展替换的做法不会同时出现。"""
    assert names(Situation(2)) == ["目标", "两人布置", "基础回合", "结束", "休息", "容易错"]
    sea = names(Situation(4, frozenset({"SEA"})))
    assert sea[:4] == ["目标", "多人布置", "海洋回合", "结束"] and "基础回合" not in sea


def test_roles():
    """AC-03：只有选的角色；没定时没有；换角色不影响其他单元。"""
    cat = names(Situation(4, roles=frozenset({"CAT"})))
    assert "猫族" in cat and "鹰族" not in cat
    both = frozenset({"CAT", "EAGLE"})
    assert "鹰族" not in names(Situation(4, roles=both))  # 要有扩展
    assert "鹰族" in names(Situation(4, frozenset({"SEA"}), both))
    assert [x for x in cat if x != "猫族"] == names(Situation(4))


def test_route_ready():
    """AC-09：开局前有一个从没审过就不能用，被退回的只跳过；用到再看、角色没确认不影响。单人要有单人内容。"""
    assert paths.route(STEPS, Situation(2)).ready
    alone = paths.route(STEPS, Situation(1))
    assert not alone.ready and not alone.solo
    waiting = [unit("目标", "GOAL", confirmed_at=None), *STEPS[1:]]
    assert not paths.route(waiting, Situation(2)).ready
    for note in ("CHANGED", "TEST"):
        back = [unit("目标", "GOAL", confirmed_at=None, note=note), *STEPS[1:]]
        got = paths.route(back, Situation(2))
        assert got.ready and got.waiting == 1
    none = [unit(x.title, x.kind, confirmed_at=None, note="CHANGED") for x in STEPS]
    assert not paths.any_ready(none, [])  # 一段确认过的都没有
    later = [*STEPS[:5], unit("休息", "ACTION", "LATER", trigger="x", confirmed_at=None), STEPS[-1]]
    assert paths.route(later, Situation(2)).ready
    solo = [*STEPS, unit("单人布置", "SETUP", max_players=1)]
    assert paths.route(solo, Situation(1)).ready


def test_check_lists_gaps():
    """AC-12：缺的种类按人数和扩展分别列出，没写单人内容的只说明不提供。"""
    steps = [x for x in STEPS if x.title != "两人布置"]
    rows = paths.check(steps, frozenset(), range(1, 5))
    assert [x.issues for x in rows] == [
        ("NO_SOLO",),
        ("MISSING_SETUP", "MISSING_DEMO"),
        *[("MISSING_DEMO",)] * 2,
    ]
    assert paths.combos(["A", "B"]) == [
        frozenset(),
        frozenset({"A"}),
        frozenset({"B"}),
        frozenset({"A", "B"}),
    ]
    many = [*STEPS, *(unit(f"多{i}", "ACTION", text="字" * 200) for i in range(16))]
    assert paths.check(many, frozenset(), [3])[0].issues == ("MISSING_DEMO", "TOO_MANY", "TOO_LONG")
    assert paths.any_ready(STEPS, ["SEA"]) and not paths.any_ready(STEPS[1:], ["SEA"])


def test_first_turn_is_optional():
    """AC-04：第一回合可以不看，没确认不影响整条路线，也不算进步数和字数。"""
    waiting = unit("第一回合", "DEMO", text="字" * 200, confirmed_at=None)
    assert paths.route([*STEPS, waiting], Situation(3)) == paths.route(STEPS, Situation(3))


def test_check_first_turn():
    """AC-12：缺第一回合只提醒；各角色玩法不同时，每个角色都要有自己的。"""

    def issues(steps: list[Any], *exts: str) -> tuple[str, ...]:
        return paths.check(steps, frozenset(exts), [3])[0].issues

    assert issues(STEPS) == ("MISSING_DEMO",) and paths.route(STEPS, Situation(3)).ready
    assert issues([*STEPS, unit("第一回合", "DEMO")]) == ()
    cat = [*STEPS, unit("猫族第一回合", "DEMO", "ROLE", roles=["CAT"])]
    assert issues(cat) == () and issues(cat, "SEA") == ("MISSING_DEMO",)


def test_rev():
    """AC-10：正文、例子、依据改了标识就变；条件和顺序不影响。"""
    a = unit("目标", "GOAL")
    assert paths.rev(a) == paths.rev(unit("目标", "GOAL", min_players=2))
    for change in ({"text": "改"}, {"example": "例"}, {"refs": ["S02"]}):
        assert paths.rev(unit("目标", "GOAL", **change)) != paths.rev(a)


def test_explain():
    """AC-08：依据对得上、适合本桌、已确认的才给；正在看的不给。"""
    steps = [*STEPS, unit("停靠", "ACTION", "LATER", trigger="x", refs=["S03"])]
    at = Situation(2)
    found = paths.explain(steps, at, ["S03"])
    assert found is not None and found.title == "停靠"
    assert paths.explain(steps, at, ["S03"], skip="停靠") is None
    assert paths.explain(steps, at, []) is None and paths.explain(steps, at, ["S99"]) is None
    assert paths.explain(steps, Situation(1), ["S03"]) is None
    # 都对得上时给更专门的
    steps.append(unit("细讲停靠", "ACTION", "LATER", trigger="x", refs=["S03"], min_players=2))
    wide = unit("一大段", "ACTION", "LATER", trigger="x", refs=["S03", "S02"])
    got = paths.explain([wide, *steps], at, ["S03"])
    assert got is not None and got.title == "停靠"


def test_spoken_length_ignores_layout():
    """和 packages/labels 的 lessonLength 同一例。"""
    assert len(spoken("① 放一块。\n▦ 甲 ★ 乙\n· 名次｜钱\n！斜着不算")) == 11


def test_unit_limit_counts_spoken_words():
    base = {"kind": "ACTION", "title": "甲", "refs": ["S001"]}
    LessonEdit(**base, text="字" * 200 + "\n▦ 甲 甲 ★ 乙")
    for bad in ("字" * 201, "▦ 甲 ★ 乙"):
        with pytest.raises(ValidationError):
            LessonEdit(**base, text=bad)


def test_scenes_and_art_names():
    good = "▶ 牌 8 [9]@+5｜8点｜暗牌不算\n▶ 格 甲 ★ · ×｜｜"
    assert spoken("一段{锁}。\n" + good) == "一段锁。"
    assert scene_error(good) is None
    assert art_names("用{锁}。\n" + good) >= {"锁", "8", "9", "+5", "背面", "甲"}
    for bad in (
        "▶ 牌 8 9",
        "▶ 飞 8｜｜",
        "▶ 牌 8｜｜" + "字" * 61,
        "▶ 牌 8｜｜\n" * 13,
        "▶ 牌 ×｜｜",
    ):
        assert scene_error(bad), bad
    table = "▶ 桌 牌库:[?] 弃牌堆: / 你:(8),#胜利点｜｜"
    assert scene_error(table) is None and art_names(table) >= {"8", "胜利点", "背面"}
    assert scene_error("▶ 桌 牌库 你:8｜｜")
    assert scene_error("▶ 牌 ×｜｜")
    board = "▶ 图 版图 (战士)@30,40.5,8 ([牌])@50,60 ◎@30,40 ⌕@30,40,2｜移动｜\n▶ 图 角色卡｜看卡｜"
    assert scene_error(board) is None
    assert art_names(board) >= {"版图", "战士", "牌", "背面", "角色卡"}
    assert scene_error("▶ 图 版图 战士@30,40,8^ 板块@50,60,7.8_｜｜") is None
    assert scene_error("▶ 图 版图 战士@30,40^｜｜")
    for bad in ("▶ 图 战士@30,40｜｜", "▶ 图 版图 战士｜｜", "▶ 图 版图 战士@30｜｜"):
        assert scene_error(bad), bad
    assert scene_error("▶ 图 版图 " + "圈@1,1 " * 25 + "｜｜")
    assert scene_error("▶ 牌 8｜" + "长" * 40 + "｜" + "长" * 60) is None
    assert scene_error("▶ 牌 8｜" + "长" * 41 + "｜") and scene_error("▶ 牌 8｜｜" + "长" * 61)
    assert prose("用{锁}。\n" + good) == "用锁。"
    assert prose(good, captions=True) == "动画：8点，暗牌不算"
    assert scene_error("▶ 骰 " + "1 " * 13 + "｜｜")
