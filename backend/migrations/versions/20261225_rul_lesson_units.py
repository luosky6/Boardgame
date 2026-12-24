"""rul_lesson_units：讲解单元、角色名单、段落来历、讲解统计和测试（S31，RUL-02、RUL-04）

旧讲稿全部算"开局前"、没有条件，并退回待确认。降级时先删角色单元，旧结构放不下。

Revision ID: 0073
Revises: 0072
Create Date: 2026-12-25 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0073"
down_revision: str | None = "0072"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = "'GOAL', 'SETUP', 'TURN', 'ACTION', 'END', 'PITFALL'"
STEP = "rule_lesson_step"
# 编号、名称和各值：(值, 中文, 英文, 日文)
DICTS = (
    (
        "rul.lesson_stage",
        "讲解单元时机",
        (
            ("OPENING", "开局前", "Before you start", "開始前"),
            ("LATER", "用到再看", "When it comes up", "必要になったら"),
            ("ROLE", "角色", "Role", "役割"),
        ),
    ),
    (
        "rul.section_origin",
        "规则段落来历",
        (
            ("ORIGINAL", "原文", "Original text", "原文"),
            ("TRANSCRIBED", "照图转写", "Transcribed from images", "図から書き起こし"),
            ("EDITED", "整理过", "Edited", "編集済み"),
        ),
    ),
)
PART_SORT = "(SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.lesson_part')"


def _data() -> sa.TableClause:
    return sa.table(
        "sys_dict_data",
        *(sa.column(c) for c in ("type_code", "value", "label", "label_en", "label_ja")),
        sa.column("sort"),
        sa.column("is_system"),
        schema="plt",
    )


def _kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_rule_lesson_step_kind"), STEP, schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_lesson_step_kind"), STEP, f"kind IN ({kinds})", schema="rul"
    )


def _build_kinds(kinds: str) -> None:
    op.drop_constraint(op.f("ck_rule_build_kind"), "rule_build", schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_build_kind"), "rule_build", f"kind IN ({kinds})", schema="rul"
    )


def upgrade() -> None:
    _build_kinds("'BUILD', 'TEST', 'LESSON', 'QUIZ'")
    op.add_column("rule_build", sa.Column("lesson_written", sa.Integer()), schema="rul")
    op.execute(
        f"UPDATE plt.sys_dict_type SET sort = sort + {10 * len(DICTS)}"  # noqa: S608
        f" WHERE sort > {PART_SORT}"
    )
    rows = [
        ("rul.lesson_part", 70, ("ROLE", "角色", "Role", "役割")),
        ("rul.lesson_part", 80, ("DEMO", "第一回合", "First turn", "最初の手番")),
    ]
    for n, (code, name, values) in enumerate(DICTS, start=1):
        op.execute(
            "INSERT INTO plt.sys_dict_type (code, name, module, extendable, color_mode, sort)"  # noqa: S608
            f" SELECT '{code}', '{name}', 'rul', false, 'NONE', sort + {10 * n}"
            " FROM plt.sys_dict_type WHERE code = 'rul.lesson_part'"
        )
        rows += [(code, 10 * i, v) for i, v in enumerate(values, start=1)]
    op.bulk_insert(
        _data(),
        [
            {
                "type_code": code,
                "value": v[0],
                "label": v[1],
                "label_en": v[2],
                "label_ja": v[3],
                "sort": sort,
                "is_system": True,
            }
            for code, sort, v in rows
        ],
    )

    op.execute("UPDATE plt.sys_dict_type SET name = '讲解单元种类' WHERE code = 'rul.lesson_part'")

    empty_list, empty_obj = sa.text("'[]'"), sa.text("'{}'")
    json = postgresql.JSONB()
    op.add_column(
        "rule_kb", sa.Column("roles", json, server_default=empty_list, nullable=False), schema="rul"
    )
    op.add_column("rule_section", sa.Column("origin", sa.String(length=12)), schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_section_origin"),
        "rule_section",
        "origin IN ('ORIGINAL', 'TRANSCRIBED', 'EDITED')",
        schema="rul",
    )
    op.add_column("qa_message", sa.Column("unit_id", sa.Uuid()), schema="rul")
    op.add_column("qa_message", sa.Column("explain", json), schema="rul")

    op.add_column(
        STEP,
        sa.Column("stage", sa.String(length=8), server_default="OPENING", nullable=False),
        schema="rul",
    )
    op.add_column(STEP, sa.Column("trigger", sa.String(length=40)), schema="rul")
    op.add_column(
        STEP, sa.Column("when", json, server_default=empty_obj, nullable=False), schema="rul"
    )
    op.add_column(STEP, sa.Column("example", sa.Text()), schema="rul")
    _kinds(f"{OLD_KINDS}, 'ROLE', 'DEMO'")
    op.create_check_constraint(
        op.f("ck_rule_lesson_step_stage"),
        STEP,
        "stage IN ('OPENING', 'LATER', 'ROLE')",
        schema="rul",
    )
    op.create_check_constraint(
        op.f("ck_rule_lesson_step_trigger"),
        STEP,
        "(stage = 'LATER') = (trigger IS NOT NULL)",
        schema="rul",
    )
    # 以前显示时先按种类排；现在 position 是唯一的顺序，先按原来的显示顺序重排。
    # 唯一约束逐行检查，所以先改成负数再翻回来
    op.execute(
        "UPDATE rul.rule_lesson_step s SET position = -o.n, confirmed_at = NULL FROM ("
        " SELECT id, row_number() OVER (PARTITION BY kb_id ORDER BY"
        " array_position(ARRAY['GOAL','SETUP','TURN','ACTION','END','PITFALL'], kind::text),"
        " position) AS n FROM rul.rule_lesson_step) o WHERE o.id = s.id"
    )
    op.execute("UPDATE rul.rule_lesson_step SET position = -position")

    op.create_table(
        "rule_lesson_stat",
        sa.Column("step_id", sa.Uuid(), nullable=False),
        sa.Column("business_day", sa.Date(), nullable=False),
        *(
            sa.Column(c, sa.Integer(), server_default=sa.text("0"), nullable=False)
            for c in ("seen", "example", "asked", "staff")
        ),
        sa.ForeignKeyConstraint(
            ["step_id"],
            ["rul.rule_lesson_step.id"],
            name=op.f("fk_rule_lesson_stat_step_id_rule_lesson_step"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("step_id", "business_day", name=op.f("pk_rule_lesson_stat")),
        schema="rul",
    )
    op.create_table(
        "rule_lesson_test",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("question", sa.String(length=200), nullable=False),
        sa.Column("expect", sa.Text(), nullable=False),
        sa.Column("refs", json, nullable=False),
        sa.Column("when", json, server_default=empty_obj, nullable=False),
        sa.Column("answer", sa.Text()),
        sa.Column("grade", sa.String(length=8)),
        sa.Column("note", sa.String(length=300)),
        sa.CheckConstraint(
            "grade IN ('RIGHT', 'WRONG', 'MISS')", name=op.f("ck_rule_lesson_test_grade")
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"],
            ["rul.rule_kb.id"],
            name=op.f("fk_rule_lesson_test_kb_id_rule_kb"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_lesson_test")),
        sa.UniqueConstraint("kb_id", "position", name=op.f("uq_rule_lesson_test_kb_id_position")),
        schema="rul",
    )


def downgrade() -> None:
    op.execute("DELETE FROM rul.rule_build WHERE kind = 'QUIZ'")
    _build_kinds("'BUILD', 'TEST', 'LESSON'")
    op.drop_column("rule_build", "lesson_written", schema="rul")
    op.drop_table("rule_lesson_test", schema="rul")
    op.drop_table("rule_lesson_stat", schema="rul")
    op.execute("DELETE FROM rul.rule_lesson_step WHERE stage = 'ROLE' OR kind IN ('ROLE', 'DEMO')")
    # 旧版没有条件：两人和多人的布置会一起讲给顾客，所以全部退回待确认
    op.execute("UPDATE rul.rule_lesson_step SET confirmed_at = NULL")
    op.drop_constraint(op.f("ck_rule_lesson_step_trigger"), STEP, schema="rul")
    op.drop_constraint(op.f("ck_rule_lesson_step_stage"), STEP, schema="rul")
    _kinds(OLD_KINDS)
    for c in ("example", "when", "trigger", "stage"):
        op.drop_column(STEP, c, schema="rul")
    op.drop_column("qa_message", "explain", schema="rul")
    op.drop_column("qa_message", "unit_id", schema="rul")
    op.drop_constraint(op.f("ck_rule_section_origin"), "rule_section", schema="rul")
    op.drop_column("rule_section", "origin", schema="rul")
    op.drop_column("rule_kb", "roles", schema="rul")

    op.execute("UPDATE plt.sys_dict_type SET name = '讲稿段落种类' WHERE code = 'rul.lesson_part'")
    op.execute(
        "DELETE FROM plt.sys_dict_data WHERE type_code = 'rul.lesson_part'"
        " AND value IN ('ROLE', 'DEMO')"
    )
    codes = ", ".join(f"'{code}'" for code, _, _ in DICTS)
    op.execute(f"DELETE FROM plt.sys_dict_data WHERE type_code IN ({codes})")  # noqa: S608
    op.execute(f"DELETE FROM plt.sys_dict_type WHERE code IN ({codes})")  # noqa: S608
    op.execute(
        f"UPDATE plt.sys_dict_type SET sort = sort - {10 * len(DICTS)}"  # noqa: S608
        f" WHERE sort > {PART_SORT}"
    )
