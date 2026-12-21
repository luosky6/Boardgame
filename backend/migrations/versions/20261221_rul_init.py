"""规则助手 S24a：知识库、问答、每日费用（RUL-01~03、05）；店员角色加权限点 rul.ask

新库由种子按默认值创建角色；这里只补已有的预设"店员"角色。店长天然拥有全部权限点。

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-21 13:51:51.966643
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0053"
down_revision: str | None = "0052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS rul")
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
    op.create_table(
        "qa_session",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_qa_session")),
        schema="rul",
    )
    op.create_index("ix_qa_session_user", "qa_session", ["user_id"], unique=False, schema="rul")
    op.create_table(
        "rule_kb",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("edition_id", sa.Uuid(), nullable=False),
        sa.Column("title_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("rulebook_version", sa.String(length=32), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("sources", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("embed_model", sa.String(length=64), nullable=True),
        sa.Column("eval_result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_kb")),
        sa.UniqueConstraint(
            "store_id",
            "edition_id",
            "version_no",
            name=op.f("uq_rule_kb_store_id_edition_id_version_no"),
        ),
        schema="rul",
    )
    op.create_index(
        "uq_rule_kb_published",
        "rule_kb",
        ["store_id", "edition_id"],
        unique=True,
        schema="rul",
        postgresql_where=sa.text("status = 'PUBLISHED'"),
    )
    op.create_table(
        "qa_message",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("table_id", sa.Uuid(), nullable=True),
        sa.Column("business_day", sa.Date(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=8), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("question_hash", sa.String(length=64), nullable=False),
        sa.Column("engine", sa.String(length=64), nullable=False),
        sa.Column("follow_up", sa.Boolean(), nullable=False),
        sa.Column("result", sa.String(length=16), nullable=True),
        sa.Column("conclusion", sa.String(length=64), nullable=True),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "related",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column(
            "cites",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.Column("inferred", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("fallback", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reused", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("helpful", sa.Boolean(), nullable=True),
        sa.Column("feedback_reason", sa.String(length=16), nullable=True),
        sa.Column("reserved_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("cost_micro", sa.BigInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_qa_message_kb_id_rule_kb")
        ),
        sa.ForeignKeyConstraint(
            ["session_id"], ["rul.qa_session.id"], name=op.f("fk_qa_message_session_id_qa_session")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_qa_message")),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name=op.f("uq_qa_message_user_id_idempotency_key")
        ),
        schema="rul",
    )
    op.create_index(
        "ix_qa_message_created", "qa_message", ["created_at"], unique=False, schema="rul"
    )
    op.create_index(
        "ix_qa_message_reuse", "qa_message", ["kb_id", "question_hash"], unique=False, schema="rul"
    )
    op.create_index(
        "ix_qa_message_session",
        "qa_message",
        ["session_id", "created_at"],
        unique=False,
        schema="rul",
    )
    op.create_table(
        "rule_chunk",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("ref_code", sa.String(length=32), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("vec", postgresql.ARRAY(sa.REAL()), nullable=False),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_chunk_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_chunk")),
        schema="rul",
    )
    op.create_index("ix_rule_chunk_kb", "rule_chunk", ["kb_id"], unique=False, schema="rul")
    op.create_table(
        "rule_patch",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("basis", sa.String(length=128), nullable=False),
        sa.Column("source_level", sa.String(length=1), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("sections", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "supersedes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_patch_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_patch")),
        sa.UniqueConstraint("kb_id", "code", name=op.f("uq_rule_patch_kb_id_code")),
        schema="rul",
    )
    op.create_table(
        "rule_question",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(length=40), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("refs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_question_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_question")),
        sa.UniqueConstraint("kb_id", "position", name=op.f("uq_rule_question_kb_id_position")),
        schema="rul",
    )
    op.create_table(
        "rule_section",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("doc", sa.String(length=32), nullable=False),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=128), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column(
            "covers",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_section_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_section")),
        sa.UniqueConstraint("kb_id", "code", name=op.f("uq_rule_section_kb_id_code")),
        schema="rul",
    )
    op.create_table(
        "rule_synonym",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kb_id", sa.Uuid(), nullable=False),
        sa.Column("aliases", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("term", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["kb_id"], ["rul.rule_kb.id"], name=op.f("fk_rule_synonym_kb_id_rule_kb")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_rule_synonym")),
        schema="rul",
    )
    op.create_index("ix_rule_synonym_kb", "rule_synonym", ["kb_id"], unique=False, schema="rul")
    op.execute(
        "INSERT INTO iam.role_permission (role_id, permission_code)"
        " SELECT id, 'rul.ask' FROM iam.role WHERE code = 'staff' AND is_preset"
        " ON CONFLICT DO NOTHING"
    )


def downgrade() -> None:
    op.execute("DELETE FROM iam.role_permission WHERE permission_code = 'rul.ask'")
    op.drop_index("ix_rule_synonym_kb", table_name="rule_synonym", schema="rul")
    op.drop_table("rule_synonym", schema="rul")
    op.drop_table("rule_section", schema="rul")
    op.drop_table("rule_question", schema="rul")
    op.drop_table("rule_patch", schema="rul")
    op.drop_index("ix_rule_chunk_kb", table_name="rule_chunk", schema="rul")
    op.drop_table("rule_chunk", schema="rul")
    op.drop_index("ix_qa_message_session", table_name="qa_message", schema="rul")
    op.drop_index("ix_qa_message_reuse", table_name="qa_message", schema="rul")
    op.drop_index("ix_qa_message_created", table_name="qa_message", schema="rul")
    op.drop_table("qa_message", schema="rul")
    op.drop_index(
        "uq_rule_kb_published",
        table_name="rule_kb",
        schema="rul",
        postgresql_where=sa.text("status = 'PUBLISHED'"),
    )
    op.drop_table("rule_kb", schema="rul")
    op.drop_index("ix_qa_session_user", table_name="qa_session", schema="rul")
    op.drop_table("qa_session", schema="rul")
    op.drop_table("qa_daily_cost", schema="rul")
    op.execute("DROP SCHEMA IF EXISTS rul")
