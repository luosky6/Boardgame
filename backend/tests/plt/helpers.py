import httpx
from sqlalchemy import func, select

from app.core.config import AppEnv, Settings
from app.core.db import UnitOfWork
from app.main import create_app


def client() -> httpx.AsyncClient:
    app = create_app(Settings(app_env=AppEnv.TEST, scheduler_enabled=False))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def count(model) -> int:
    async with UnitOfWork() as s:
        return (await s.execute(select(func.count()).select_from(model))).scalar_one()
