"""rul_score_sheet：按桌游算分（S35，GAM-18）

新增计分表；对局多两个可空字段，参与人多一个，旧数据不变。降级会删掉计分表和对局里的各项得分明细，
对局本身和每个人的得分、胜负不受影响。

Revision ID: 0076
Revises: 0075
Create Date: 2026-12-29 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0076"
down_revision: str | None = "0075"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DICT = "rul.sheet_status"
STATUSES = (
    ("DRAFT", "草稿", "Draft", "下書き", "orange"),
    ("PUBLISHED", "已发布", "Published", "公開中", "green"),
    ("REVIEW", "等待复核", "Needs review", "要確認", "red"),
    ("DISABLED", "已停用", "Disabled", "停止中", "gray"),
    ("RETIRED", "已被新版取代", "Replaced", "旧版", "gray"),
)
AFTER = "(SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.kb_status')"


def upgrade() -> None:
    op.create_table(
        "score_sheet",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "basis",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('DRAFT', 'PUBLISHED', 'REVIEW', 'DISABLED', 'RETIRED')",
            name=op.f("ck_score_sheet_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_score_sheet")),
        sa.UniqueConstraint(
            "store_id",
            "edition_id",
            "version_no",
            name=op.f("uq_score_sheet_store_id_edition_id_version_no"),
        ),
        schema="rul",
    )
    op.create_index(
        "uq_score_sheet_published",
        "score_sheet",
        ["store_id", "edition_id"],
        unique=True,
        schema="rul",
        postgresql_where=sa.text("status = 'PUBLISHED'"),
    )
    op.add_column("game_match", sa.Column("score_sheet_id", sa.Uuid(), nullable=True), schema="gam")
    op.add_column(
        "game_match",
        sa.Column("score_detail", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        schema="gam",
    )

    op.add_column(
        "match_participant", sa.Column("score_column", sa.Integer(), nullable=True), schema="gam"
    )
    # 字典：排在规则库状态后面
    op.execute(f"UPDATE plt.sys_dict_type SET sort = sort + 10 WHERE sort > {AFTER}")  # noqa: S608
    op.execute(
        "INSERT INTO plt.sys_dict_type (code, name, module, extendable, color_mode, sort)"  # noqa: S608
        f" SELECT '{DICT}', '计分表状态', module, false, color_mode, sort + 10"
        " FROM plt.sys_dict_type WHERE code = 'rul.kb_status'"
    )
    cols = ("type_code", "value", "label", "label_en", "label_ja", "color", "sort", "is_system")
    op.bulk_insert(
        sa.table("sys_dict_data", *(sa.column(c) for c in cols), schema="plt"),
        [
            dict(zip(cols, (DICT, *v, 10 * i, True), strict=True))
            for i, v in enumerate(STATUSES, start=1)
        ],
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM plt.sys_dict_data WHERE type_code = '{DICT}'")  # noqa: S608
    op.execute(f"DELETE FROM plt.sys_dict_type WHERE code = '{DICT}'")  # noqa: S608
    op.execute(f"UPDATE plt.sys_dict_type SET sort = sort - 10 WHERE sort > {AFTER}")  # noqa: S608
    op.drop_column("match_participant", "score_column", schema="gam")
    op.drop_column("game_match", "score_detail", schema="gam")
    op.drop_column("game_match", "score_sheet_id", schema="gam")
    op.drop_index("uq_score_sheet_published", table_name="score_sheet", schema="rul")
    op.drop_table("score_sheet", schema="rul")
