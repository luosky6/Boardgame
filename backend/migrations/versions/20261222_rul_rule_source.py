"""rul_rule_source：店长确认过的规则来源，数据字典加规则资料种类（S27f，AGT-11）

Revision ID: 0065
Revises: 0064
Create Date: 2026-12-22 23:59:40
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0065"
down_revision: str | None = "0064"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = (
    ("RULEBOOK", "规则书", "Rulebook", "ルールブック"),
    ("GLOSSARY", "术语表", "Glossary", "用語集"),
    ("ERRATA", "勘误", "Errata", "正誤表"),
    ("FAQ", "官方 FAQ", "Official FAQ", "公式 FAQ"),
    ("REPLY", "官方回复", "Official reply", "公式回答"),
)


def upgrade() -> None:
    op.create_table(
        "rule_source",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("level", sa.String(length=1), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("url", sa.String(length=1000), nullable=False),
        sa.Column("publisher", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=32), nullable=False),
        sa.Column("version", sa.String(length=64), nullable=True),
        sa.Column("license", sa.String(length=300), nullable=False),
        sa.Column("basis", sa.String(length=300), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("(size IS NULL) = (sha256 IS NULL)", name=op.f("ck_rule_source_file")),
        sa.CheckConstraint(
            "(kind = 'REPLY') = (level = 'B') AND level IN ('A', 'B')",
            name=op.f("ck_rule_source_level"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_source")),
        sa.UniqueConstraint(
            "store_id", "title_id", "url", name=op.f("uq_rule_source_store_id_title_id_url")
        ),
        schema="rul",
    )
    # 排在"桌游难度"之后、"审计模块"之前
    op.execute(
        "UPDATE plt.sys_dict_type SET sort = sort + 10"
        " WHERE sort > (SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.level')"
    )
    op.execute(
        "INSERT INTO plt.sys_dict_type (code, name, module, extendable, color_mode, sort)"
        " SELECT 'rul.source_kind', '规则资料种类', 'rul', false, 'NONE', sort + 10"
        " FROM plt.sys_dict_type WHERE code = 'rul.level'"
    )
    data = sa.table(
        "sys_dict_data",
        *(sa.column(c) for c in ("type_code", "value", "label", "label_en", "label_ja")),
        sa.column("sort"),
        sa.column("is_system"),
        schema="plt",
    )
    op.bulk_insert(
        data,
        [
            {
                "type_code": "rul.source_kind",
                "value": value,
                "label": label,
                "label_en": en,
                "label_ja": ja,
                "sort": i * 10,
                "is_system": True,
            }
            for i, (value, label, en, ja) in enumerate(KINDS, start=1)
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM plt.sys_dict_data WHERE type_code = 'rul.source_kind'")
    op.execute("DELETE FROM plt.sys_dict_type WHERE code = 'rul.source_kind'")
    op.execute(
        "UPDATE plt.sys_dict_type SET sort = sort - 10"
        " WHERE sort > (SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.level')"
    )
    # 已下载的文件留在卷里的 rules/ 目录，需要时手工清理
    op.drop_table("rule_source", schema="rul")
