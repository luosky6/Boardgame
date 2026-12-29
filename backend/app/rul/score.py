"""按桌游算分（S35，GAM-18）：计分表的结构和计算。纯函数，不读数据库。

计分项只有固定的几种，不支持自由公式。全部用整数；没填的格子不当作 0。
"""

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StringConstraints,
    model_validator,
)

from app.rul.schemas import ArtName

PLAYERS_MAX, ROUNDS_MAX = 20, 30
SCORE_MIN, SCORE_MAX = -9999, 99999  # 和 gam.match_participant.score 一致

Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,23}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
Hint = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Points = Annotated[int, Field(strict=True, ge=-999, le=999)]
Bound = Annotated[int, Field(strict=True, ge=-999, le=999)]
Refs = Annotated[list[Annotated[str, StringConstraints(max_length=32)]], Field(min_length=1)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class _Item(_Strict):
    key: Key
    name: Name
    how: Hint  # 怎么数
    refs: Refs  # 规则库的条目编号
    art: ArtName | None = None  # 图标：这个版本的图片素材名称，没有这张图就不显示


class _Counted(_Item):
    min: Bound = 0
    max: Bound = 99

    @model_validator(mode="after")
    def _range(self) -> _Counted:
        if self.min > self.max:
            raise ValueError(f"{self.name}：下限大于上限")
        return self


class PointsItem(_Counted):
    """照填的分数。"""

    kind: Literal["POINTS"]


class CountItem(_Counted):
    """个数 × 每个几分。"""

    kind: Literal["COUNT"]
    per: Points


class GroupItem(_Counted):
    """每几个一组，舍去余数。"""

    kind: Literal["GROUP"]
    size: Annotated[int, Field(strict=True, ge=2, le=99)]
    per: Points

    @model_validator(mode="after")
    def _positive(self) -> GroupItem:
        if self.min < 0:
            raise ValueError(f"{self.name}：分组的个数不能是负数")
        return self


class CheckItem(_Item):
    """达成得固定分。"""

    kind: Literal["CHECK"]
    points: Points


class Option(_Strict):
    key: Key
    label: Name
    points: Points
    max_players: Annotated[int, Field(strict=True, ge=1, le=PLAYERS_MAX)] | None = None


class ChoiceItem(_Item):
    """几个选项里选一个，可以限制某个选项最多几人选。"""

    kind: Literal["CHOICE"]
    options: Annotated[list[Option], Field(min_length=2, max_length=10)]

    @model_validator(mode="after")
    def _unique(self) -> ChoiceItem:
        if len({o.key for o in self.options}) != len(self.options):
            raise ValueError(f"{self.name}：选项重复")
        return self


class TableItem(_Item):
    """按表取分：第 n 个数是 n 个时的得分，从 0 个开始。"""

    kind: Literal["TABLE"]
    scores: Annotated[list[Points], Field(min_length=2, max_length=100)]
    over: Literal["LAST", "REJECT"]  # 超出表：按最后一格算，或不能填


class SetItem(_Item):
    """成套符号：各自个数的平方相加，再加完整套数 × 每套几分。"""

    kind: Literal["SET"]
    symbols: Annotated[list[Name], Field(min_length=2, max_length=6)]
    symbol_art: Annotated[list[ArtName], Field(max_length=6)] = Field(default_factory=list)
    per_set: Points
    max: Annotated[int, Field(strict=True, ge=1, le=20)] = 20


Item = Annotated[
    PointsItem | CountItem | GroupItem | CheckItem | ChoiceItem | TableItem | SetItem,
    Field(discriminator="kind"),
]


class Tie(_Strict):
    """平局比什么：填过的计分项（比填的数量），或另外追问一个数字。"""

    item: Key | None = None
    ask: Key | None = None
    name: Name
    how: Hint | None = None
    win: Literal["HIGH", "LOW"] = "HIGH"
    min: Bound = 0
    max: Bound = 99
    refs: Refs
    art: ArtName | None = None

    @model_validator(mode="after")
    def _one(self) -> Tie:
        if (self.item is None) == (self.ask is None):
            raise ValueError("平局条件要么用填过的项，要么追问")
        if self.ask and not self.how:
            raise ValueError(f"{self.name}：追问要写怎么数")
        return self


class EndRule(_Strict):
    """逐轮记分什么时候结束：有人达到多少分，或打满几轮。"""

    points: Annotated[int, Field(strict=True, ge=1, le=9999)] | None = None
    rounds: Annotated[int, Field(strict=True, ge=1, le=ROUNDS_MAX)] | None = None

    @model_validator(mode="after")
    def _one(self) -> EndRule:
        if (self.points is None) == (self.rounds is None):
            raise ValueError("结束条件选一种：达到分数或打满轮数")
        return self


Value = (
    StrictBool
    | StrictInt
    | Annotated[str, StringConstraints(max_length=24)]
    | Annotated[list[StrictInt | None], Field(max_length=6)]
    | None
)
Cells = Annotated[dict[Key, Value], Field(max_length=30)]
Round = Annotated[list[Cells], Field(min_length=1, max_length=PLAYERS_MAX)]


class ScoreInput(_Strict):
    """填写的数量：每轮、每人、每项。一次结算的桌游只有一轮。"""

    rounds: Annotated[list[Round], Field(min_length=1, max_length=ROUNDS_MAX)]
    ties: Annotated[
        dict[Key, Annotated[list[StrictInt | None], Field(max_length=PLAYERS_MAX)]],
        Field(max_length=10),
    ] = Field(default_factory=dict)
    end: EndRule | None = None  # 空 = 用计分表里写的

    @model_validator(mode="after")
    def _same(self) -> ScoreInput:
        n = len(self.rounds[0])
        if any(len(r) != n for r in self.rounds) or any(len(v) != n for v in self.ties.values()):
            raise ValueError("每轮的人数要一样")
        return self


class Expect(_Strict):
    totals: list[StrictInt]
    winners: list[StrictInt] = Field(default_factory=list)  # 从 0 开始的列号
    ask: Key | None = None  # 还要追问哪一项
    ended: bool = True  # 逐轮的有没有达到结束条件


class Case(_Strict):
    """试算题：答案按规则人工算出。"""

    name: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    input: ScoreInput
    expect: Expect


class Sheet(_Strict):
    name: Annotated[str, StringConstraints(min_length=1, max_length=64)]
    mode: Literal["ONCE", "ROUNDS"] = "ONCE"
    win: Literal["HIGH", "LOW"] = "HIGH"
    items: Annotated[list[Item], Field(min_length=1, max_length=20)]
    ties: Annotated[list[Tie], Field(max_length=5)] = Field(default_factory=list)
    tie_note: Hint  # 平局怎么算，显示给玩家
    end: EndRule | None = None
    scope: Hint  # 适用范围
    refs: Refs  # 怎么算获胜、平局和结束的依据
    cases: Annotated[list[Case], Field(min_length=3, max_length=30)]

    @model_validator(mode="after")
    def _whole(self) -> Sheet:
        items = {x.key: x for x in self.items}
        keys = [*items, *(t.ask for t in self.ties if t.ask)]
        if len(set(keys)) != len(keys):
            raise ValueError("计分项编号重复")
        for t in self.ties:
            if t.item and not isinstance(items.get(t.item), _Counted):
                raise ValueError(f"{t.name}：平局只能比填了数量的项")
        if (self.mode == "ROUNDS") != (self.end is not None):
            raise ValueError("逐轮记分要写结束条件，一次结算不能写")
        times = ROUNDS_MAX if self.mode == "ROUNDS" else 1
        lo, hi = map(sum, zip(*(_bounds(x) for x in self.items), strict=True))
        if lo * times < SCORE_MIN or hi * times > SCORE_MAX:
            raise ValueError("总分可能超出对局得分的范围，请收紧数值范围")
        return self

    def all_art(self) -> set[str]:
        used = {x.art for x in (*self.items, *self.ties) if x.art}
        return used.union(*(x.symbol_art for x in self.items if isinstance(x, SetItem)))

    def all_refs(self) -> list[str]:
        used = (r for x in (*self.items, *self.ties, self) for r in x.refs)
        return list(dict.fromkeys(used))


class SheetFile(Sheet):
    """导入用的文件。"""

    edition_code: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,32}$")]


class BadInput(Exception):
    def __init__(self, message: str, item: str, player: int | None = None) -> None:
        super().__init__(message)
        self.message, self.item, self.player = message, item, player


class PlayerScore(BaseModel):
    parts: list[int | None]  # 每项得分，按计分表的顺序；逐轮的为各轮之和；没填完为空
    rounds: list[int | None]  # 每轮得分
    total: int | None
    rank: int | None  # 没填完，或还要追问平局时为空
    result: Literal["WIN", "LOSE", "DRAW", "NONE"]


class TieAsk(BaseModel):
    key: str
    name: str
    how: str
    min: int
    max: int
    players: list[int]  # 只问同分的人


class ScoreResult(BaseModel):
    players: list[PlayerScore]
    missing: int  # 还有几格没填
    ended: bool  # 逐轮的达到了结束条件；一次结算的填完就是
    ask: TieAsk | None
    winners: list[int]


def _bounds(x: Any) -> tuple[int, int]:
    """这一项最少和最多得几分。"""
    if isinstance(x, SetItem):
        n = len(x.symbols)
        ends = [0, n * x.max**2 + x.max * x.per_set, n * x.max**2, x.max * x.per_set]
    elif isinstance(x, CheckItem):
        ends = [0, x.points]
    elif isinstance(x, ChoiceItem):
        ends = [o.points for o in x.options]
    elif isinstance(x, TableItem):
        ends = list(x.scores)
    elif isinstance(x, CountItem):
        ends = [x.min * x.per, x.max * x.per]
    elif isinstance(x, GroupItem):
        ends = [x.min // x.size * x.per, x.max // x.size * x.per]
    else:
        ends = [x.min, x.max]
    return min(ends), max(ends)


def _whole_number(v: Any, lo: int, hi: int, name: str, key: str, player: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise BadInput(f"{name}：请填 {lo}~{hi} 的整数", key, player)
    return v


def _cell(x: Any, v: Any, player: int) -> int | None:
    """一格的得分；没填返回空。"""
    if v is None:
        return None
    if isinstance(x, CheckItem):
        if not isinstance(v, bool):
            raise BadInput(f"{x.name}：请选是或否", x.key, player)
        return x.points if v else 0
    if isinstance(x, ChoiceItem):
        for o in x.options:
            if o.key == v:
                return o.points
        raise BadInput(f"{x.name}：没有这个选项", x.key, player)
    if isinstance(x, SetItem):
        if not isinstance(v, list) or len(v) != len(x.symbols):
            raise BadInput(f"{x.name}：每种符号都要填", x.key, player)
        nums = [None if n is None else _whole_number(n, 0, x.max, x.name, x.key, player) for n in v]
        got = [n for n in nums if n is not None]
        if len(got) < len(nums):
            return None
        return sum(n * n for n in got) + min(got) * x.per_set
    if isinstance(x, TableItem):
        top = len(x.scores) - 1
        n = _whole_number(v, 0, top if x.over == "REJECT" else 999, x.name, x.key, player)
        return x.scores[min(n, top)]
    n = _whole_number(v, x.min, x.max, x.name, x.key, player)
    if isinstance(x, CountItem):
        return n * x.per
    if isinstance(x, GroupItem):
        return n // x.size * x.per
    return n


def _limits(sheet: Sheet, row: list[dict[str, Any]]) -> None:
    for x in sheet.items:
        if isinstance(x, ChoiceItem):
            for o in x.options:
                if o.max_players and sum(c.get(x.key) == o.key for c in row) > o.max_players:
                    raise BadInput(f"{x.name}：“{o.label}”最多 {o.max_players} 人选", x.key)


def _break(sheet: Sheet, data: ScoreInput, tied: list[int]) -> tuple[list[int], TieAsk | None]:
    """同分的人依次比平局条件；缺数字时返回要追问什么。"""
    for t in sheet.ties:
        if len(tied) < 2:
            break
        if t.item:
            nums = {p: sum(int(r[p][t.item]) for r in data.rounds) for p in tied}  # type: ignore[arg-type,misc]
        else:
            key = t.ask or ""
            given = data.ties.get(key) or [None] * len(data.rounds[0])
            nums = {}
            for p in tied:
                v = given[p]
                if v is None:
                    ask = TieAsk(
                        key=key, name=t.name, how=t.how or "", min=t.min, max=t.max, players=tied
                    )
                    return [], ask
                nums[p] = _whole_number(v, t.min, t.max, t.name, key, p)
        best = max(nums.values()) if t.win == "HIGH" else min(nums.values())
        tied = [p for p in tied if nums[p] == best]
    return tied, None


def calculate(sheet: Sheet, data: ScoreInput) -> ScoreResult:
    if sheet.mode == "ONCE" and (len(data.rounds) != 1 or data.end):
        raise BadInput("这款桌游只结算一次", "")
    known = {x.key for x in sheet.items}
    count = len(data.rounds[0])
    for row in data.rounds:
        for p, cells in enumerate(row):
            if extra := set(cells) - known:
                raise BadInput("计分表里没有这一项", min(extra), p)
        _limits(sheet, row)

    missing = 0
    players: list[PlayerScore] = []
    for p in range(count):
        grid = [[_cell(x, row[p].get(x.key), p) for x in sheet.items] for row in data.rounds]
        missing += sum(c is None for line in grid for c in line)
        parts = [_sum(col) for col in zip(*grid, strict=True)]
        players.append(
            PlayerScore(
                parts=parts,
                rounds=[_sum(line) for line in grid],
                total=_sum(parts),
                rank=None,
                result="NONE",
            )
        )
    out = ScoreResult(players=players, missing=missing, ended=False, ask=None, winners=[])
    if missing:
        return out

    totals = [p.total or 0 for p in players]
    end = data.end or sheet.end
    out.ended = (
        end is None
        or (end.points is not None and max(totals) >= end.points)
        or (end.rounds is not None and len(data.rounds) >= end.rounds)
    )
    if count == 1:
        return out  # 一个人玩只算总分，没有名次
    sign = 1 if sheet.win == "HIGH" else -1
    best = max(t * sign for t in totals)
    top = [i for i, t in enumerate(totals) if t * sign == best]
    out.winners, out.ask = _break(sheet, data, top)
    if out.ask:
        return out
    for i, x in enumerate(players):
        if i in out.winners:
            x.rank, x.result = 1, "WIN" if len(out.winners) == 1 else "DRAW"
        elif i in top:
            x.rank, x.result = 1 + len(out.winners), "LOSE"
        else:
            x.rank, x.result = 1 + sum(t * sign > totals[i] * sign for t in totals), "LOSE"
    return out


def _sum(nums: Any) -> int | None:
    got = list(nums)
    return None if any(n is None for n in got) else sum(got)


def failures(sheet: Sheet) -> list[str]:
    """试算题里算错的，写明差在哪。"""
    bad = []
    for c in sheet.cases:
        try:
            got = calculate(sheet, c.input)
        except BadInput as e:
            bad.append(f"{c.name}：{e.message}")
            continue
        now = Expect(
            totals=[p.total if p.total is not None else SCORE_MIN - 1 for p in got.players],
            winners=got.winners,
            ask=got.ask.key if got.ask else None,
            ended=got.ended,
        )
        if now != c.expect:
            bad.append(f"{c.name}：应为 {c.expect.model_dump()}，算出 {now.model_dump()}")
    return bad
