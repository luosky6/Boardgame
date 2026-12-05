"""应用配置：只从环境变量读取，仓库中不保存任何密钥。"""

from enum import StrEnum
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class AppEnv(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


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
    # 事件分发
    outbox_poll_interval_seconds: float = 2.0
    outbox_max_attempts: int = 8
    outbox_batch_size: int = 100

    @property
    def is_prod(self) -> bool:
        return self.app_env == AppEnv.PROD


@lru_cache
def get_settings() -> Settings:
    return Settings()
