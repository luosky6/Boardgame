"""rul_kb_build：从规则书建库、测试复核、反馈处理（S24c，RUL-06、RUL-07、AGT-10）

Revision ID: 0066
Revises: 0065
Create Date: 2026-12-23 01:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0066"
down_revision: str | None = "0065"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)

# (类型, 名称, 颜色能不能改, ((值, 中文, 英文, 日文, 颜色), ...))，排在"规则资料种类"之后
DICTS: tuple[tuple[str, str, str, tuple[tuple[str, str, str, str, str | None], ...]], ...] = (
    (
        "rul.kb_status",
        "规则库状态",
        "EDITABLE",
        (
            ("DRAFT", "草稿", "Draft", "下書き", "orange"),
            ("PUBLISHED", "已发布", "Published", "公開中", "green"),
            ("RETIRED", "已退役", "Retired", "旧版", "gray"),
        ),
    ),
    (
        "rul.patch_kind",
        "补丁卡种类",
        "NONE",
        (
            ("ERRATA", "勘误", "Errata", "正誤表", None),
            ("FAQ", "官方问答", "Official Q&A", "公式 Q&A", None),
            ("PITFALL", "易错点", "Common mistake", "間違えやすい点", None),
            ("UNCLEAR", "规则没写清楚", "Unclear rule", "ルールが不明確", None),
        ),
    ),
    (
        "rul.patch_status",
        "补丁卡状态",
        "EDITABLE",
        (
            ("AUTO", "自动核对通过", "Auto-checked", "自動確認済み", "brand"),
            ("STAFF", "店员已确认", "Confirmed by staff", "スタッフ確認済み", "green"),
            ("UNCLEAR", "规则没写清楚", "Unclear rule", "ルールが不明確", "gray"),
            ("PENDING", "待确认", "Unconfirmed", "未確認", "orange"),
        ),
    ),
    (
        "rul.test_kind",
        "规则测试题种类",
        "NONE",
        (
            ("PITFALL", "易错点题", "Common mistake", "間違えやすい問題", None),
            ("NORMAL", "普通题", "Regular", "通常の問題", None),
            ("NONE", "规则没写到的题", "Not in the rules", "ルールにない問題", None),
        ),
    ),
    (
        "rul.test_grade",
        "规则测试判定",
        "EDITABLE",
        (
            ("RIGHT", "答对", "Right", "正解", "green"),
            ("WRONG", "答错或编造", "Wrong or made up", "誤答・捏造", "red"),
            ("MISS", "没答对", "Not answered", "未回答", "orange"),
            ("BROKEN", "测试出错", "Test failed", "テスト失敗", "red"),
        ),
    ),
)
SOURCE_KIND_SORT = "(SELECT sort FROM plt.sys_dict_type WHERE code = 'rul.source_kind')"


def _add_dicts() -> None:
    op.execute(
        f"UPDATE plt.sys_dict_type SET sort = sort + {10 * len(DICTS)}"  # noqa: S608
        f" WHERE sort > {SOURCE_KIND_SORT}"
    )
    data = sa.table(
        "sys_dict_data",
        *(sa.column(c) for c in ("type_code", "value", "label", "label_en", "label_ja", "color")),
        sa.column("sort"),
        sa.column("is_system"),
        schema="plt",
    )
    for n, (code, name, mode, items) in enumerate(DICTS, start=1):
        op.execute(
            "INSERT INTO plt.sys_dict_type (code, name, module, extendable, color_mode, sort)"  # noqa: S608
            f" SELECT '{code}', '{name}', 'rul', false, '{mode}', sort + {10 * n}"
            " FROM plt.sys_dict_type WHERE code = 'rul.source_kind'"
        )
        op.bulk_insert(
            data,
            [
                {
                    "type_code": code,
                    "value": value,
                    "label": label,
                    "label_en": en,
                    "label_ja": ja,
                    "color": color,
                    "sort": i * 10,
                    "is_system": True,
                }
                for i, (value, label, en, ja, color) in enumerate(items, start=1)
            ],
        )


def _drop_dicts() -> None:
    codes = ", ".join(f"'{d[0]}'" for d in DICTS)
    op.execute(f"DELETE FROM plt.sys_dict_data WHERE type_code IN ({codes})")  # noqa: S608
    op.execute(f"DELETE FROM plt.sys_dict_type WHERE code IN ({codes})")  # noqa: S608
    op.execute(
        f"UPDATE plt.sys_dict_type SET sort = sort - {10 * len(DICTS)}"  # noqa: S608
        f" WHERE sort > {SOURCE_KIND_SORT}"
    )


def upgrade() -> None:
    _add_dicts()
    # 店长上传的规则书没有网址，按文件校验值去重
    op.alter_column("rule_source", "url", nullable=True, schema="rul")
    op.create_check_constraint(
        op.f("ck_rule_source_origin"),
        "rule_source",
        "url IS NOT NULL OR sha256 IS NOT NULL",
        schema="rul",
    )
    op.create_index(
        "uq_rule_source_upload",
        "rule_source",
        ["store_id", "title_id", "sha256"],
        unique=True,
        schema="rul",
        postgresql_where=sa.text("url IS NULL"),
    )
    op.add_column(
        "rule_kb",
        sa.Column("revision", sa.Integer(), server_default=sa.text("0"), nullable=False),
        schema="rul",
    )
    op.add_column(
        "rule_kb", sa.Column("tested_revision", sa.Integer(), nullable=True), schema="rul"
    )
    op.execute("UPDATE rul.rule_kb SET tested_revision = 0 WHERE eval_result IS NOT NULL")
    op.add_column(
        "qa_message", sa.Column("handled", sa.String(length=12), nullable=True), schema="rul"
    )
    op.add_column("qa_message", sa.Column("handled_at", TS, nullable=True), schema="rul")

    op.create_table(
        "rule_page",
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("ocr", sa.Boolean(), nullable=False),
        sa.Column("cut", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["rul.rule_source.id"],
            name=op.f("fk_rule_page_source_id_rule_source"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("source_id", "page", name=op.f("pk_rule_page")),
        schema="rul",
    )
    op.create_table(
        "rule_build",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("source_ids", postgresql.JSONB(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=True),
        sa.Column("cost_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("report", postgresql.JSONB(), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("finished_at", TS, nullable=True),
        sa.CheckConstraint("kind IN ('BUILD', 'TEST')", name=op.f("ck_rule_build_kind")),
        sa.ForeignKeyConstraint(
            ["kb_id"],
            ["rul.rule_kb.id"],
            name=op.f("fk_rule_build_kb_id_rule_kb"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_build")),
        schema="rul",
    )
    op.create_table(
        "rule_build_call",
        sa.Column("build_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("ref_id", sa.Uuid(), nullable=False),
        sa.Column("reserved_micro", sa.BigInteger(), nullable=False),
        sa.Column("reply", sa.Text(), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.ForeignKeyConstraint(
            ["build_id"],
            ["rul.rule_build.id"],
            name=op.f("fk_rule_build_call_build_id_rule_build"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("build_id", "key", name=op.f("pk_rule_build_call")),
        schema="rul",
    )
    op.create_table(
        "rule_test",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("question", sa.String(length=200), nullable=False),
        sa.Column("expect", sa.Text(), nullable=False),
        sa.Column("refs", postgresql.JSONB(), nullable=False),
        sa.Column("answers", postgresql.JSONB(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("model_grade", sa.String(length=8), nullable=True),
        sa.Column("model_note", sa.String(length=300), nullable=True),
        sa.Column("staff_grade", sa.String(length=8), nullable=True),
        sa.Column("reviewed_at", TS, nullable=True),
        sa.CheckConstraint("kind IN ('PITFALL', 'NORMAL', 'NONE')", name=op.f("ck_rule_test_kind")),
        sa.CheckConstraint(
            "staff_grade IS NULL OR reviewed_at IS NOT NULL", name=op.f("ck_rule_test_review")
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"],
            ["rul.rule_kb.id"],
            name=op.f("fk_rule_test_kb_id_rule_kb"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_test")),
        sa.UniqueConstraint("kb_id", "position", name=op.f("uq_rule_test_kb_id_position")),
        schema="rul",
    )


def downgrade() -> None:
    _drop_dicts()
    for name in ("rule_test", "rule_build_call", "rule_build", "rule_page"):
        op.drop_table(name, schema="rul")
    op.drop_column("qa_message", "handled_at", schema="rul")
    op.drop_column("qa_message", "handled", schema="rul")
    op.drop_column("rule_kb", "tested_revision", schema="rul")
    op.drop_column("rule_kb", "revision", schema="rul")
    # 上传的规则书没有网址，旧版表放不下；文件留在卷里
    op.execute("DELETE FROM rul.rule_source WHERE url IS NULL")
    op.drop_index("uq_rule_source_upload", table_name="rule_source", schema="rul")
    op.drop_constraint(op.f("ck_rule_source_origin"), "rule_source", schema="rul")
    op.alter_column("rule_source", "url", nullable=False, schema="rul")
