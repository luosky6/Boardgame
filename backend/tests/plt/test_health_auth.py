"""健康检查（PLT-04）与鉴权占位依赖（S1-AC-13）。"""

import httpx
import pytest

from app.core.config import AppEnv, Settings
from app.main import create_app
from app.plt import api as plt_api


def _client(env: AppEnv = AppEnv.TEST) -> httpx.AsyncClient:
    app = create_app(Settings(app_env=env))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_health_and_request_id():
    async with _client() as c:
        r = await c.get("/health", headers={"X-Request-ID": "abc"})
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}
    assert r.headers["X-Request-ID"] == "abc"


async def test_ready_when_migrations_latest():
    async with _client() as c:
        r = await c.get("/ready")
    assert r.status_code == 200
    assert r.json()["migration"] == "latest"


async def test_ready_when_migrations_outdated(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(plt_api, "_head_revision", lambda: "9999")
    async with _client() as c:
        r = await c.get("/ready")
    assert r.status_code == 503
    assert r.json()["migration"] == "outdated"


async def test_business_endpoints_require_token():
    """S2 起没有开发环境的免登录身份：不带令牌一律 401，带无效令牌也是 401。"""
    for env in (AppEnv.DEV, AppEnv.PROD):
        async with _client(env) as c:
            missing = await c.get("/api/v1/plt/ping")
            invalid = await c.get("/api/v1/plt/ping", headers={"Authorization": "Bearer nope"})
        assert missing.status_code == 401
        assert missing.json()["code"] == "CORE_AUTH_REQUIRED"
        assert missing.json()["request_id"]
        assert invalid.status_code == 401
        assert invalid.json()["code"] == "CORE_AUTH_INVALID"


async def test_prod_hides_docs_and_test_endpoints():
    async with _client(AppEnv.PROD) as c:
        docs = await c.get("/docs")
        test_api = await c.post("/_test/echo", json={})
    assert docs.status_code == 404
    assert test_api.status_code == 404
