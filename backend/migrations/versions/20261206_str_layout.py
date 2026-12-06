"""str_layout：门店二维地图元素、门店地图版本（S10b）

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-06 21:42:52.875517
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "layout_element",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("ref_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=16), nullable=True),
        sa.Column("x", sa.Integer(), nullable=False),
        sa.Column("y", sa.Integer(), nullable=False),
        sa.Column("w", sa.Integer(), nullable=False),
        sa.Column("h", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(kind IN ('TABLE', 'SHELF')) = (ref_id IS NOT NULL)",
            name=op.f("ck_layout_element_ref_by_kind"),
        ),
        sa.CheckConstraint(
            "kind IN ('TABLE', 'SHELF', 'WALL', 'DOOR', 'LABEL')",
            name=op.f("ck_layout_element_kind"),
        ),
        sa.CheckConstraint(
            "x >= 0 AND y >= 0 AND w >= 1 AND h >= 1", name=op.f("ck_layout_element_geometry")
        ),
        sa.ForeignKeyConstraint(
            ["store_id"], ["str.store.id"], name=op.f("fk_layout_element_store_id_store")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_layout_element")),
        schema="str",
    )
    op.create_index(
        "uq_layout_element_ref",
        "layout_element",
        ["store_id", "ref_id"],
        unique=True,
        schema="str",
        postgresql_where=sa.text("ref_id IS NOT NULL"),
    )
    op.add_column(
        "store",
        sa.Column("layout_version", sa.Integer(), server_default="0", nullable=False),
        schema="str",
    )


def downgrade() -> None:
    op.drop_column("store", "layout_version", schema="str")
    op.drop_index(
        "uq_layout_element_ref",
        table_name="layout_element",
        schema="str",
        postgresql_where=sa.text("ref_id IS NOT NULL"),
    )
    op.drop_table("layout_element", schema="str")
