"""正式环境的启动检查（S11-AC-06）：缺密钥、模拟登录、模拟支付、弱初始管理员密码、
没有受限数据库账号时拒绝启动（安全审查 H1、H2）。"""

import pytest

from app.core.config import AppEnv, Settings

GOOD = {
    "app_env": AppEnv.PROD,
    "app_secret": "x" * 40,
    "wechat_auth_adapter": "weapp",
    "pay_provider": "wechat",
    "admin_initial_password": "k3J9-strong-initial",
    "app_db_password": "r" * 24,
}


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"app_secret": ""}, "APP_SECRET"),
        ({"app_secret": "short"}, "APP_SECRET"),
        ({"wechat_auth_adapter": "mock"}, "模拟登录"),
        ({"pay_provider": "mock"}, "模拟支付"),
        ({"app_db_password": ""}, "APP_DB_PASSWORD"),
        ({"app_db_password": "short"}, "APP_DB_PASSWORD"),
        ({"admin_initial_password": "123456"}, "ADMIN_INITIAL_PASSWORD"),
        ({"admin_initial_password": "short-pass1"}, "ADMIN_INITIAL_PASSWORD"),
        ({"admin_initial_password": ""}, "ADMIN_INITIAL_PASSWORD"),
    ],
)
def test_prod_refuses_unsafe_settings(override: dict[str, object], message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        Settings(**{**GOOD, **override}).check_production_safety()  # type: ignore[arg-type]


def test_prod_accepts_real_adapters_and_dev_allows_mock() -> None:
    Settings(**GOOD).check_production_safety()  # type: ignore[arg-type]
    Settings(app_env=AppEnv.DEV, wechat_auth_adapter="mock").check_production_safety()


def test_prod_default_admin_password_refused_dev_keeps_it() -> None:
    """不设 ADMIN_INITIAL_PASSWORD 时用默认 123456：开发、验收环境照常，正式环境拒绝启动。"""
    defaults = {k: v for k, v in GOOD.items() if k != "admin_initial_password"}
    with pytest.raises(RuntimeError, match="ADMIN_INITIAL_PASSWORD"):
        Settings(**defaults).check_production_safety()  # type: ignore[arg-type]
    dev = Settings(app_env=AppEnv.DEV)
    assert dev.admin_initial_password == "123456"
    dev.check_production_safety()


def test_runtime_url_swaps_only_the_account() -> None:
    owner = "postgresql+psycopg://boardgame:owner-pw@db:5432/boardgame"
    s = Settings(database_url=owner, app_db_user="boardgame_app", app_db_password="p@ss/word")
    assert s.runtime_database_url == (
        "postgresql+psycopg://boardgame_app:p%40ss%2Fword@db:5432/boardgame"
    )
    assert Settings(database_url=owner).runtime_database_url == owner
