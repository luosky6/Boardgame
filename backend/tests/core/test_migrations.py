"""S1-AC-02：迁移可以升级、降级、再升级，模型与迁移没有差异。"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.registry import SCHEMAS, metadata
from tests.conftest import TEST_URL, alembic_config

SYNC_URL = TEST_URL


def _sync_engine():
    return create_engine(SYNC_URL)


def test_upgrade_downgrade_upgrade():
    cfg = alembic_config()
    command.downgrade(cfg, "base")
    engine = _sync_engine()
    with engine.connect() as conn:
        names = inspect(conn).get_schema_names()
    assert not set(SCHEMAS) & set(names)
    command.upgrade(cfg, "head")
    with engine.connect() as conn:
        names = inspect(conn).get_schema_names()
    engine.dispose()
    assert set(SCHEMAS) <= set(names)


def test_models_match_migrations():
    engine = _sync_engine()
    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn,
            opts={
                "include_schemas": True,
                "include_name": lambda n, t, p: n in SCHEMAS if t == "schema" else True,
                "compare_type": True,
                "compare_server_default": True,
            },
        )
        diff = compare_metadata(ctx, metadata)
    engine.dispose()
    assert diff == []


def test_audit_log_is_append_only():
    import uuid
    from datetime import UTC, datetime

    import pytest
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    engine = _sync_engine()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO plt.audit_log (id, actor_type, actor_id, action, target_type,"
                " target_id, occurred_at) VALUES (:id, 'DEV', 'dev', 'x', 't', '1', :at)"
            ),
            {"id": uuid.uuid4(), "at": datetime.now(UTC)},
        )
    for sql in ("UPDATE plt.audit_log SET action = 'y'", "DELETE FROM plt.audit_log"):
        with pytest.raises(DBAPIError, match="只追加"), engine.begin() as conn:
            conn.execute(text(sql))
    engine.dispose()
