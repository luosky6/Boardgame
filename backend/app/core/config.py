"""应用配置：只从环境变量读取，仓库中不保存任何密钥。"""

from enum import StrEnum
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


# 只用于开发和测试的占位值；生产环境启动时会拒绝它
DEV_SECRET = "dev-only-secret-do-not-use-in-prod"  # noqa: S105


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")

    app_env: AppEnv = AppEnv.DEV
    database_url: str = "postgresql+psycopg://boardgame:boardgame@localhost:5433/boardgame"
    test_database_url: str = (
        "postgresql+psycopg://boardgame:boardgame@localhost:5433/boardgame_test"
    )
    log_level: str = "INFO"
    scheduler_enabled: bool = True
    default_store_code: str = "S001"
    # 应用密钥：手机号加密等。只放 .env，生产环境必须设置为足够长的随机值
    app_secret: str = DEV_SECRET
    # 微信小程序 AppID 与登录适配器（mock 仅限开发 / 测试环境）
    wechat_app_id: str = "mock-app"
    wechat_auth_adapter: str = "mock"
    # 会话有效期
    app_session_days: int = 30
    admin_session_hours: int = 12
    # 对外访问地址：桌位标签链接等使用（正式环境是 https 域名）
    public_base_url: str = "http://localhost:8080"
    # 支付适配器（mock 仅限开发 / 测试环境）；线上支付多久没回调就关闭
    pay_provider: str = "mock"
    pay_timeout_minutes: int = 5
    # 通知适配器（订阅消息）：mock 只记录模板和人数；weapp 由接手方实现
    notify_provider: str = "mock"
    # 企业微信群机器人（店员通知，ADR 0008）：mock 只记日志；wecom 需要 webhook 地址（只放 .env）
    group_bot_provider: str = "mock"
    group_bot_webhook: str = ""
    # 天气适配器（S13d）：none 不抓取（默认）；mock 生成固定假数据，只用于开发演示
    weather_provider: str = "none"
    # 集石作品页读取（GAM-17，S19）：gstone 真实请求（默认）；mock 返回固定示例，只用于开发和测试
    game_lookup_provider: str = "gstone"
    # 内置管理员 admin 的初始密码（S11 spec §9.1）：首次登录必须修改；忘记密码时重置回这个值
    admin_initial_password: str = "123456"  # noqa: S105
    # 备份目录（S9c）：后端只读挂载，用于 M-13 备份列表和过期检查；空表示没有配置
    backup_dir: str = ""

    @field_validator("app_secret", mode="before")
    @classmethod
    def _blank_secret(cls, v: object) -> object:
        # .env 或 compose 里留空表示用开发密钥（生产环境启动检查会拒绝它）
        return DEV_SECRET if v in (None, "") else v

    @field_validator("public_base_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    # 事件分发
    outbox_poll_interval_seconds: float = 2.0
    outbox_max_attempts: int = 8
    outbox_batch_size: int = 100

    @property
    def is_prod(self) -> bool:
        return self.app_env == AppEnv.PROD

    def check_production_safety(self) -> None:
        """生产环境的启动检查：缺少密钥或仍在用模拟登录时拒绝启动。"""
        if not self.is_prod:
            return
        if self.app_secret == DEV_SECRET or len(self.app_secret) < 32:
            raise RuntimeError("生产环境必须设置 APP_SECRET（至少 32 个字符的随机值）")
        if self.wechat_auth_adapter == "mock":
            raise RuntimeError("生产环境不能使用模拟登录（WECHAT_AUTH_ADAPTER=mock）")
        if self.pay_provider == "mock":
            raise RuntimeError("生产环境不能使用模拟支付（PAY_PROVIDER=mock）")


@lru_cache
def get_settings() -> Settings:
    return Settings()
