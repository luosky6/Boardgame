"""GAM 桌游资产模块的表（schema: gam）。字段说明见 docs/architecture/erd.md §4。"""

import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    ForeignKey,
    Index,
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

# 版本关系
REQUIRES = "REQUIRES"
COMPATIBLE_WITH = "COMPATIBLE_WITH"
LANGUAGE_VARIANT_OF = "LANGUAGE_VARIANT_OF"
RELATION_KINDS = (REQUIRES, COMPATIBLE_WITH, LANGUAGE_VARIANT_OF)

# 库存状态（state-machines §4；ON_TABLE / TO_RESHELVE 在 S6 加入）
ON_SHELF = "ON_SHELF"
INSPECTION = "INSPECTION"
MAINTENANCE = "MAINTENANCE"
RETIRED = "RETIRED"
COPY_STATUSES = (ON_SHELF, INSPECTION, MAINTENANCE, RETIRED)

# 凭证
NFC = "NFC"
UHF = "UHF"
QR = "QR"
TAG_ACTIVE = "ACTIVE"
TAG_REVOKED = "REVOKED"

GAME_COPY = "GAME_COPY"
SHELF = "SHELF"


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
    duration_min: Mapped[int]
    cover_url: Mapped[str | None] = mapped_column(String(500))
    rules_summary: Mapped[str | None] = mapped_column(Text)
    # [{"title": "...", "url": "..."}]
    tutorial_links: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    listed: Mapped[bool] = mapped_column(server_default=text("true"))
    version: Mapped[int] = mapped_column(server_default="1")
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))


class VocabularyTerm(Base):
    """词表：机制、店员推荐标签（S3 Q4）。停用后不能再选，已用的照常显示。"""

    __tablename__ = "vocabulary_term"
    __table_args__ = (
        UniqueConstraint("store_id", "kind", "name"),
        CheckConstraint(_in("kind", (MECHANIC, STAFF_TAG)), name="kind"),
        {"schema": SCHEMA},
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    store_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(32))
    sort: Mapped[int] = mapped_column(server_default="0")
    active: Mapped[bool] = mapped_column(server_default=text("true"))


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
        {"schema": SCHEMA},
    )

    asset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.asset.id"), primary_key=True)
    edition_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(f"{SCHEMA}.game_edition.id"))
    status: Mapped[str] = mapped_column(String(16), server_default=ON_SHELF)
    home_shelf_zone_id: Mapped[uuid.UUID | None]
    note: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(server_default="1")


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
