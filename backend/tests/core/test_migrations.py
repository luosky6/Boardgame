"""S1-AC-02：迁移可以升级、降级、再升级，模型与迁移没有差异。"""

from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.dbtools import grant_runtime
from app.registry import SCHEMAS, metadata
from tests.conftest import TEST_RUNTIME_PASSWORD, TEST_RUNTIME_USER, TEST_URL, alembic_config

SYNC_URL = TEST_URL


@pytest.fixture(autouse=True)
async def _regrant_runtime() -> AsyncIterator[None]:
    """降级再升级会重建表，授权随之丢失；和正式环境一样，迁移后重新授权运行时账号。"""
    yield
    await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)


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


STORE = "00000000-0000-0000-0000-00000000a001"
ELEMENT = "00000000-0000-0000-0000-00000000a002"


def test_layout_floors_upgrade_keeps_existing_map():
    """S14b-AC-01：0042 把已有门店的元素放到 1F，桌位记为方形，图形和版本不变。"""
    cfg = alembic_config()
    command.downgrade(cfg, "0041")
    engine = _sync_engine()
    ids = {"s": STORE, "e": ELEMENT}
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO str.store (id, code, name, business_hours, layout_version)"
                    " VALUES (:s, 'M42', '迁移店', '{}', 3)"
                ),
                ids,
            )
            conn.execute(
                text(
                    "INSERT INTO str.layout_element (id, store_id, kind, label, x, y, w, h)"
                    " VALUES (:e, :s, 'WALL', '外墙', 1, 2, 3, 4)"
                ),
                ids,
            )
        command.upgrade(cfg, "head")
        with engine.begin() as conn:
            floors = conn.execute(
                text("SELECT code, name FROM str.layout_floor WHERE store_id = :s"), ids
            ).all()
            el = conn.execute(
                text(
                    "SELECT floor, shape, rotation, x, y, w, h"
                    " FROM str.layout_element WHERE id = :e"
                ),
                ids,
            ).one()
            version = conn.execute(
                text("SELECT layout_version FROM str.store WHERE id = :s"), ids
            ).scalar_one()
            for table in ("layout_element", "layout_floor"):
                conn.execute(text(f"DELETE FROM str.{table} WHERE store_id = :s"), ids)  # noqa: S608
            conn.execute(text("DELETE FROM str.store WHERE id = :s"), ids)
    finally:
        command.upgrade(cfg, "head")
        engine.dispose()
    assert [tuple(f) for f in floors] == [("1F", "一楼")]
    assert tuple(el) == ("1F", None, 0, 1, 2, 3, 4)
    assert version == 3


def test_lesson_units_upgrade_keeps_old_lesson():
    """S31-AC-17：旧讲稿升级后都在，按原来显示的顺序排好、退回待确认；降级删掉角色单元。"""
    cfg = alembic_config()
    command.downgrade(cfg, "0072")
    engine = _sync_engine()
    kb = "00000000-0000-0000-0000-00000000a031"
    rows = [("TURN", 1), ("GOAL", 2), ("SETUP", 3)]
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO rul.rule_kb (id, store_id, edition_id, title_id, name, language,"
                    " rulebook_version, version_no, status, sources, created_at)"
                    " VALUES (:kb, :kb, :kb, :kb, '示例', 'zh', '1', 1, 'DRAFT', '[]', now())"
                ),
                {"kb": kb},
            )
            for n, (kind, position) in enumerate(rows, start=1):
                conn.execute(
                    text(
                        "INSERT INTO rul.rule_lesson_step"
                        " (id, kb_id, position, kind, title, text, refs, confirmed_at)"
                        " VALUES (:id, :kb, :p, :k, :k, '正文', '[\"S01\"]', now())"
                    ),
                    {"id": f"00000000-0000-0000-0000-0000000031{n:02}", "kb": kb}
                    | {"p": position, "k": kind},
                )
        command.upgrade(cfg, "head")
        got = (
            "SELECT kind, position, text, confirmed_at FROM rul.rule_lesson_step"
            " WHERE kb_id = :kb ORDER BY position"
        )
        with engine.begin() as conn:
            up = [tuple(x) for x in conn.execute(text(got), {"kb": kb})]
            stages = set(
                conn.scalars(text('SELECT stage || "when"::text FROM rul.rule_lesson_step'))
            )
            conn.execute(
                text("UPDATE rul.rule_lesson_step SET confirmed_at = now() WHERE kb_id = :kb"),
                {"kb": kb},
            )
            conn.execute(
                text(
                    "UPDATE rul.rule_lesson_step SET kind = 'ROLE', stage = 'ROLE'"
                    " WHERE kb_id = :kb AND kind = 'TURN'"
                ),
                {"kb": kb},
            )
        command.downgrade(cfg, "0072")
        with engine.begin() as conn:
            down = [tuple(x) for x in conn.execute(text(got), {"kb": kb})]
            conn.execute(text("DELETE FROM rul.rule_kb WHERE id = :kb"), {"kb": kb})
    finally:
        command.upgrade(cfg, "head")
        engine.dispose()
    assert up == [(k, i, "正文", None) for i, k in enumerate(("GOAL", "SETUP", "TURN"), start=1)]
    assert stages == {"OPENING{}"}
    assert [(k, at) for k, _, _, at in down] == [("GOAL", None), ("SETUP", None)]
