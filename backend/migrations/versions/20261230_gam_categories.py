"""gam_categories：词表增加大类和细分（S54 GAM-01）

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-30 21:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "vocabulary_term"
KIND = "ck_vocabulary_term_kind"
PARENT = "ck_vocabulary_term_parent"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("parent_id", sa.Uuid(), nullable=True), schema="gam")
    op.create_foreign_key(
        op.f("fk_vocabulary_term_parent_id_vocabulary_term"),
        TABLE,
        TABLE,
        ["parent_id"],
        ["id"],
        source_schema="gam",
        referent_schema="gam",
    )
    op.create_index("ix_vocabulary_term_parent", TABLE, ["parent_id"], schema="gam")
    op.drop_constraint(op.f(KIND), TABLE, schema="gam", type_="check")
    op.create_check_constraint(
        op.f(KIND),
        TABLE,
        "kind IN ('MECHANIC', 'STAFF_TAG', 'CATEGORY', 'SUBCATEGORY')",
        schema="gam",
    )
    op.create_check_constraint(
        op.f(PARENT),
        TABLE,
        "(kind = 'SUBCATEGORY') = (parent_id IS NOT NULL)",
        schema="gam",
    )


def downgrade() -> None:
    """回退会删掉大类、细分和作品的归类；机制和推荐标签不受影响。"""
    op.execute(
        "DELETE FROM gam.title_term USING gam.vocabulary_term t "
        "WHERE term_id = t.id AND t.kind IN ('CATEGORY', 'SUBCATEGORY')"
    )
    op.execute("DELETE FROM gam.vocabulary_term WHERE kind = 'SUBCATEGORY'")
    op.execute("DELETE FROM gam.vocabulary_term WHERE kind = 'CATEGORY'")
    op.drop_constraint(op.f(PARENT), TABLE, schema="gam", type_="check")
    op.drop_constraint(op.f(KIND), TABLE, schema="gam", type_="check")
    op.create_check_constraint(op.f(KIND), TABLE, "kind IN ('MECHANIC', 'STAFF_TAG')", schema="gam")
    op.drop_index("ix_vocabulary_term_parent", TABLE, schema="gam")
    op.drop_constraint(
        op.f("fk_vocabulary_term_parent_id_vocabulary_term"),
        TABLE,
        schema="gam",
        type_="foreignkey",
    )
    op.drop_column(TABLE, "parent_id", schema="gam")
