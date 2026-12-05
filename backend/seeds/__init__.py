"""种子数据。用法：python -m seeds（make seed）。

- 每个模块一个函数 `seed_<模块>(session)`，只通过该模块的公开 service 写入（硬性规则 1）。
- 必须可以重复执行：已存在就跳过，不产生重复数据（S1-AC-11）。
- 只放演示和测试需要的数据，不放真实价格和个人资料。
- S1 只有 PLT 的基础配置；门店 S001 由 S2 在 STR 模块建表后加入（ID 与 app.core.store 生成的一致）。
"""

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.plt.service import config

# 种子配置一律从这个时间起生效
SEED_EFFECTIVE_FROM = datetime(2000, 1, 1, tzinfo=UTC)


async def seed_plt(session: AsyncSession) -> list[str]:
    created = []
    defaults = {
        # 营业日和展示使用的时区（CLAUDE.md 硬性规则 3）
        "system.timezone": {"business_timezone": "Asia/Shanghai"},
    }
    for key, value in defaults.items():
        if await config.ensure_default(session, key, value, effective_from=SEED_EFFECTIVE_FROM):
            created.append(f"config:{key}")
    return created


SEEDERS = [seed_plt]


async def run_all(session: AsyncSession) -> list[str]:
    created: list[str] = []
    for seeder in SEEDERS:
        created += await seeder(session)
    return created
