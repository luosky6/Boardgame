import httpx
from sqlalchemy import func, select

from app.core.auth import Principal, get_optional_principal
from app.core.config import AppEnv, Settings
from app.core.db import UnitOfWork
from app.main import create_app

TEST_PRINCIPAL = Principal(actor_type="USER", actor_id="test")


def client(principal: Principal | None = TEST_PRINCIPAL) -> httpx.AsyncClient:
    """测试客户端。默认以一个固定身份访问（跳过令牌解析）；principal=None 表示未登录。"""
    app = create_app(Settings(app_env=AppEnv.TEST, scheduler_enabled=False))
    if principal is not None:
        app.dependency_overrides[get_optional_principal] = lambda: principal
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def count(model) -> int:
    async with UnitOfWork() as s:
        return (await s.execute(select(func.count()).select_from(model))).scalar_one()
