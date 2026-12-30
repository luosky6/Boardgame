"""GAM 对外的数据结构（接口和公开 service 共用）。"""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.reasons import ReasonItem
from app.plt.service import dicts

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
CodeText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

TitleKind = Literal["BASE", "EXPANSION"]
TermKind = Literal["MECHANIC", "STAFF_TAG", "CATEGORY", "SUBCATEGORY"]
RelationKind = Literal["REQUIRES", "COMPATIBLE_WITH", "LANGUAGE_VARIANT_OF"]
CopyStatus = Literal[
    "ON_SHELF", "ON_TABLE", "TO_RESHELVE", "INSPECTION", "MAINTENANCE", "RETIRED", "RENTED"
]
# 状态接口能直接设的状态；在桌、待归位只能经登记、释放产生（S6）
ManualStatus = Literal["ON_SHELF", "INSPECTION", "MAINTENANCE", "RETIRED"]
TagKind = Literal["NFC", "QR", "UHF"]
ArrivalStatus = Literal["ARRIVED", "CROWDFUNDING", "IN_TRANSIT"]  # S16 到店状态
ShipPrecision = Literal["MONTH", "DAY"]
ShowcaseStrategy = Literal["PLAYS", "POPULAR", "RATING", "MANUAL"]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- 词表 ----------


class TermOut(_Out):
    id: uuid.UUID
    kind: TermKind
    name: str
    sort: int
    active: bool
    parent_id: uuid.UUID | None = None  # 细分所属的大类（S54）


class TermIn(BaseModel):
    kind: TermKind
    name: ShortText
    sort: int = 0
    parent_id: uuid.UUID | None = None  # 细分必填，其他类型不能填

    @model_validator(mode="after")
    def _parent(self) -> TermIn:
        if (self.kind == "SUBCATEGORY") != (self.parent_id is not None):
            raise ValueError("细分要选所属大类，其他类型不能选")
        return self


class TermUpdate(BaseModel):
    name: ShortText
    sort: int = 0
    active: bool = True


class MechanicAliasOut(_Out):
    """集石机制名称 → 本店机制（S28d）。"""

    id: uuid.UUID
    alias: str
    term_id: uuid.UUID


class MechanicAliasIn(BaseModel):
    alias: ShortText
    term_id: uuid.UUID


class AliasDefaultsOut(BaseModel):
    added: int
    kept: int  # 已有的集石名称，不覆盖
    skipped: int  # 本店词表里没有对应的机制


class CategoryDefaultsOut(BaseModel):
    added: int  # 补上的大类和细分
    classified: int  # 归了类的桌游


# ---------- 作品 ----------


class TutorialLink(BaseModel):
    title: ShortText
    url: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class _TitleFields(BaseModel):
    name: Name
    aliases: list[Name] = Field(default_factory=list, max_length=10)
    difficulty: int = Field(ge=1, le=5)
    min_players: int = Field(ge=1, le=99)
    max_players: int = Field(ge=1, le=99)
    best_players: list[int] = Field(default_factory=list, max_length=20)
    skip_players: list[int] = Field(default_factory=list, max_length=20)  # 区间里不支持的
    duration_min: int = Field(gt=0, le=1440)
    cover_url: Annotated[str, StringConstraints(max_length=500)] | None = None
    rules_summary: Annotated[str, StringConstraints(max_length=2000)] | None = None
    tutorial_links: list[TutorialLink] = Field(default_factory=list, max_length=10)
    listed: bool = True
    term_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    # 到店状态（S16 spec §2）：预计发货只用于众筹中；到月时存当月 1 日
    arrival_status: ArrivalStatus = "ARRIVED"
    ship_on: date | None = None
    ship_precision: ShipPrecision | None = None
    arrived_on: date | None = None

    @model_validator(mode="after")
    def _players(self) -> _TitleFields:
        if self.min_players > self.max_players:
            raise ValueError("人数下限不能大于上限")
        self.best_players = sorted(set(self.best_players))
        self.skip_players = sorted(set(self.skip_players))
        if any(not self.min_players < n < self.max_players for n in self.skip_players):
            raise ValueError("不支持的人数要在下限和上限之间")
        ok = set(range(self.min_players, self.max_players + 1)) - set(self.skip_players)
        if not set(self.best_players) <= ok:
            raise ValueError("最佳人数要在支持的人数里")
        return self

    @model_validator(mode="after")
    def _arrival(self) -> _TitleFields:
        if self.arrival_status != "CROWDFUNDING" or self.ship_on is None:
            self.ship_on = None
            self.ship_precision = None
        else:
            self.ship_precision = self.ship_precision or "DAY"
            if self.ship_precision == "MONTH":
                self.ship_on = self.ship_on.replace(day=1)
        if self.arrival_status != "ARRIVED":
            self.arrived_on = None
        return self


class TitleIn(_TitleFields):
    kind: TitleKind = "BASE"
    base_title_id: uuid.UUID | None = None
    code: CodeText | None = None  # 不填由系统分配


class TitleDraft(BaseModel):
    """从集石链接生成的作品草稿（GAM-17）：只用于填表，不落库。"""

    source_url: str
    name: str
    aliases: list[str]
    min_players: int
    max_players: int
    best_players: list[int]
    skip_players: list[int]
    duration_min: int
    difficulty: int
    cover_url: str | None
    rules_summary: str | None
    publisher: str | None  # 只供参考：出版社记在版本上，不在作品上
    term_ids: list[uuid.UUID]  # 对上的机制、推荐标签和大类（只含在用的词）
    unmatched_modes: list[str]  # 集石上有、本店词表里对不上的模式


class TitleDraftIn(BaseModel):
    link: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class TitleUpdate(_TitleFields):
    version: int


class TitleRef(_Out):
    id: uuid.UUID
    code: str
    name: str


class TitleBrief(_Out):
    id: uuid.UUID
    code: str
    kind: TitleKind
    base_title_id: uuid.UUID | None
    name: str
    difficulty: int
    min_players: int
    max_players: int
    best_players: list[int]
    skip_players: list[int]  # min~max 之间不支持的人数
    duration_min: int
    cover_url: str | None
    listed: bool
    mechanics: list[str] = []
    staff_tags: list[str] = []
    category_ids: list[uuid.UUID] = []  # 大类和细分（S54）
    available_count: int = 0  # 在架盒数
    on_table_count: int = 0  # 在桌盒数（S14c）
    in_store: bool = True  # False = 只在资料库：未上架，也没有库存
    arrival_status: ArrivalStatus = "ARRIVED"
    ship_on: date | None = None
    ship_precision: ShipPrecision | None = None
    arrived_on: date | None = None
    rating_avg: float | None = None  # 评分人数不足 3 时为空（S16 §4）
    rating_count: int = 0


class EditionOut(_Out):
    id: uuid.UUID
    title_id: uuid.UUID
    code: str
    name: str
    language: str
    publisher: str | None
    version: int


class RelationOut(BaseModel):
    id: uuid.UUID
    from_edition_id: uuid.UUID
    from_code: str
    to_edition_id: uuid.UUID
    to_code: str
    kind: RelationKind


class RatingSummary(BaseModel):
    avg: float | None = None
    count: int = 0
    dist: list[int] = Field(default_factory=lambda: [0, 0, 0, 0, 0])  # 1~5 星各多少人


class TitleDetail(TitleBrief):
    aliases: list[str]
    rules_summary: str | None
    tutorial_links: list[TutorialLink]
    term_ids: list[uuid.UUID]
    version: int
    base: TitleRef | None
    expansions: list[TitleRef]
    editions: list[EditionOut]
    relations: list[RelationOut]
    in_wishlist: bool = False  # 当前顾客是否已加入想玩清单（S10b）
    rating: RatingSummary = Field(default_factory=RatingSummary)
    my_rating: int | None = None  # 当前顾客的评分（S16）
    can_rate: bool = False  # 当前顾客玩过、可以打分


# ---------- 评分与首页（S16） ----------


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)


class RatePrompt(BaseModel):
    table_session_id: uuid.UUID | None = None
    titles: list[TitleBrief] = []


class GamSettings(BaseModel):
    """配置 gam.settings（S28d）。默认值就是改为可配置之前写死的值。"""

    model_config = ConfigDict(extra="forbid")

    wishlist_max: int = Field(default=50, ge=1, le=200)  # 想玩清单每人上限（款）
    wish_remind_hours: int = Field(default=24, ge=1, le=168)  # 同一款有货提醒的最少间隔
    match_daily_max: int = Field(default=30, ge=1, le=100)  # 对局每人每营业日上限（局）
    rating_min_count: int = Field(default=3, ge=1, le=20)  # 评分人数达到多少才显示平均分
    rate_prompt_hours: int = Field(default=12, ge=0, le=72)  # 结账后多久内询问评分；0 = 不询问


class ShowcaseSettings(BaseModel):
    strategy: ShowcaseStrategy = "PLAYS"
    window_days: Literal[7, 30, 90] = 30
    count: int = Field(default=6, ge=2, le=20)
    manual_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)
    new_days: int = Field(default=30, ge=1, le=180)
    wish_weight: int = Field(default=2, ge=0, le=10)  # 人气 = 想玩加入数 × 权重 + 游玩次数


class ShowcaseItem(BaseModel):
    title: TitleBrief
    pinned: bool = False  # 店长手动推荐
    plays: int = 0  # 周期内游玩次数
    wishers: int = 0  # 当前想玩人数


class Showcase(BaseModel):
    strategy: ShowcaseStrategy
    window_days: int
    items: list[ShowcaseItem]


class LibraryHome(BaseModel):
    upcoming: list[TitleBrief]
    new_arrivals: list[TitleBrief]
    showcase: Showcase
    total_titles: int  # 顾客可见（已上架、已到店）的作品数
    total_available: int  # 其中有在架的
    available_titles: list[TitleBrief] = []  # 推荐为空时的在架候选，不参与排名


# ---------- 版本与关系 ----------


class EditionIn(BaseModel):
    title_id: uuid.UUID
    name: Name
    language: ShortText
    publisher: Name | None = None
    code: CodeText | None = None


class EditionUpdate(BaseModel):
    name: Name
    language: ShortText
    publisher: Name | None = None
    version: int


class RelationIn(BaseModel):
    from_edition_id: uuid.UUID
    to_edition_id: uuid.UUID
    kind: RelationKind


# ---------- 库存 ----------


class CopyIn(BaseModel):
    edition_id: uuid.UUID
    count: int = Field(default=1, ge=1, le=50)
    code: CodeText | None = None  # 只在 count=1 时可以指定
    home_shelf_zone_id: uuid.UUID | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _code_single(self) -> CopyIn:
        if self.code and self.count != 1:
            raise ValueError("一次入库多盒时不能指定编号")
        return self


class CopyUpdate(BaseModel):
    home_shelf_zone_id: uuid.UUID | None = None
    note: Note | None = None
    version: int


class CopyStatusIn(BaseModel):
    status: ManualStatus
    reason: Note | None = None  # 退役必填
    version: int


class CopyOut(BaseModel):
    id: uuid.UUID
    code: str
    status: CopyStatus
    edition_id: uuid.UUID
    edition_code: str
    edition_name: str
    language: str
    title_id: uuid.UUID
    title_code: str
    title_name: str
    title_cover_url: str | None = None  # 作品封面（S14g，店员端列表展示）
    home_shelf_zone_id: uuid.UUID | None
    home_shelf_code: str | None
    note: str | None
    version: int
    # 在桌时为当前桌；待归位时为最后所在的桌（S6）
    table_id: uuid.UUID | None = None
    table_code: str | None = None


class TagOut(_Out):
    id: uuid.UUID
    kind: TagKind
    status: Literal["ACTIVE", "REVOKED"]
    bound_at: datetime
    revoked_at: datetime | None
    epc: str | None = None  # 只有 UHF 有；NFC / QR 的令牌不可还原


class LocationOut(_Out):
    location_type: str
    location_id: uuid.UUID
    location_code: str | None = None
    from_at: datetime
    to_at: datetime | None


class PlacementOut(BaseModel):
    """在桌记录（店员看；含登记人类型）。"""

    id: uuid.UUID
    copy_id: uuid.UUID
    copy_code: str
    title_id: uuid.UUID
    title_name: str
    edition_id: uuid.UUID
    edition_name: str
    table_id: uuid.UUID
    table_code: str | None
    table_session_id: uuid.UUID
    placed_at: datetime
    placed_by_type: Literal["USER", "STAFF", "RFID"]
    ended_at: datetime | None
    end_reason: str | None


class MyPlacementOut(BaseModel):
    """顾客看本桌在桌桌游：不含登记人（S6 spec §9）。"""

    copy_id: uuid.UUID
    copy_code: str
    title_id: uuid.UUID
    title_name: str
    edition_name: str
    placed_at: datetime


class MyTableGames(BaseModel):
    table_id: uuid.UUID | None
    table_code: str | None
    games: list[MyPlacementOut]


class PlaceIn(BaseModel):
    table_id: uuid.UUID | None = None  # 顾客可不传：取自己玩家所在的桌
    correct: bool = False  # 修正桌号（结束原因 CORRECTED）


class PlaceOut(BaseModel):
    item: CopyOut
    warnings: list[str]
    warning_items: list[ReasonItem] = Field(default_factory=list)  # 与 warnings 按下标对应的说明码
    changed: bool  # 已在目标桌时为 false


class ReshelveIn(BaseModel):
    copy_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class ReshelveOut(BaseModel):
    reshelved: int


class CountOut(BaseModel):
    count: int


class ManifestItem(BaseModel):
    name: Name
    qty: int = Field(ge=1, le=9999)


class ManifestIn(BaseModel):
    items: list[ManifestItem] = Field(max_length=100)
    version: int


class ManifestOut(BaseModel):
    items: list[ManifestItem]
    version: int
    updated_at: datetime | None


class MaintenanceIn(BaseModel):
    kind: dicts.DictValue  # 字典 gam.maintenance_kind
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
    ]
    cost_fen: int | None = Field(default=None, ge=0, le=100_000_000)


class MaintenanceUpdate(BaseModel):
    description: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
        | None
    ) = None
    cost_fen: int | None = Field(default=None, ge=0, le=100_000_000)
    close: bool = False


class MaintenanceOut(_Out):
    id: uuid.UUID
    copy_id: uuid.UUID
    kind: str
    description: str
    cost_fen: int | None
    opened_at: datetime
    closed_at: datetime | None


class CopyDetail(CopyOut):
    tags: list[TagOut]
    locations: list[LocationOut]
    placements: list[PlacementOut] = []
    manifest: ManifestOut | None = None
    maintenance: list[MaintenanceOut] = []


class CopyPublic(BaseModel):
    """盒子标签解析结果（任何人可见，不含操作人和位置历史）。"""

    id: uuid.UUID
    code: str
    status: CopyStatus
    title_id: uuid.UUID
    title_name: str
    edition_name: str
    language: str


class AssetTagIssueIn(BaseModel):
    kind: TagKind
    epc: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None

    @model_validator(mode="after")
    def _epc(self) -> AssetTagIssueIn:
        if self.kind == "UHF" and not self.epc:
            raise ValueError("UHF 标签需要填写 EPC")
        if self.kind != "UHF" and self.epc:
            raise ValueError("只有 UHF 标签填写 EPC")
        return self


class AssetTagIssued(BaseModel):
    """NFC / QR 的明文链接只在发放时返回一次。"""

    tag_id: uuid.UUID
    asset_id: uuid.UUID
    kind: TagKind
    token: str | None = None
    url: str | None = None
    epc: str | None = None


# ---------- 批量导入 ----------


class ImportIn(BaseModel):
    file_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    content: Annotated[str, StringConstraints(max_length=2_000_000)]


class ImportIssue(BaseModel):
    line: int  # CSV 文件中的行号（表头为第 1 行）
    message: str  # 中文原文（向后兼容）；列名为标准中文名
    # 消息码（IMPORT_*）和参数；前端按码拼显示文字。列名参数是用户上传文件里的原表头
    code: str | None = None
    params: dict[str, str | int | list[str]] = Field(default_factory=dict)


class ImportReport(BaseModel):
    rows: int
    new_titles: int
    new_editions: int
    new_copies: int
    matched_copies: int
    errors: list[ImportIssue]
    warnings: list[ImportIssue]


class ImportResult(ImportReport):
    batch_id: uuid.UUID


# ---------- 在店状态（S10b，GAM-12 / STR-05） ----------


class FloorStore(BaseModel):
    name: str
    open_today: bool
    opens_at: datetime | None  # 今天（营业日）的开门、打烊时刻（UTC）
    closes_at: datetime | None
    open_now: bool


class FloorTable(BaseModel):
    """一张桌的公开状态：不含任何玩家信息，只有匿名的在桌人数（privacy.md §2，S14h）。"""

    id: uuid.UUID
    code: str
    short_code: str
    name: str | None
    capacity: int
    status: Literal["FREE", "BUSY", "HELD", "OFF"]
    games: list[str]
    people: int = 0  # 在桌（计费中）人数，只在使用中时有值；地图画同样数量的匿名小人


class FloorLevel(BaseModel):
    """地图的一层楼（S14b），按顺序排列。"""

    code: str
    name: str | None


class FloorOut(BaseModel):
    store: FloorStore
    free: int
    total: int  # 可用桌数（停用的不算）
    tables: list[FloorTable]
    cols: int
    rows: int
    floors: list[FloorLevel]
    copies_on_shelf: int = 0  # 全店在架盒数（S14c，C-01 统计）
    elements: list[dict[str, object]]  # 同 STR 地图元素（S14b 起带 floor、shape、rotation）


# ---------- 想玩清单（S10b，GAM-12） ----------


class WishOut(BaseModel):
    title_id: uuid.UUID
    name: str
    code: str
    available: int  # 在架盒数
    added_at: datetime


# ---------- 租借（S12b spec §4、§5） ----------

RentalStatus = Literal["PENDING", "ACTIVE", "OVERDUE", "RETURNED", "CANCELLED", "LOST"]
Condition = Literal["OK", "MISSING", "DAMAGED"]
Fen = Annotated[int, Field(ge=0, le=10_000_000)]


class RentalSettings(BaseModel):
    """租借设置（plt 配置 key = gam.rental，S12b spec §4.7）。

    金额默认全 0（core-flow §5 费用 ？）。
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    enabled: bool = True
    max_active_per_user: Annotated[int, Field(ge=1, le=20)] = 2
    default_days: Annotated[int, Field(ge=1, le=90)] = 3
    max_days: Annotated[int, Field(ge=1, le=90)] = 14
    deposit_fen: Fen = 0
    rent_fen_per_day: Fen = 0
    overdue_fen_per_day: Fen = 0
    remind_hours: Annotated[int, Field(ge=0, le=168)] = 24

    @model_validator(mode="after")
    def _check(self) -> RentalSettings:
        if self.default_days > self.max_days:
            raise ValueError("默认租期不能超过最长租期")
        return self


class RentalIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    copy_id: uuid.UUID
    identity_code: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    days: Annotated[int, Field(ge=1, le=90)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] | None = None


class RentalExtendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: Annotated[int, Field(ge=1, le=90)]  # 从现在起再租几天
    version: int


class RentalReturnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    condition: Condition
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    damage_fen: Fen = 0
    version: int

    @model_validator(mode="after")
    def _check(self) -> RentalReturnIn:
        if self.condition != "OK" and not self.note:
            raise ValueError("缺件或损坏要写说明")
        return self


class RentalLostIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    damage_fen: Fen = 0
    version: int


class RentalCancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class RentalQuote(BaseModel):
    """归还试算：按现在归还的租金、逾期费（赔偿由店员另填）。"""

    rented_days: int
    overdue_days: int
    rent_fen: int
    overdue_fen: int


class RentalOut(BaseModel):
    id: uuid.UUID
    copy_id: uuid.UUID
    copy_code: str
    title_id: uuid.UUID
    title_name: str
    user_code: str | None  # 会员编号（店员看）
    user_nickname: str | None
    status: RentalStatus
    days: int
    note: str | None
    deposit_fen: int
    deposit_order_id: uuid.UUID | None
    deposit_status: str | None  # 押金订单：QUOTED / PAID / VOIDED
    deposit_pay_code: str | None  # 待付时去 C-07 支付
    deposit_refunded_fen: int
    deposit_forfeited: bool
    rented_at: datetime
    started_at: datetime | None
    due_at: datetime | None
    returned_at: datetime | None
    condition: Condition | None
    condition_note: str | None
    rent_fen: int
    overdue_fen: int
    damage_fen: int
    fee_order_id: uuid.UUID | None
    fee_pay_code: str | None
    fee_status: str | None  # 费用订单：OUTSTANDING / PAID
    cancel_reason: str | None
    status_at: datetime
    version: int
    manifest: list[ManifestItem] | None = None  # 只在详情里给（归还验收对照）


# ---------- 对局记录（S13c，GAM-10） ----------

MatchResult = Literal["WIN", "LOSE", "DRAW", "NONE"]
Score = Annotated[int, Field(strict=True, ge=-9999, le=99999)]


class MatchTitle(BaseModel):
    title_id: uuid.UUID
    name: str


class MatchMate(BaseModel):
    user_id: uuid.UUID
    display: str  # 对方允许展示的昵称，否则"同桌顾客 座位号"


class MatchOptions(BaseModel):
    at_table: bool
    seat_id: uuid.UUID | None  # 我现在是哪位玩家；只有这次到店的对局能选同桌的人
    titles: list[MatchTitle]  # 本桌登记的桌游
    mates: list[MatchMate]


class MatchIn(BaseModel):
    title_id: uuid.UUID
    players: Annotated[int, Field(strict=True, ge=1, le=20)]
    duration_minutes: Annotated[int, Field(strict=True, ge=1, le=1440)] | None = None
    result: MatchResult = "NONE"
    score: Score | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    mates: list[uuid.UUID] = Field(default_factory=list, max_length=19)
    seat_id: uuid.UUID | None = None  # 哪次到店玩的，用当时的玩家编号（S35 §4.4）；不给就是现在


class MyResultIn(BaseModel):
    result: MatchResult
    score: Score | None = None


class ScoreColumn(BaseModel):
    """一位玩家的各项得分。label 是颜色，没选颜色时为空，由前端显示“玩家 2”。"""

    label: str | None
    parts: list[int]
    total: int
    rank: int | None


class ScoreDetail(BaseModel):
    """用计分表算出来的明细（S35）。不含昵称和用户编号。"""

    items: list[str]
    columns: list[ScoreColumn]  # 第一列是记录人


class MatchOut(BaseModel):
    id: uuid.UUID
    title_id: uuid.UUID
    title_name: str
    business_day: date
    players: int
    duration_minutes: int | None
    note: str | None  # 只给记录人看
    recorded_by_me: bool
    my_result: MatchResult
    my_score: int | None
    mates: list[str]  # 记录人看到的一起玩的人（展示名）；被记的人看不到
    detail: ScoreDetail | None  # 用计分表算的才有
    my_column: int | None  # 明细里哪一列是自己
    has_photo: bool  # 有结算照片
    counted: bool  # 我的这份成绩计入胜率、得分统计和排行（S35 §4.5）
    created_at: datetime


class MatchPhotoIn(BaseModel):
    data_url: Annotated[str, StringConstraints(max_length=1_000_000)]


class MatchPhotoOut(BaseModel):
    data_url: str


class PlayOut(BaseModel):
    """某次到店玩过的一款桌游（S35 §4.4），可以继续登分。"""

    seat_id: uuid.UUID  # 那次到店的玩家编号；matches 按桌算，离开后又回到同一桌时两次都显示
    business_day: date
    current: bool  # 这次还在桌
    edition_id: uuid.UUID
    title_id: uuid.UUID
    name: str
    cover_url: str | None
    matches: int  # 我在这次到店已经有几局


class TitleCount(BaseModel):
    title_id: uuid.UUID
    name: str
    matches: int


class MatchStats(BaseModel):
    total: int
    top_titles: list[TitleCount]
    decided: int  # 记了胜负平的局数
    wins: int
    win_rate: float | None


class MyMatches(BaseModel):
    stats: MatchStats
    items: list[MatchOut]


# ---------- 配件检查（S13c，GAM-09） ----------


class InspectionSettings(BaseModel):
    """配件检查设置（plt 配置 key = gam.inspection，S13c spec §3.1；全部是占位默认值）。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    enabled: bool = True
    every_uses: Annotated[int, Field(ge=0, le=1000)] = 20
    every_days: Annotated[int, Field(ge=0, le=730)] = 0
    max_open: Annotated[int, Field(ge=1, le=500)] = 20


class InspectionCompleteIn(BaseModel):
    result: Literal["OK", "MISSING", "DAMAGED"]
    note: Note | None = None
    missing: list[Name] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def _note(self) -> InspectionCompleteIn:
        if self.result != "OK" and not (self.note or "").strip():
            raise ValueError("缺件或损坏必须写说明")
        return self


class InspectionCancelIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class InspectionOut(BaseModel):
    id: uuid.UUID
    copy_id: uuid.UUID
    copy_code: str
    title_name: str
    shelf: str | None
    copy_status: str
    reason: Literal["USAGE", "AGE", "MANUAL"]
    status: Literal["OPEN", "DONE", "CANCELLED"]
    uses_at_create: int
    created_at: datetime
    closed_at: datetime | None
    result: Literal["OK", "MISSING", "DAMAGED"] | None
    missing: list[str]
    note: str | None
    manifest: list[ManifestItem]


# ---------- 采购信息（S17，GAM-16） ----------


class CopyPurchaseOut(BaseModel):
    copy_id: uuid.UUID
    code: str
    purchase_price_fen: int | None = None  # 空表示未知
    purchased_on: date | None = None
    purchase_channel: str | None = None


class CopyPurchaseIn(BaseModel):
    """只改请求里给出的字段；给 null 表示清空。"""

    copy_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    purchase_price_fen: int | None = Field(default=None, ge=0, le=100_000_000)
    purchased_on: date | None = None
    purchase_channel: dicts.DictValue | None = None  # 字典 gam.purchase_channel


# ---------- 采购录入：整单入库（S27e，AGT-09） ----------


class IntakeEdition(BaseModel):
    name: Name
    language: ShortText
    publisher: Name | None = None


class IntakeTitle(_TitleFields):
    """整单里新建的作品。扩展写所属基础作品的名称：可以是库里的，也可以是同一单里新建的。"""

    base_name: Name | None = None


class IntakeLine(BaseModel):
    """一行只能是三种之一：已有版本；已有作品下新建版本；新建作品和版本。"""

    edition_id: uuid.UUID | None = None
    title_id: uuid.UUID | None = None
    title: IntakeTitle | None = None
    edition: IntakeEdition | None = None
    count: int = Field(ge=1, le=50)
    unit_price_fen: int | None = Field(default=None, ge=0, le=100_000_000)  # 空表示未知

    @model_validator(mode="after")
    def _one_target(self) -> IntakeLine:
        if sum(x is not None for x in (self.edition_id, self.title_id, self.title)) != 1:
            raise ValueError("每行只能选一种归属")
        if (self.edition_id is None) != (self.edition is not None):
            raise ValueError("新建版本时要写版本信息，选已有版本时不写")
        return self


class PurchaseOrderIn(BaseModel):
    lines: list[IntakeLine] = Field(min_length=1, max_length=40)
    purchased_on: date | None = None
    purchase_channel: dicts.DictValue | None = None  # 字典 gam.purchase_channel

    @model_validator(mode="after")
    def _total(self) -> PurchaseOrderIn:
        if sum(x.count for x in self.lines) > 200:
            raise ValueError("一单最多 200 盒")
        return self


class PurchaseOrderOut(BaseModel):
    titles_created: int
    editions_created: int
    copies: list[str]  # 新库存的编号，按行的顺序
    total_fen: int  # 没写单价的不计
