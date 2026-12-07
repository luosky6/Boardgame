"""str_layout_floors：门店地图 v2——楼层、新元素种类、桌形、旋转（S14b）

已有门店都建一层"1F 一楼"，已有元素都放在 1F，已有桌位形状记为 RECT；
`layout_version` 不变，图形不变（S14b-AC-01）。

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-07 12:50:09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0042"
down_revision: str | None = "0041"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "'TABLE', 'SHELF', 'WALL', 'DOOR', 'LABEL'"
NEW_KINDS = OLD_KINDS + ", 'ROOM', 'STAIRS', 'PLANT', 'DESK', 'WINDOW'"


def upgrade() -> None:
    op.create_table(
        "layout_floor",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=8), nullable=False),
        sa.Column("name", sa.String(length=16), nullable=True),
        sa.Column("sort", sa.Integer(), server_default="0", nullable=False),
        sa.ForeignKeyConstraint(
            ["store_id"], ["str.store.id"], name=op.f("fk_layout_floor_store_id_store")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_layout_floor")),
        sa.UniqueConstraint("store_id", "code", name=op.f("uq_layout_floor_store_id_code")),
        schema="str",
    )
    op.add_column(
        "layout_element",
        sa.Column("floor", sa.String(length=8), server_default="1F", nullable=False),
        schema="str",
    )
    op.add_column("layout_element", sa.Column("shape", sa.String(length=8)), schema="str")
    op.add_column(
        "layout_element",
        sa.Column("rotation", sa.Integer(), server_default="0", nullable=False),
        schema="str",
    )
    op.execute("UPDATE str.layout_element SET shape = 'RECT' WHERE kind = 'TABLE'")
    op.execute(
        "INSERT INTO str.layout_floor (id, store_id, code, name, sort)"
        " SELECT gen_random_uuid(), id, '1F', '一楼', 0 FROM str.store"
    )
    op.drop_constraint("ck_layout_element_kind", "layout_element", schema="str")
    op.create_check_constraint(
        op.f("ck_layout_element_kind"), "layout_element", f"kind IN ({NEW_KINDS})", schema="str"
    )
    op.create_check_constraint(
        op.f("ck_layout_element_shape"),
        "layout_element",
        "shape IS NULL OR (kind = 'TABLE' AND shape IN ('RECT', 'ROUND'))",
        schema="str",
    )
    op.create_check_constraint(
        op.f("ck_layout_element_rotation"),
        "layout_element",
        "rotation >= 0 AND rotation < 360 AND rotation % 15 = 0",
        schema="str",
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM str.layout_element WHERE kind NOT IN ({OLD_KINDS})")  # noqa: S608 常量
    op.drop_constraint("ck_layout_element_rotation", "layout_element", schema="str")
    op.drop_constraint("ck_layout_element_shape", "layout_element", schema="str")
    op.drop_constraint("ck_layout_element_kind", "layout_element", schema="str")
    op.create_check_constraint(
        op.f("ck_layout_element_kind"), "layout_element", f"kind IN ({OLD_KINDS})", schema="str"
    )
    op.drop_column("layout_element", "rotation", schema="str")
    op.drop_column("layout_element", "shape", schema="str")
    op.drop_column("layout_element", "floor", schema="str")
    op.drop_table("layout_floor", schema="str")
