"""GAM 桌游资产模块的表（schema: gam）。字段说明见 docs/architecture/erd.md §4。"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SCHEMA = "gam"

# 作品类型
BASE = "BASE"
EXPANSION = "EXPANSION"

# 词表类型
MECHANIC = "MECHANIC"
STAFF_TAG = "STAFF_TAG"
CATEGORY = "CATEGORY"  # 大类（S54）
SUBCATEGORY = "SUBCATEGORY"  # 细分，挂在一个大类下
GSTONE = "GSTONE"  # 机制对照的来源：集石

# 版本关系
REQUIRES = "REQUIRES"
COMPATIBLE_WITH = "COMPATIBLE_WITH"
LANGUAGE_VARIANT_OF = "LANGUAGE_VARIANT_OF"
RELATION_KINDS = (REQUIRES, COMPATIBLE_WITH, LANGUAGE_VARIANT_OF)

# 到店状态（S16，GAM-14）
ARRIVED = "ARRIVED"
CROWDFUNDING = "CROWDFUNDING"
IN_TRANSIT = "IN_TRANSIT"
ARRIVAL_STATUSES = (ARRIVED, CROWDFUNDING, IN_TRANSIT)
UPCOMING = (CROWDFUNDING, IN_TRANSIT)
SHIP_MONTH = "MONTH"
SHIP_DAY = "DAY"

# 库存状态（state-machines §4；ON_TABLE / TO_RESHELVE 在 S6 加入）
ON_SHELF = "ON_SHELF"
INSPECTION = "INSPECTION"
MAINTENANCE = "MAINTENANCE"
RETIRED = "RETIRED"
ON_TABLE = "ON_TABLE"
TO_RESHELVE = "TO_RESHELVE"
RENTED = "RENTED"  # 已租出（S12b）
COPY_STATUSES = (ON_SHELF, ON_TABLE, TO_RESHELVE, INSPECTION, MAINTENANCE, RETIRED, RENTED)

# 在桌记录（S6）
BY_USER = "USER"
BY_STAFF = "STAFF"
BY_RFID = "RFID"
PLACED_BY_TYPES = (BY_USER, BY_STAFF, BY_RFID)
END_MOVED = "MOVED"
END_RESHELVED = "RESHELVED"
END_TABLE_RELEASED = "TABLE_RELEASED"
END_CORRECTED = "CORRECTED"
END_MAINTENANCE = "MAINTENANCE"
END_REASONS = (END_MOVED, END_RESHELVED, END_TABLE_RELEASED, END_CORRECTED, END_MAINTENANCE)

# 维修记录类型（S6，GAM-08）

# 凭证
NFC = "NFC"
UHF = "UHF"
QR = "QR"
TAG_ACTIVE = "ACTIVE"
TAG_REVOKED = "REVOKED"

GAME_COPY = "GAME_COPY"
SHELF = "SHELF"
TABLE = "TABLE"


def _in(col: str, values: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in values)})"


class GameTitle(Base):
    """作品。扩展也是作品，挂在基础作品下（S3 Q1）；扩展不能再挂扩展（服务层校验）。"""

    __tablename__ = "game_title"
    __table_args__ = (
        UniqueConstraint("store_id", "code"),
        CheckConstraint(_in("kind", (BASE, EXPANSION)), name="kind"),
        CheckConstraint(
            f"(kind = '{BASE}' AND base_title_id IS NULL)"
            f" OR (kind = '{EXPANSION}' AND base_title_id IS NOT NULL)",
            name="base_title",
        ),
        CheckConstraint("difficulty BETWEEN 1 AND 5", name="difficulty"),
        CheckConstraint("min_players >= 1 AND min_players <= max_players", name="players"),
        CheckConstraint("duration_min > 0", name="duration"),
        CheckConstraint(_in("arrival_status", ARRIVAL_STATUSES), name="arrival_status"),
        CheckConstraint(
            f"ship_precision IS NULL OR {_in('ship_precision', (SHIP_MONTH, SHIP_DAY))}",
            name="ship_precision",
        ),
        CheckConstraint("(ship_on IS NULL) = (ship_precision IS NULL)", name="ship"),
        Index("ix_game_title_base", "base_title_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(16))  # G0001 / G0001-E01
    kind: Mapped[str] = mapped_column(String(16))
    base_title_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey(f"{SCHEMA}.game_title.id"))
    name: Mapped[str] = mapped_column(String(64))
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(String(64)), server_default=text("'{}'::varchar[]")
    )
    difficulty: Mapped[int]
    min_players: Mapped[int]
    max_players: Mapped[int]
    # 最佳人数；min~max 之间不支持的人数（如只能 2 或 4 人）。都从小到大
    best_players: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), server_default=text("'{}'::integer[]")
    )
    skip_players: Mapped[list[int]] = mapped_column(
        ARRAY(Integer), server_default=text("'{}'::integer[]")
    )
    duration_min: Mapped[int]
    cover_url: Mapped[str | None] = mapped_column(String(500))
    rules_summary: Mapped[str | None] = mapped_column(Text)
    # [{"title": "...", "url": "..."}]
    tutorial_links: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    listed: Mapped[bool] = mapped_column(server_default=text("true"))
    # 到店状态（S16）：众筹中可填预计发货（到月时存当月 1 日）；到店日期是上海日期
    arrival_status: Mapped[str] = mapped_column(String(16), server_default=ARRIVED)
    ship_on: Mapped[date | None] = mapped_column(Date)
    ship_precision: Mapped[str | None] = mapped_column(String(8))
    arrived_on: Mapped[date | None] = mapped_column(Date)
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class TitleRating(Base):
    """顾客评分（S16，GAM-15）：每人每款一个分，可改可撤销；用户只存 ID，不建跨模块外键。"""

    __tablename__ = "title_rating"
    __table_args__ = (
        UniqueConstraint("store_id", "title_id", "user_id"),
        CheckConstraint("stars BETWEEN 1 AND 5", name="stars"),
        Index("ix_title_rating_user", "user_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_title.id"))
    user_id: Mapped[uuid.UUID]
    stars: Mapped[int]
    updated_at: Mapped[datetime]


class VocabularyTerm(Base):
    """词表：机制、店员推荐标签（S3 Q4）、大类和细分（S54）。停用后不能再选，已用的照常显示。"""

    __tablename__ = "vocabulary_term"
    __table_args__ = (
        UniqueConstraint("store_id", "kind", "name"),
        CheckConstraint(_in("kind", (MECHANIC, STAFF_TAG, CATEGORY, SUBCATEGORY)), name="kind"),
        CheckConstraint("(kind = 'SUBCATEGORY') = (parent_id IS NOT NULL)", name="parent"),
        Index("ix_vocabulary_term_parent", "parent_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    sort: Mapped[int] = mapped_column(server_default="0")
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(f"{SCHEMA}.vocabulary_term.id")
    )  # 只有细分有：所属大类


class MechanicAlias(Base):
    """外部站点的机制名称 → 本店词表里的机制（S28d，GAM-17）。一个外部名称只对应一个机制。"""

    __tablename__ = "mechanic_alias"
    __table_args__ = (
        UniqueConstraint("store_id", "source", "alias"),
        CheckConstraint(_in("source", (GSTONE,)), name="source"),
        Index("ix_mechanic_alias_term", "term_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    source: Mapped[str] = mapped_column(String(16))
    alias: Mapped[str] = mapped_column(String(32))
    term_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.vocabulary_term.id"))


class TitleTerm(Base):
    __tablename__ = "title_term"
    __table_args__ = (Index("ix_title_term_term", "term_id"), {"schema": SCHEMA})

    title_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.game_title.id"), primary_key=True
    )
    term_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.vocabulary_term.id"), primary_key=True
    )


class GameEdition(Base):
    """版本：作品的某个出版或语言版本（G0001-V01）。"""

    __tablename__ = "game_edition"
    __table_args__ = (
        UniqueConstraint("store_id", "code"),
        Index("ix_game_edition_title", "title_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_title.id"))
    code: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(16))
    publisher: Mapped[str | None] = mapped_column(String(64))
    version: Mapped[int] = mapped_column(server_default="1")


class EditionRelation(Base):
    """版本之间的关系，不靠编号前缀推断；成环在服务层拒绝。"""

    __tablename__ = "edition_relation"
    __table_args__ = (
        UniqueConstraint("from_edition_id", "to_edition_id", "kind"),
        CheckConstraint("from_edition_id <> to_edition_id", name="not_self"),
        CheckConstraint(_in("kind", RELATION_KINDS), name="kind"),
        Index("ix_edition_relation_to", "to_edition_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    from_edition_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_edition.id"))
    to_edition_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_edition.id"))
    kind: Mapped[str] = mapped_column(String(24))


# 采购渠道（S17）：网店 / 实体店 / 众筹 / 二手 / 赠送 / 其他


class Asset(Base):
    """资产统称：凭证挂在资产上（assets.md §2）。"""

    __tablename__ = "asset"
    __table_args__ = (
        UniqueConstraint("store_id", "code"),
        CheckConstraint(_in("asset_type", (GAME_COPY, "DEVICE")), name="asset_type"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    code: Mapped[str] = mapped_column(String(32))
    asset_type: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class GameCopy(Base):
    """库存：店里某一盒具体的桌游。归属货架层只存 STR 的 ID，不建跨模块外键。"""

    __tablename__ = "game_copy"
    __table_args__ = (
        CheckConstraint(_in("status", COPY_STATUSES), name="status"),
        Index("ix_game_copy_edition", "edition_id"),
        Index("ix_game_copy_status", "status"),
        CheckConstraint(
            "purchase_price_fen IS NULL OR purchase_price_fen >= 0", name="purchase_price"
        ),
        {"schema": SCHEMA},
    )

    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.asset.id"), primary_key=True)
    edition_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_edition.id"))
    status: Mapped[str] = mapped_column(String(16), server_default=ON_SHELF)
    home_shelf_zone_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(server_default="1")
    # 采购信息（S17，GAM-16）：空表示未知，不当作 0；只对有 gam.catalog.manage 的人可见
    purchase_price_fen: Mapped[int | None]
    purchased_on: Mapped[date | None]
    # 字典 gam.purchase_channel，写入时校验
    purchase_channel: Mapped[str | None] = mapped_column(String(16))


class TagCredential(Base):
    """资产凭证。NFC / QR 的 value 是随机令牌的哈希；UHF 的 value 是规范化后的 EPC。"""

    __tablename__ = "tag_credential"
    __table_args__ = (
        CheckConstraint(_in("kind", (NFC, UHF, QR)), name="kind"),
        CheckConstraint(_in("status", (TAG_ACTIVE, TAG_REVOKED)), name="status"),
        Index(
            "uq_tag_credential_active_value",
            "kind",
            "value",
            unique=True,
            postgresql_where=text(f"status = '{TAG_ACTIVE}'"),
        ),
        Index(
            "uq_tag_credential_active_kind",
            "asset_id",
            "kind",
            unique=True,
            postgresql_where=text(f"status = '{TAG_ACTIVE}'"),
        ),
        Index("ix_tag_credential_value", "value"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.asset.id"))
    kind: Mapped[str] = mapped_column(String(8))
    value: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(16), server_default=TAG_ACTIVE)
    bound_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class AssetLocationHistory(Base):
    """位置历史。S3 只记录归属货架层（SHELF）；在桌等在 S6 加入。"""

    __tablename__ = "asset_location_history"
    __table_args__ = (
        Index(
            "uq_asset_location_current",
            "asset_id",
            unique=True,
            postgresql_where=text("to_at IS NULL"),
        ),
        Index("ix_asset_location_asset", "asset_id", "from_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.asset.id"))
    location_type: Mapped[str] = mapped_column(String(16))
    location_id: Mapped[uuid.UUID]
    from_at: Mapped[datetime]
    to_at: Mapped[datetime | None]


class TablePlacement(Base):
    """在桌记录（S6，GAM-05）：一盒同时只有一条未结束的记录。桌与会话只存 ID，不建跨模块外键。"""

    __tablename__ = "table_placement"
    __table_args__ = (
        CheckConstraint(_in("placed_by_type", PLACED_BY_TYPES), name="placed_by_type"),
        CheckConstraint(
            f"end_reason IS NULL OR {_in('end_reason', END_REASONS)}", name="end_reason"
        ),
        CheckConstraint("(ended_at IS NULL) = (end_reason IS NULL)", name="ended"),
        Index(
            "uq_table_placement_open",
            "copy_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index(
            "ix_table_placement_session_open",
            "table_session_id",
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_table_placement_copy", "copy_id", "placed_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    copy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_copy.asset_id"))
    table_session_id: Mapped[uuid.UUID]
    table_id: Mapped[uuid.UUID]
    placed_at: Mapped[datetime]
    placed_by_type: Mapped[str] = mapped_column(String(8))
    placed_by_id: Mapped[str | None] = mapped_column(String(64))
    ended_at: Mapped[datetime | None]
    end_reason: Mapped[str | None] = mapped_column(String(16))


class ComponentManifest(Base):
    """配件清单（S6，GAM-08）：items = [{name, qty}]。"""

    __tablename__ = "component_manifest"
    __table_args__ = {"schema": SCHEMA}

    copy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.game_copy.asset_id"), primary_key=True
    )
    items: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    version: Mapped[int] = mapped_column(server_default="1")
    updated_at: Mapped[datetime]


class MaintenanceRecord(Base):
    """维修档案（S6，GAM-08）：只追加和编辑，不删除。"""

    __tablename__ = "maintenance_record"
    __table_args__ = (
        CheckConstraint("cost_fen IS NULL OR cost_fen >= 0", name="cost"),
        Index("ix_maintenance_record_copy", "copy_id", "opened_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    copy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_copy.asset_id"))
    kind: Mapped[str] = mapped_column(String(16))  # 字典 gam.maintenance_kind，写入时校验
    description: Mapped[str] = mapped_column(String(500))
    cost_fen: Mapped[int | None]
    opened_at: Mapped[datetime]
    opened_by: Mapped[str | None] = mapped_column(String(64))
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[str | None] = mapped_column(String(64))


class ImportBatch(Base):
    """批量导入批次（不逐行写审计）。"""

    __tablename__ = "import_batch"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    file_name: Mapped[str] = mapped_column(String(200))
    file_sha256: Mapped[str] = mapped_column(String(64))
    row_count: Mapped[int]
    created_titles: Mapped[int]
    created_editions: Mapped[int]
    created_copies: Mapped[int]
    actor_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime]


class Wishlist(Base):
    """想玩清单（S10b，GAM-12）：作品没有在架变成有在架时提醒一次。注销时删除。"""

    __tablename__ = "wishlist"
    __table_args__ = (
        UniqueConstraint("store_id", "user_id", "title_id"),
        Index("ix_wishlist_title", "title_id"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]  # IAM 用户 ID，不建跨模块外键
    title_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_title.id"))
    created_at: Mapped[datetime]
    # 这一轮"有货"是否已经提醒（或加入时就有货）；没货时清除
    available_notified: Mapped[bool] = mapped_column(server_default=text("false"))
    notified_at: Mapped[datetime | None]


# ---------- 租借（S12b，GAM-13） ----------

R_PENDING = "PENDING"  # 待付押金
R_ACTIVE = "ACTIVE"
R_OVERDUE = "OVERDUE"
R_RETURNED = "RETURNED"
R_CANCELLED = "CANCELLED"
R_LOST = "LOST"
RENTAL_STATUSES = (R_PENDING, R_ACTIVE, R_OVERDUE, R_RETURNED, R_CANCELLED, R_LOST)
RENTAL_OPEN = (R_PENDING, R_ACTIVE, R_OVERDUE)
CONDITIONS = ("OK", "MISSING", "DAMAGED")


class Rental(Base):
    """租借：一盒库存被顾客带出店。顾客、订单只存 ID，不建跨模块外键。金额都是分。"""

    __tablename__ = "rental"
    __table_args__ = (
        CheckConstraint(_in("status", RENTAL_STATUSES), name="status"),
        CheckConstraint(f"condition IS NULL OR {_in('condition', CONDITIONS)}", name="condition"),
        CheckConstraint("days >= 1", name="days_positive"),
        CheckConstraint(
            "deposit_fen >= 0 AND rent_fen >= 0 AND overdue_fen >= 0 AND damage_fen >= 0",
            name="amounts_non_negative",
        ),
        Index(
            "uq_rental_open_copy",
            "copy_id",
            unique=True,
            postgresql_where=text(_in("status", RENTAL_OPEN)),
        ),
        Index("ix_rental_user", "user_id", "status"),
        Index("ix_rental_store_status", "store_id", "status", "due_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    copy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_copy.asset_id"))
    user_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(String(16))
    days: Mapped[int]
    note: Mapped[str | None] = mapped_column(String(64))
    deposit_fen: Mapped[int] = mapped_column(server_default="0")
    deposit_order_id: Mapped[uuid.UUID | None]
    rented_at: Mapped[datetime]  # 登记时刻
    started_at: Mapped[datetime | None]  # 生效时刻（押金付清）
    due_at: Mapped[datetime | None]
    reminded_at: Mapped[datetime | None]
    returned_at: Mapped[datetime | None]
    condition: Mapped[str | None] = mapped_column(String(8))
    condition_note: Mapped[str | None] = mapped_column(String(200))
    rent_fen: Mapped[int] = mapped_column(server_default="0")
    overdue_fen: Mapped[int] = mapped_column(server_default="0")
    damage_fen: Mapped[int] = mapped_column(server_default="0")
    fee_order_id: Mapped[uuid.UUID | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None]
    returned_by: Mapped[uuid.UUID | None]
    status_at: Mapped[datetime]
    version: Mapped[int] = mapped_column(server_default="1")


# ---------- 对局记录（S13c，GAM-10：顾客自愿填写，仅作参考） ----------

MATCH_RESULTS = ("WIN", "LOSE", "DRAW", "NONE")


class GameMatch(Base):
    """一局对局。记录人注销后置空；删除是软删除（deleted_at）。"""

    __tablename__ = "game_match"
    __table_args__ = (
        CheckConstraint("players BETWEEN 1 AND 20", name="players"),
        CheckConstraint(
            "duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440", name="duration"
        ),
        Index("ix_game_match_creator_day", "created_by", "business_day"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    title_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_title.id"))
    business_day: Mapped[date] = mapped_column(Date)
    players: Mapped[int]
    duration_minutes: Mapped[int | None]
    note: Mapped[str | None] = mapped_column(String(100))
    created_by: Mapped[uuid.UUID | None]
    table_session_id: Mapped[uuid.UUID | None]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime]
    # 用计分表算出来的（S35）：RUL 的计分表编号（不建外键）和各项得分；玩家只有代号
    score_sheet_id: Mapped[uuid.UUID | None]
    score_detail: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class MatchParticipant(Base):
    __tablename__ = "match_participant"
    __table_args__ = (
        CheckConstraint(_in("result", MATCH_RESULTS), name="result"),
        CheckConstraint("score IS NULL OR score BETWEEN -9999 AND 99999", name="score"),
        Index("ix_match_participant_user", "user_id"),
        {"schema": SCHEMA},
    )

    match_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.game_match.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    result: Mapped[str] = mapped_column(String(8))
    score: Mapped[int | None]
    is_recorder: Mapped[bool]
    score_column: Mapped[int | None]  # 得分明细里的第几列（S35）


class MatchPhoto(Base):
    """对局的结算照片（S35 §4.5）：有照片才计入胜率、得分统计和排行。只有记录人能看。"""

    __tablename__ = "match_photo"
    __table_args__ = ({"schema": SCHEMA},)

    match_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(f"{SCHEMA}.game_match.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime]


# ---------- 配件检查（S13c，GAM-09） ----------

INSPECT_OPEN = "OPEN"
INSPECT_DONE = "DONE"
INSPECT_CANCELLED = "CANCELLED"
INSPECT_STATUSES = (INSPECT_OPEN, INSPECT_DONE, INSPECT_CANCELLED)
INSPECT_REASONS = ("USAGE", "AGE", "MANUAL")


class InspectionTask(Base):
    """配件检查任务：同一盒同时只有一条未完成的。"""

    __tablename__ = "inspection_task"
    __table_args__ = (
        CheckConstraint(_in("status", INSPECT_STATUSES), name="status"),
        CheckConstraint(_in("reason", INSPECT_REASONS), name="reason"),
        CheckConstraint(f"result IS NULL OR {_in('result', CONDITIONS)}", name="result"),
        Index(
            "uq_inspection_open_copy",
            "copy_id",
            unique=True,
            postgresql_where=text(f"status = '{INSPECT_OPEN}'"),
        ),
        Index("ix_inspection_copy_closed", "copy_id", "closed_at"),
        Index("ix_inspection_store_status", "store_id", "status", "created_at"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    copy_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_copy.asset_id"))
    reason: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(16))
    uses_at_create: Mapped[int]
    created_at: Mapped[datetime]
    created_by: Mapped[str | None] = mapped_column(String(64))
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[str | None] = mapped_column(String(8))
    missing: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'"))
    note: Mapped[str | None] = mapped_column(String(200))
