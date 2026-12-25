"""把一份已发布规则库的常问问题预先答好（S34，RUL-02）。回答逐题打印，供人核对。

python -m app.rul_prefill <知识库 ID> --max-yuan 1 [--from <测试结果.json> ...]
--from：测试判为答对的直接存成预答，不再调用模型（S34 §6a）。

放在模块外面：费用账本由门店助手实现，要像 main 一样先注册，而 RUL 不能依赖 AGT。
"""

import argparse
import asyncio
import uuid
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app.agt import hooks as _agt_hooks  # noqa: F401 — 费用账本注册给 RUL
from app.core import db
from app.core.errors import AppError
from app.rul.service import prefill_common


def yuan(text: str) -> int:
    """元 → 微元。"""
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise argparse.ArgumentTypeError("要填数字") from None
    if not value.is_finite() or value <= 0:
        raise argparse.ArgumentTypeError("要大于 0")
    return int(value * 1_000_000)


async def _main(kb_id: uuid.UUID, max_micro: int, tested: list[Path]) -> None:
    try:
        await prefill_common(kb_id, max_micro, tested)
    except AppError as e:
        raise SystemExit(f"{e.code}：{e.message}") from None
    finally:
        await db.dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.rul_prefill")
    parser.add_argument("kb_id", type=uuid.UUID)
    parser.add_argument("--max-yuan", type=yuan, required=True)
    parser.add_argument("--from", dest="tested", type=Path, nargs="+", default=[])
    args = parser.parse_args()
    asyncio.run(_main(args.kb_id, args.max_yuan, args.tested))
