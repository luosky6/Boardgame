"""正式环境的启动检查（S11-AC-06）：缺密钥、模拟登录、模拟支付时拒绝启动。"""

import pytest

from app.core.config import AppEnv, Settings

GOOD = {
    "app_env": AppEnv.PROD,
    "app_secret": "x" * 40,
    "wechat_auth_adapter": "weapp",
    "pay_provider": "wechat",
}


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"app_secret": ""}, "APP_SECRET"),
        ({"app_secret": "short"}, "APP_SECRET"),
        ({"wechat_auth_adapter": "mock"}, "模拟登录"),
        ({"pay_provider": "mock"}, "模拟支付"),
    ],
)
def test_prod_refuses_unsafe_settings(override: dict[str, object], message: str) -> None:
    with pytest.raises(RuntimeError, match=message):
        Settings(**{**GOOD, **override}).check_production_safety()  # type: ignore[arg-type]


def test_prod_accepts_real_adapters_and_dev_allows_mock() -> None:
    Settings(**GOOD).check_production_safety()  # type: ignore[arg-type]
    Settings(app_env=AppEnv.DEV, wechat_auth_adapter="mock").check_production_safety()
