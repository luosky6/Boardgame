"""IoT I0：设备、区域、天线端口、上报批次、观测、标签状态、建议（IOT-01~05、07）

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-07 06:54:57.646075
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0039"
down_revision: str | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS iot")
    op.create_table(
        "device",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("offline", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device")),
        schema="iot",
    )
    op.create_index("uq_device_code", "device", ["store_id", "code"], unique=True, schema="iot")
    op.create_index("uq_device_key", "device", ["key_hash"], unique=True, schema="iot")
    op.create_table(
        "read_zone",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("table_id", sa.Uuid(), nullable=True),
        sa.Column("shelf_zone_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_read_zone")),
        schema="iot",
    )
    op.create_index(
        "uq_read_zone_code", "read_zone", ["store_id", "code"], unique=True, schema="iot"
    )
    op.create_table(
        "tag_state",
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("epc", sa.String(length=64), nullable=False),
        sa.Column("copy_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=10), nullable=False),
        sa.Column("state_since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("candidate_zone_id", sa.Uuid(), nullable=True),
        sa.Column("candidate_since", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_zone_id", sa.Uuid(), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "evidence", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("store_id", "epc", name=op.f("pk_tag_state")),
        schema="iot",
    )
    op.create_table(
        "antenna_port",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("port", sa.SmallInteger(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["iot.device.id"], name=op.f("fk_antenna_port_device_id_device")
        ),
        sa.ForeignKeyConstraint(
            ["zone_id"], ["iot.read_zone.id"], name=op.f("fk_antenna_port_zone_id_read_zone")
        ),
        sa.PrimaryKeyConstraint("device_id", "port", name=op.f("pk_antenna_port")),
        schema="iot",
    )
    op.create_table(
        "ingest_batch",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["iot.device.id"], name=op.f("fk_ingest_batch_device_id_device")
        ),
        sa.PrimaryKeyConstraint("device_id", "batch_id", name=op.f("pk_ingest_batch")),
        schema="iot",
    )
    op.create_index(
        "ix_ingest_batch_received", "ingest_batch", ["received_at"], unique=False, schema="iot"
    )
    op.create_table(
        "observation",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("port", sa.SmallInteger(), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("epc", sa.String(length=64), nullable=False),
        sa.Column("rssi", sa.SmallInteger(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["iot.device.id"], name=op.f("fk_observation_device_id_device")
        ),
        sa.ForeignKeyConstraint(
            ["zone_id"], ["iot.read_zone.id"], name=op.f("fk_observation_zone_id_read_zone")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_observation")),
        schema="iot",
    )
    op.create_index(
        "ix_observation_epc_at",
        "observation",
        ["store_id", "epc", "read_at"],
        unique=False,
        schema="iot",
    )
    op.create_index(
        "ix_observation_received", "observation", ["received_at"], unique=False, schema="iot"
    )
    op.create_table(
        "suggestion",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("store_id", sa.Uuid(), nullable=False),
        sa.Column("copy_id", sa.Uuid(), nullable=False),
        sa.Column("epc", sa.String(length=64), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("table_id", sa.Uuid(), nullable=False),
        sa.Column("table_session_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_by", sa.String(length=64), nullable=True),
        sa.Column("close_reason", sa.String(length=100), nullable=True),
        sa.Column("misread", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.ForeignKeyConstraint(
            ["zone_id"], ["iot.read_zone.id"], name=op.f("fk_suggestion_zone_id_read_zone")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_suggestion")),
        schema="iot",
    )
    op.create_index(
        "ix_suggestion_store_created",
        "suggestion",
        ["store_id", "created_at"],
        unique=False,
        schema="iot",
    )
    op.create_index(
        "uq_suggestion_open_copy",
        "suggestion",
        ["copy_id"],
        unique=True,
        schema="iot",
        postgresql_where=sa.text("status = 'OPEN'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_suggestion_open_copy",
        table_name="suggestion",
        schema="iot",
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    op.drop_index("ix_suggestion_store_created", table_name="suggestion", schema="iot")
    op.drop_table("suggestion", schema="iot")
    op.drop_index("ix_observation_received", table_name="observation", schema="iot")
    op.drop_index("ix_observation_epc_at", table_name="observation", schema="iot")
    op.drop_table("observation", schema="iot")
    op.drop_index("ix_ingest_batch_received", table_name="ingest_batch", schema="iot")
    op.drop_table("ingest_batch", schema="iot")
    op.drop_table("antenna_port", schema="iot")
    op.drop_table("tag_state", schema="iot")
    op.drop_index("uq_read_zone_code", table_name="read_zone", schema="iot")
    op.drop_table("read_zone", schema="iot")
    op.drop_index("uq_device_key", table_name="device", schema="iot")
    op.drop_index("uq_device_code", table_name="device", schema="iot")
    op.drop_table("device", schema="iot")
    op.execute("DROP SCHEMA IF EXISTS iot")
