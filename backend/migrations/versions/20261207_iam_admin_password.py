"""iam_admin_password：后台账号密码（内置管理员，S11 spec §9.1）

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-07 01:30:12.900587
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "admin_password",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(length=32), nullable=False),
        sa.Column("password_hash", sa.String(length=200), nullable=False),
        sa.Column("must_change", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["iam.app_user.id"], name=op.f("fk_admin_password_user_id_app_user")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_admin_password")),
        sa.UniqueConstraint("user_id", name=op.f("uq_admin_password_user_id")),
        sa.UniqueConstraint("username", name=op.f("uq_admin_password_username")),
        schema="iam",
    )


def downgrade() -> None:
    op.drop_table("admin_password", schema="iam")
