"""rul_lesson：教学讲稿（S24b，RUL-04）

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-23 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0067"
down_revision: str | None = "0066"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)
PARTS = (
    ("GOAL", "目标", "Goal", "目的"),
    ("SETUP", "准备", "Setup", "準備"),
    ("TURN", "回合流程", "Turn", "手番の流れ"),
    ("ACTION", "关键行动", "Key actions", "主なアクション"),
    ("END", "结束和算分", "End and scoring", "終了と得点計算"),
    ("PITFALL", "容易玩错", "Common mistakes", "間違えやすい点"),
)
# 排在"规则测试判定"之后
PREV_SORT = "(SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.test_grade')"


def _build_kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_rule_build_kind"), "rule_build", schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_build_kind"), "rule_build", f"kind IN ({kinds})", schema="rul"
    )


def upgrade() -> None:
    op.execute(f"UPDATE plt.sys_dict_type SET sort = sort + 10 WHERE sort > {PREV_SORT}")  # noqa: S608
    op.execute(
        "INSERT INTO plt.sys_dict_type (code, name, module, extendable, color_mode, sort)"
        " SELECT 'rul.lesson_part', '讲稿段落种类', 'rul', false, 'NONE', sort + 10"
        " FROM plt.sys_dict_type WHERE code = 'rul.test_grade'"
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
                "type_code": "rul.lesson_part",
                "value": value,
                "label": label,
                "label_en": en,
                "label_ja": ja,
                "sort": i * 10,
                "is_system": True,
            }
            for i, (value, label, en, ja) in enumerate(PARTS, start=1)
        ],
    )
    _build_kinds("'BUILD', 'TEST', 'LESSON'")
    op.create_table(
        "rule_lesson_step",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("title", sa.String(length=30), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("refs", postgresql.JSONB(), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("confirmed_at", TS, nullable=True),
        sa.CheckConstraint(
            "kind IN ('GOAL', 'SETUP', 'TURN', 'ACTION', 'END', 'PITFALL')",
            name=op.f("ck_rule_lesson_step_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"],
            ["rul.rule_kb.id"],
            name=op.f("fk_rule_lesson_step_kb_id_rule_kb"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_lesson_step")),
        sa.UniqueConstraint("kb_id", "position", name=op.f("uq_rule_lesson_step_kb_id_position")),
        schema="rul",
    )


def downgrade() -> None:
    op.drop_table("rule_lesson_step", schema="rul")
    op.execute("DELETE FROM rul.rule_build WHERE kind = 'LESSON'")
    _build_kinds("'BUILD', 'TEST'")
    op.execute("DELETE FROM plt.sys_dict_data WHERE type_code = 'rul.lesson_part'")
    op.execute("DELETE FROM plt.sys_dict_type WHERE code = 'rul.lesson_part'")
    op.execute(f"UPDATE plt.sys_dict_type SET sort = sort - 10 WHERE sort > {PREV_SORT}")  # noqa: S608
