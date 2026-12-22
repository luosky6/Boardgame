"""运行时数据库账号与只追加的表（安全审查 H2，硬性规则 4）。

- 资金类只追加的表在数据库层挂了触发器：连拥有者也改不了、删不掉；
- 应用用受限账号运行：只追加的表没有 UPDATE / DELETE 权限，也删不掉触发器、改不了表结构；
- 授权可以重复执行（每次容器启动都会执行）。
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core import db
from app.dbtools import append_only_tables, grant_runtime
from tests.conftest import (
    TEST_RUNTIME_PASSWORD,
    TEST_RUNTIME_URL,
    TEST_RUNTIME_USER,
    TEST_URL,
    _owner_engine,
)

# (表, 禁止的操作)
EXPECTED = {
    '"plt"."audit_log"': {"UPDATE", "DELETE"},
    '"mbr"."wallet_ledger"': {"UPDATE", "DELETE"},
    '"mbr"."entitlement_redemption"': {"UPDATE", "DELETE"},
    '"mbr"."benefit_version"': {"UPDATE", "DELETE"},
    # 注销时按 privacy.md §3 删除积分明细，所以只禁止修改
    '"mbr"."points_ledger"': {"UPDATE"},
    '"txn"."order_line"': {"UPDATE", "DELETE"},
    '"txn"."payment_allocation"': {"UPDATE", "DELETE"},
    # S27a 门店助手的费用账本（模型调用成本，不是资金流水）
    '"agt"."agt_cost_ledger"': {"UPDATE", "DELETE"},
}


async def test_append_only_tables_come_from_triggers() -> None:
    async with _owner_engine().connect() as conn:
        assert await append_only_tables(conn) == EXPECTED


# 每张表插一行的语句。replica 模式下外键触发器不执行，不用先造账户和订单
SEED_ROWS = {
    "mbr.wallet_ledger": (
        "INSERT INTO mbr.wallet_ledger (id, account_id, type, bucket, amount_fen, "
        "balance_after_fen, idempotency_key, created_at) VALUES (gen_random_uuid(), "
        "gen_random_uuid(), 'TOPUP', 'PRINCIPAL', 100, 100, 'test', now())"
    ),
    "txn.order_line": (
        "INSERT INTO txn.order_line (id, order_id, seq, kind, description, amount_fen, "
        "created_at) VALUES (gen_random_uuid(), gen_random_uuid(), 1, 'ADJUSTMENT', 'test', "
        "0, now())"
    ),
}


@pytest.mark.parametrize("table", sorted(SEED_ROWS))
@pytest.mark.parametrize("op", ["UPDATE {t} SET created_at = now()", "DELETE FROM {t}"])
async def test_owner_is_stopped_by_trigger(table: str, op: str) -> None:
    """拥有者账号不受权限限制，但绕不过触发器：已有的资金流水改不了、删不掉。"""
    async with _owner_engine().begin() as conn:
        await conn.execute(text("SET LOCAL session_replication_role = replica"))
        await conn.execute(text(SEED_ROWS[table]))
    with pytest.raises(DBAPIError, match="只追加"):
        async with _owner_engine().begin() as conn:
            await conn.execute(text(op.format(t=table)))


@pytest.mark.parametrize(("table", "ops"), sorted(EXPECTED.items()))
async def test_runtime_role_lacks_blocked_privileges(table: str, ops: set[str]) -> None:
    async with db.get_engine().connect() as conn:
        for op in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            allowed = await conn.scalar(
                text("SELECT has_table_privilege(current_user, :t, :op)"), {"t": table, "op": op}
            )
            assert allowed is (op not in ops), (table, op)


async def test_runtime_role_is_not_owner_or_superuser() -> None:
    async with db.get_engine().connect() as conn:
        assert await conn.scalar(text("SELECT current_user")) == TEST_RUNTIME_USER
        assert (
            await conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user"))
            is False
        )
        ordinary = await conn.scalar(
            text("SELECT has_table_privilege(current_user, 'ses.table_session', 'UPDATE')")
        )
        assert ordinary is True
        assert (
            await conn.scalar(
                text("SELECT has_table_privilege(current_user, 'public.alembic_version', 'UPDATE')")
            )
            is False
        )


@pytest.mark.parametrize(
    "stmt",
    [
        "DROP TRIGGER wallet_ledger_append_only ON mbr.wallet_ledger",
        "ALTER TABLE mbr.wallet_ledger DISABLE TRIGGER ALL",
        "TRUNCATE mbr.wallet_ledger",
        "CREATE TABLE mbr.sneaky (id int)",
        "CREATE TABLE public.sneaky (id int)",
        "DELETE FROM public.alembic_version",
    ],
)
async def test_runtime_role_cannot_tamper(stmt: str) -> None:
    with pytest.raises(DBAPIError, match="(?i)permission denied|must be owner|权限不够|必须是"):
        async with db.get_engine().begin() as conn:
            await conn.execute(text(stmt))


async def test_grant_runtime_is_repeatable() -> None:
    first = await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    again = await grant_runtime(TEST_URL, TEST_RUNTIME_USER, TEST_RUNTIME_PASSWORD)
    assert first == again == EXPECTED


async def test_grant_runtime_refuses_owner_name() -> None:
    async with _owner_engine().connect() as conn:
        owner = await conn.scalar(text("SELECT current_user"))
    with pytest.raises(RuntimeError, match="同名"):
        await grant_runtime(TEST_URL, owner, "whatever-password")


async def test_check_runtime_role_accepts_restricted_and_refuses_owner() -> None:
    await db.check_runtime_role()  # 测试会话用的就是受限账号
    await db.dispose_engine()
    db.configure_engine(TEST_URL)
    try:
        with pytest.raises(RuntimeError, match="权限过大"):
            await db.check_runtime_role()
    finally:
        await db.dispose_engine()
        db.configure_engine(TEST_RUNTIME_URL)
