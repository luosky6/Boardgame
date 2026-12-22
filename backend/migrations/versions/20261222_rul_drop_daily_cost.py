"""rul_drop_daily_cost：规则问答的每日费用并入门店助手的账本（S27a，AC-12），删除 rul.qa_daily_cost

旧数据按天写成全店（subject_key='*'）的结算记录；还没结算的预留也按已花掉计入（偏高，不会少算）。
降级时按账本里迁入的记录重建 qa_daily_cost；迁移之后新产生的费用不回写。
账本只追加，降级不删迁入的记录；再次升级时跳过已经迁入过的日子。

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-22 12:10:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056"
down_revision: str | None = "0055"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO agt.agt_cost_ledger
            (id, store_id, business_day, subject_kind, subject_key, entry, amount_micro,
             ref_type, ref_id, turn_id, created_at)
        SELECT gen_random_uuid(), store_id, business_day, 'STORE', '*', 'SETTLE',
               reserved_micro + settled_micro, 'RUL_MIGRATED', gen_random_uuid(), NULL, now()
        FROM rul.qa_daily_cost q
        WHERE reserved_micro + settled_micro > 0
          AND NOT EXISTS (
              SELECT 1 FROM agt.agt_cost_ledger l
              WHERE l.ref_type = 'RUL_MIGRATED'
                AND l.store_id = q.store_id AND l.business_day = q.business_day
          )
        """
    )
    op.execute(
        """
        INSERT INTO agt.agt_daily_cost
            (store_id, business_day, subject_key, subject_kind, reserved_micro, settled_micro)
        SELECT store_id, business_day, '*', 'STORE', 0, reserved_micro + settled_micro
        FROM rul.qa_daily_cost
        ON CONFLICT DO NOTHING
        """
    )
    op.drop_table("qa_daily_cost", schema="rul")


def downgrade() -> None:
    op.create_table(
        "qa_daily_cost",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("settled_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "reserved_micro >= 0 AND settled_micro >= 0", name=op.f("ck_qa_daily_cost_non_negative")
        ),
        sa.PrimaryKeyConstraint("store_id", "business_day", name=op.f("pk_qa_daily_cost")),
        schema="rul",
    )
    op.execute(
        """
        INSERT INTO rul.qa_daily_cost (store_id, business_day, reserved_micro, settled_micro)
        SELECT store_id, business_day, 0, sum(amount_micro)
        FROM agt.agt_cost_ledger WHERE ref_type = 'RUL_MIGRATED'
        GROUP BY store_id, business_day
        """
    )
