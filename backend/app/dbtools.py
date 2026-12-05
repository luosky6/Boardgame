"""本地数据库工具。用法：python -m app.dbtools reset

reset：删除所有已登记的模块 schema 和迁移记录，之后由 make reset 重新迁移和导入种子数据。
生产环境拒绝执行。
"""

import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.registry import SCHEMAS


async def reset(url: str) -> None:
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        for schema in SCHEMAS:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        await conn.execute(text("DROP TABLE IF EXISTS public.alembic_version"))
    await engine.dispose()


def main(argv: list[str]) -> int:
    settings = get_settings()
    if settings.is_prod:
        print("生产环境禁止执行数据库重置", file=sys.stderr)
        return 1
    if argv[1:] != ["reset"]:
        print("用法：python -m app.dbtools reset", file=sys.stderr)
        return 2
    asyncio.run(reset(settings.database_url))
    print("已清空本地数据库")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
