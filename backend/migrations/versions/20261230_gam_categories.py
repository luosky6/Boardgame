"""gam_categories：词表增加大类（S54 GAM-01）

Revision ID: 0081
Revises: 0080
Create Date: 2026-12-30 21:30:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0081"
down_revision: str | None = "0080"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "vocabulary_term"
KIND = "ck_vocabulary_term_kind"


def _kinds(sql: str) -> None:
    op.drop_constraint(op.f(KIND), TABLE, schema="gam", type_="check")
    op.create_check_constraint(op.f(KIND), TABLE, sql, schema="gam")


def upgrade() -> None:
    _kinds("kind IN ('MECHANIC', 'STAFF_TAG', 'CATEGORY')")


def downgrade() -> None:
    """回退会删掉大类和作品的大类标注；机制和推荐标签不受影响。"""
    op.execute(
        "DELETE FROM gam.title_term USING gam.vocabulary_term t "
        "WHERE term_id = t.id AND t.kind = 'CATEGORY'"
    )
    op.execute("DELETE FROM gam.vocabulary_term WHERE kind = 'CATEGORY'")
    _kinds("kind IN ('MECHANIC', 'STAFF_TAG')")
