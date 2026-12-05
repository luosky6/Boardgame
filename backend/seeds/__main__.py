import asyncio
import sys

from app.core.config import get_settings
from app.core.db import UnitOfWork, dispose_engine
from seeds import run_all


async def main() -> int:
    if get_settings().is_prod:
        print("生产环境禁止导入种子数据", file=sys.stderr)
        return 1
    try:
        async with UnitOfWork() as session:
            created = await run_all(session)
    finally:
        await dispose_engine()
    print(
        f"种子数据：新建 {len(created)} 项"
        + (f"（{', '.join(created)}）" if created else "，已是最新")
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
