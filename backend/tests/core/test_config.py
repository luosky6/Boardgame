"""正式环境的启动检查（S11-AC-06）：缺密钥、模拟登录、模拟支付、弱初始管理员密码、
没有受限数据库账号时拒绝启动（安全审查 H1、H2）。S46：填错或没接入的支付、登录也拒绝。"""

import pytest
from pydantic import ValidationError

from app import startup_check
from app.core import config
from app.core.config import AppEnv, Settings
from app.core.errors import AppError
from app.iam.adapters import wechat
from app.main import create_app
from app.txn.adapters import pay

GOOD = {
    "app_env": AppEnv.PROD,
    "app_secret": "x" * 40,
    "wechat_auth_adapter": "weapp",
    "pay_provider": "wechat",
    "admin_initial_password": "k3J9-strong-initial",
    "app_db_password": "r" * 24,
    "wechat_app_id": "wx-real",
}


@pytest.fixture
def connected(monkeypatch: pytest.MonkeyPatch) -> None:
    """假设微信登录和支付已经接入，用来单独检查其他项。"""
    monkeypatch.setattr(config, "READY_PAY_PROVIDERS", frozenset({"wechat"}))
    monkeypatch.setattr(config, "READY_WECHAT_AUTH_ADAPTERS", frozenset({"weapp"}))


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
        ({"wechat_app_id": ""}, "WECHAT_APP_ID"),
        ({"wechat_app_id": " "}, "WECHAT_APP_ID"),
        ({"wechat_app_id": "mock-app"}, "WECHAT_APP_ID"),
    ],
)
@pytest.mark.usefixtures("connected")
def test_prod_refuses_unsafe_settings(override: dict[str, object], message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        Settings(**{**GOOD, **override}).check_production_safety()  # type: ignore[arg-type]


@pytest.mark.usefixtures("connected")
def test_prod_accepts_real_adapters_and_dev_allows_mock() -> None:
    Settings(**GOOD).check_production_safety()  # type: ignore[arg-type]
    Settings(app_env=AppEnv.DEV, wechat_auth_adapter="mock").check_production_safety()


@pytest.mark.usefixtures("connected")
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


@pytest.mark.parametrize("env", list(AppEnv))
@pytest.mark.parametrize("field", ["pay_provider", "wechat_auth_adapter"])
@pytest.mark.parametrize("value", ["", "Mock", " mock", "wechatpay", "none"])
def test_unknown_adapter_refused_everywhere(env: AppEnv, field: str, value: str) -> None:
    """S46-AC-01"""
    with pytest.raises(ValidationError, match=field.upper()):
        Settings(**{"app_env": env, field: value})  # type: ignore[arg-type]


def test_prod_refuses_unconnected_channels(monkeypatch: pytest.MonkeyPatch) -> None:
    """S46-AC-02：微信登录、支付还没接入时，正式环境不能启动；只接好一个也不行。"""
    good = Settings(**GOOD)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="微信登录还没有接入"):
        good.check_production_safety()
    monkeypatch.setattr(config, "READY_WECHAT_AUTH_ADAPTERS", frozenset({"weapp"}))
    with pytest.raises(RuntimeError, match="微信支付还没有接入"):
        good.check_production_safety()


async def test_ready_list_matches_implementation() -> None:
    """S46-AC-02：现在的正式实现都是占位，所以不能出现在已接入名单里。接入时改掉本用例。"""
    with pytest.raises(NotImplementedError):
        pay.WechatPayProvider().create(pay.PayRequest("p", 1, "x"))
    with pytest.raises(NotImplementedError):
        await wechat.WeappWechatAuth().exchange_code("x")
    assert "wechat" not in config.READY_PAY_PROVIDERS
    assert "weapp" not in config.READY_WECHAT_AUTH_ADAPTERS


def test_prod_never_gets_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    """S46-AC-03、04：绕过启动检查也拿不到模拟实现；开发环境照常。"""
    prod = Settings(app_env=AppEnv.PROD, pay_provider="mock", wechat_auth_adapter="mock")
    monkeypatch.setattr(pay, "get_settings", lambda: prod)
    monkeypatch.setattr(wechat, "get_settings", lambda: prod)
    with pytest.raises(RuntimeError, match="支付渠道"):
        pay.get_provider()
    with pytest.raises(AppError):
        wechat.get_wechat_auth()
    dev = Settings(app_env=AppEnv.DEV, pay_provider="mock", wechat_auth_adapter="mock")
    monkeypatch.setattr(pay, "get_settings", lambda: dev)
    monkeypatch.setattr(wechat, "get_settings", lambda: dev)
    assert isinstance(pay.get_provider(), pay.MockPayProvider)
    assert isinstance(wechat.get_wechat_auth(), wechat.MockWechatAuth)


async def test_app_start_runs_the_check() -> None:
    """S46-AC-02：应用启动时真的会检查，在连数据库之前退出。"""
    app = create_app(Settings(**GOOD))  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="微信登录还没有接入"):
        async with app.router.lifespan_context(app):
            pass


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"PAY_PROVIDER": "wechatpay"}, "PAY_PROVIDER"),
        ({"PAY_PROVIDER": ""}, "PAY_PROVIDER"),
        ({"WECHAT_AUTH_ADAPTER": "x"}, "WECHAT_AUTH_ADAPTER"),
        ({"APP_ENV": "production"}, "app_env"),
        ({"APP_ENV": ""}, "app_env"),
        ({"APP_ENV": "prod", "APP_SECRET": "x" * 40}, "模拟登录"),
        ({}, None),
    ],
)
def test_container_check(
    env: dict[str, str],
    message: str | None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """S46-AC-01、02：从环境变量读到的错误值，容器在迁移数据库之前就退出；报错不带填的值。"""
    base = {"APP_ENV": "dev", "PAY_PROVIDER": "mock", "WECHAT_AUTH_ADAPTER": "mock"}
    for k, v in {**base, **env}.items():
        monkeypatch.setenv(k, v)
    config.get_settings.cache_clear()
    try:
        assert startup_check.main() == (1 if message else 0)
    finally:
        config.get_settings.cache_clear()
    err = capsys.readouterr().err
    assert (message or "") in err
    assert "wechatpay" not in err


def test_mocked_channels() -> None:
    assert Settings(pay_provider="mock", wechat_auth_adapter="mock").mocked_channels() == [
        "支付",
        "微信登录",
    ]
    assert Settings(pay_provider="wechat", wechat_auth_adapter="weapp").mocked_channels() == []
