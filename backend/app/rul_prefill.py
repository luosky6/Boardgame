"""把一份已发布规则库的常问问题预先答好（S34，RUL-02）。回答逐题打印，供人核对。

python -m app.rul_prefill <知识库 ID> --max-yuan 1

放在模块外面：费用账本由门店助手实现，要像 main 一样先注册，而 RUL 不能依赖 AGT。
"""

import argparse
import asyncio
import uuid

from app.agt import hooks as _agt_hooks  # noqa: F401 — 费用账本注册给 RUL
from app.core import db
from app.core.errors import AppError
from app.rul.service import prefill_common


async def _main(kb_id: uuid.UUID, max_yuan: float) -> None:
    try:
        await prefill_common(kb_id, max_yuan)
    except AppError as e:
        raise SystemExit(f"{e.code}：{e.message}") from None
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.rul_prefill")
    parser.add_argument("kb_id", type=uuid.UUID)
    parser.add_argument("--max-yuan", type=float, required=True)
    args = parser.parse_args()
    asyncio.run(_main(args.kb_id, args.max_yuan))
