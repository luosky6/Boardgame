"""微信登录适配器（硬性规则 6）。

- mock：开发和测试用。登录 code 形如 `mock:<名字>`，同一个名字得到同一个模拟 openid；
  手机号 code 形如 `mock-phone:<11 位手机号>`。
  生产环境禁止使用（Settings.check_production_safety）。
- weapp：正式实现（调用 code2Session、getPhoneNumber），由接手方实现。
"""

import hashlib
from dataclasses import dataclass
from typing import Protocol

from app.core.config import get_settings
from app.core.errors import AppError


@dataclass(frozen=True)
class WechatIdentityInfo:
    openid: str
    unionid: str | None = None


class WechatAuth(Protocol):
    async def exchange_code(self, code: str) -> WechatIdentityInfo: ...

    async def exchange_phone_code(self, code: str) -> str: ...


class MockWechatAuth:
    async def exchange_code(self, code: str) -> WechatIdentityInfo:
        if not code.startswith("mock:") or len(code) <= 5:
            raise AppError("IAM_LOGIN_CODE_INVALID", "登录凭证无效")
        name = code[5:]
        return WechatIdentityInfo(openid="mock-" + hashlib.sha256(name.encode()).hexdigest()[:24])

    async def exchange_phone_code(self, code: str) -> str:
        if not code.startswith("mock-phone:"):
            raise AppError("IAM_PHONE_CODE_INVALID", "手机号授权无效")
        return code.removeprefix("mock-phone:")


class WeappWechatAuth:
    async def exchange_code(self, code: str) -> WechatIdentityInfo:
        raise NotImplementedError("微信登录的正式实现由接手方完成（ADR 0004）")

    async def exchange_phone_code(self, code: str) -> str:
        raise NotImplementedError("微信手机号授权的正式实现由接手方完成（ADR 0004）")


def get_wechat_auth() -> WechatAuth:
    settings = get_settings()
    if settings.wechat_auth_adapter == "weapp":
        return WeappWechatAuth()
    if settings.wechat_auth_adapter != "mock" or settings.is_prod:
        raise AppError("IAM_LOGIN_UNAVAILABLE", "登录服务未配置", status_code=503)
    return MockWechatAuth()
