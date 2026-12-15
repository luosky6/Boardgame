"""数据库工具。

python -m app.dbtools reset
    删除所有已登记的模块 schema 和迁移记录，之后由 make reset 重新迁移和导入种子数据。
    生产环境拒绝执行。

python -m app.dbtools grant-runtime
    用拥有者账号（DATABASE_URL）建立运行时账号 APP_DB_USER（密码 APP_DB_PASSWORD）并授权：
    只有增删改查，只追加的表没有 UPDATE / DELETE。每次迁移之后执行（容器启动时自动执行）。

python -m app.dbtools verify <恢复库连接> [<正在用的库连接>]
    恢复演练的核验（S9c spec §5，AC-18）：迁移版本等于代码最新版本；各模块 schema 的表都在、都能读；
    给了正在用的库时逐表对比行数（恢复库多出来的行只提示，例如之后被清理的埋点）。只读，任何环境都能执行。
"""

import asyncio
import sys
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

from app.core.config import get_settings
from app.registry import SCHEMAS


async def reset(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        for schema in SCHEMAS:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await conn.execute(text("DROP TABLE IF EXISTS public.alembic_version"))
    await engine.dispose()


def head_revision() -> str:
    ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(ini))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    assert head is not None
    return head


async def _counts(conn: AsyncConnection) -> dict[str, int]:
    rows = await conn.execute(
        text(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "WHERE table_type = 'BASE TABLE' AND table_schema = ANY(:schemas)"
        ),
        {"schemas": list(SCHEMAS)},
    )
    out = {}
    for schema, table in rows.all():
        # 表名来自 information_schema，不是外部输入
        n = await conn.scalar(text(f'SELECT count(*) FROM "{schema}"."{table}"'))  # noqa: S608
        out[f"{schema}.{table}"] = int(n or 0)
    return out


async def verify(restored_url: str, live_url: str | None) -> list[str]:
    """返回问题列表（空 = 通过），同时打印报告。"""
    problems: list[str] = []
    engine = create_async_engine(restored_url)
    async with engine.connect() as conn:
        rev = await conn.scalar(text("SELECT version_num FROM public.alembic_version"))
        restored = await _counts(conn)
    await engine.dispose()
    head = head_revision()
    print(f"迁移版本：恢复库 {rev}，代码最新 {head}")
    if rev != head:
        problems.append(f"迁移版本不一致：{rev} ≠ {head}")
    missing_schemas = {s for s in SCHEMAS} - {k.split(".")[0] for k in restored}
    if missing_schemas:
        problems.append(f"缺少 schema：{sorted(missing_schemas)}")
    live: dict[str, int] = {}
    if live_url:
        engine = create_async_engine(live_url)
        async with engine.connect() as conn:
            live = await _counts(conn)
        await engine.dispose()
    for name in sorted(set(restored) | set(live)):
        r, lv = restored.get(name), live.get(name)
        if r is None:
            problems.append(f"恢复库缺少表 {name}")
            continue
        note = ""
        if lv is not None and r > lv:
            note = f"（比正在用的库多 {r - lv} 行，可能是之后清理过）"
        print(f"  {name}: {r}" + (f" / 正在用 {lv}" if lv is not None else "") + note)
    print(f"共 {len(restored)} 张表，{sum(restored.values())} 行")
    return problems


# 触发器类型位（PostgreSQL pg_trigger.tgtype）
_TG_DELETE, _TG_UPDATE = 8, 16


async def append_only_tables(conn: AsyncConnection) -> dict[str, set[str]]:
    """挂了 plt.forbid_modification() 触发器的表 → 被禁止的操作（UPDATE / DELETE）。

    只追加的事实只写在迁移里（触发器），授权从这里推导，不另维护清单。
    """
    rows = await conn.execute(
        text(
            "SELECT n.nspname, c.relname, t.tgtype FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_proc p ON p.oid = t.tgfoid "
            "JOIN pg_namespace pn ON pn.oid = p.pronamespace "
            "WHERE NOT t.tgisinternal AND pn.nspname = 'plt' "
            "AND p.proname = 'forbid_modification'"
        )
    )
    out: dict[str, set[str]] = {}
    for schema, table, tgtype in rows.all():
        ops = out.setdefault(f'"{schema}"."{table}"', set())
        if tgtype & _TG_UPDATE:
            ops.add("UPDATE")
        if tgtype & _TG_DELETE:
            ops.add("DELETE")
    return out


async def grant_runtime(owner_url: str, user: str, password: str) -> dict[str, set[str]]:
    """用拥有者账号建立（或更新密码）运行时账号并授权（安全审查 H2）。可重复执行。

    - 运行时账号不是超级用户、不能建库建角色，也不拥有任何表，所以删不掉触发器、改不了表结构；
    - 各模块 schema：USAGE；表：SELECT / INSERT / UPDATE / DELETE；序列：USAGE / SELECT；
    - 只追加的表（见 append_only_tables）收回对应的 UPDATE / DELETE；
    - 迁移记录表只读（/ready 用）。
    每次迁移之后执行一次，新表就有了授权。返回收回了权限的表，便于打印。
    """
    engine = create_async_engine(owner_url)
    try:
        async with engine.begin() as conn:
            owner = await conn.scalar(text("SELECT current_user"))
            if user == owner:
                raise RuntimeError("运行时账号不能和数据库拥有者同名")
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_roles WHERE rolname = :u"), {"u": user}
            )
            verb = "ALTER" if exists else "CREATE"
            # 角色名和密码用 format(%I / %L) 由数据库负责转义，不在 Python 里拼接
            stmt = await conn.scalar(
                text(
                    "SELECT format('%s ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    "NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD %L', CAST(:verb AS text), "
                    "CAST(:u AS text), CAST(:p AS text))"
                ),
                {"verb": verb, "u": user, "p": password},
            )
            await conn.execute(text(stmt))
            q = await conn.scalar(text("SELECT format('%I', CAST(:u AS text))"), {"u": user})
            dbname = await conn.scalar(text("SELECT format('%I', current_database())"))
            await conn.execute(text(f"GRANT CONNECT ON DATABASE {dbname} TO {q}"))
            present = set(
                await conn.scalars(
                    text("SELECT nspname FROM pg_namespace WHERE nspname = ANY(:s)"),
                    {"s": list(SCHEMAS)},
                )
            )
            for schema in SCHEMAS:
                if schema not in present:
                    continue
                s = f'"{schema}"'  # schema 名来自代码里的登记表，不是外部输入
                await conn.execute(text(f"GRANT USAGE ON SCHEMA {s} TO {q}"))
                await conn.execute(
                    text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA {s} TO {q}")
                )
                await conn.execute(
                    text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {s} TO {q}")
                )
            await conn.execute(text(f"GRANT SELECT ON public.alembic_version TO {q}"))
            await conn.execute(
                text(f"REVOKE INSERT, UPDATE, DELETE ON public.alembic_version FROM {q}")
            )
            await conn.execute(text(f"REVOKE CREATE ON SCHEMA public FROM {q}"))
            locked = await append_only_tables(conn)
            for table, ops in locked.items():
                await conn.execute(text(f"REVOKE {', '.join(sorted(ops))} ON {table} FROM {q}"))
            return locked
    finally:
        await engine.dispose()


async def _grant_runtime() -> int:
    settings = get_settings()
    if not settings.app_db_password:
        if settings.is_prod:
            print("生产环境必须设置 APP_DB_PASSWORD", file=sys.stderr)
            return 1
        print("没有设置 APP_DB_PASSWORD：应用和拥有者共用数据库账号，跳过授权")
        return 0
    locked = await grant_runtime(
        settings.database_url, settings.app_db_user, settings.app_db_password
    )
    print(f"已授权运行时账号 {settings.app_db_user}；只追加的表 {len(locked)} 张：")
    for table, ops in sorted(locked.items()):
        print(f"  {table}: 禁止 {' / '.join(sorted(ops))}")
    return 0


async def _reset_admin_password() -> int:
    """内置管理员忘记密码：重置为 ADMIN_INITIAL_PASSWORD，解除锁定，下次登录必须改密码。"""
    from app.core import db
    from app.iam.service import admin_password

    async with db.UnitOfWork() as session:
        ok = await admin_password.reset(session)
    await db.dispose_engine()
    if not ok:
        print("没有内置管理员账号（后端启动时会自动创建）", file=sys.stderr)
        return 1
    print("已重置 admin 的密码为初始密码（ADMIN_INITIAL_PASSWORD），下次登录必须修改")
    return 0


def main(argv: list[str]) -> int:
    settings = get_settings()
    args = argv[1:]
    if args[:1] == ["verify"] and len(args) in (2, 3):
        problems = asyncio.run(verify(args[1], args[2] if len(args) == 3 else None))
        for p in problems:
            print(f"核验失败：{p}", file=sys.stderr)
        return 1 if problems else 0
    if args == ["reset-admin-password"]:
        return asyncio.run(_reset_admin_password())
    if args == ["grant-runtime"]:
        return asyncio.run(_grant_runtime())
    if args != ["reset"]:
        print(
            "用法：python -m app.dbtools reset | reset-admin-password | grant-runtime"
            " | verify <恢复库连接> [<正在用的库连接>]",
            file=sys.stderr,
        )
        return 2
    if settings.is_prod:
        print("生产环境禁止执行数据库重置", file=sys.stderr)
        return 1
    asyncio.run(reset(settings.database_url))
    print("已清空本地数据库")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
