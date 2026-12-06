"""数据库工具。

python -m app.dbtools reset
    删除所有已登记的模块 schema 和迁移记录，之后由 make reset 重新迁移和导入种子数据。
    生产环境拒绝执行。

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
    if args != ["reset"]:
        print(
            "用法：python -m app.dbtools reset | reset-admin-password"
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
