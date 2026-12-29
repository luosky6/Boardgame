"""应用配置：只从环境变量读取，仓库中不保存任何密钥。"""

from enum import StrEnum
from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class AppEnv(StrEnum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


# 只用于开发和测试的占位值；生产环境启动时会拒绝它
DEV_SECRET = "dev-only-secret-do-not-use-in-prod"  # noqa: S105
# 内置管理员的默认初始密码（S11 spec §9.1）：只在开发和验收环境可用，生产环境启动时拒绝
DEV_ADMIN_PASSWORD = "123456"  # noqa: S105
PROD_ADMIN_PASSWORD_MIN = 12

# 支付、微信登录能填的值。填错时任何环境都不能启动，不会悄悄换成模拟实现（S46）
PAY_PROVIDERS = ("mock", "wechat")
WECHAT_AUTH_ADAPTERS = ("mock", "weapp")
# 已经接入、正式环境可以用的渠道。接手方完成真机登录、回调、退款和对账验收后才能加进来
# （docs/handover/miniapp-migration.md §3）；名单为空时正式环境不能启动
READY_PAY_PROVIDERS: frozenset[str] = frozenset()
READY_WECHAT_AUTH_ADAPTERS: frozenset[str] = frozenset()
MOCK_APP_ID = "mock-app"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=("../.env", ".env"),
        extra="ignore",
        hide_input_in_errors=True,  # 报错里不带填的值，防止误贴的密钥进日志
    )

    app_env: AppEnv = AppEnv.DEV
    database_url: str = "postgresql+psycopg://boardgame:boardgame@localhost:5433/boardgame"
    test_database_url: str = (
        "postgresql+psycopg://boardgame:boardgame@localhost:5433/boardgame_test"
    )
    # 运行时数据库账号（安全审查 H2）：设置密码后，迁移和授权仍用 database_url 的拥有者账号，
    # 应用自身改用这个受限账号（只有增删改查，只追加的表没有 UPDATE / DELETE）。
    # 由 `python -m app.dbtools grant-runtime` 建立和授权；留空表示和拥有者共用（仅限开发环境）
    app_db_user: str = "boardgame_app"
    app_db_password: str = ""
    log_level: str = "INFO"
    scheduler_enabled: bool = True
    default_store_code: str = "S001"
    # 应用密钥：手机号加密等。只放 .env，生产环境必须设置为足够长的随机值
    app_secret: str = DEV_SECRET
    # 微信小程序 AppID 与登录适配器（mock 仅限开发 / 测试环境）
    wechat_app_id: str = MOCK_APP_ID
    wechat_auth_adapter: str = "mock"
    # 会话有效期
    app_session_days: int = 30
    admin_session_hours: int = 12
    # 对外访问地址：桌位标签链接等使用（正式环境是 https 域名）
    public_base_url: str = "http://localhost:8080"
    # 支付适配器（mock 仅限开发 / 测试环境）；超时分钟数在后台设置（txn.settings）
    pay_provider: str = "mock"
    # 通知适配器（订阅消息）：mock 只记录模板和人数；weapp 由接手方实现
    notify_provider: str = "mock"
    # 企业微信群机器人（店员通知，ADR 0008）：mock 只记日志；wecom 需要 webhook 地址（只放 .env）
    group_bot_provider: str = "mock"
    group_bot_webhook: str = ""
    # 天气适配器（S13d）：none 不抓取（默认）；mock 生成固定假数据，只用于开发演示
    weather_provider: str = "none"
    # 集石作品页读取（GAM-17，S19）：gstone 真实请求（默认）；mock 返回固定示例，只用于开发和测试
    game_lookup_provider: str = "gstone"
    # 规则助手（S24a，ADR 0013）：mock 不联网；deepseek 需要密钥（只放 .env）
    rules_llm_provider: str = "mock"
    # 门店助手（S27a，ADR 0014）：mock 不联网；deepseek 与规则助手共用密钥
    agent_llm_provider: str = "mock"
    deepseek_api_key: str = ""
    # 找规则（S27f）：网页搜索、读取和规则书下载。mock 不联网；deepseek 用上面的密钥
    agent_web_provider: str = "mock"
    # 下载规则书时额外放行的网段（逗号分隔）；本机代理把域名解析成假地址时才填，如 198.18.0.0/15
    rules_download_allow_nets: str = ""
    # 店长工作台上传的文件目录（S27d）；容器里挂卷 agt-files
    agt_file_dir: str = "var/agt-files"
    # 向量模型目录（model.onnx、tokenizer.json）；留空则只用关键词检索
    rules_embed_model_dir: str = ""
    # 内置管理员 admin 的初始密码（S11 spec §9.1）：首次登录必须修改；忘记密码时重置回这个值
    admin_initial_password: str = DEV_ADMIN_PASSWORD
    # 备份目录（S9c）：后端只读挂载，用于 M-13 备份列表和过期检查；空表示没有配置
    backup_dir: str = ""

    @field_validator("app_secret", mode="before")
    @classmethod
    def _blank_secret(cls, v: object) -> object:
        # .env 或 compose 里留空表示用开发密钥（生产环境启动检查会拒绝它）
        return DEV_SECRET if v in (None, "") else v

    @field_validator("pay_provider")
    @classmethod
    def _known_pay_provider(cls, v: str) -> str:
        if v not in PAY_PROVIDERS:
            raise ValueError(f"PAY_PROVIDER 只能填 {'、'.join(PAY_PROVIDERS)}")
        return v

    @field_validator("wechat_auth_adapter")
    @classmethod
    def _known_wechat_auth(cls, v: str) -> str:
        if v not in WECHAT_AUTH_ADAPTERS:
            raise ValueError(f"WECHAT_AUTH_ADAPTER 只能填 {'、'.join(WECHAT_AUTH_ADAPTERS)}")
        return v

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

    @property
    def runtime_database_url(self) -> str:
        """应用运行时用的连接：设置了 APP_DB_PASSWORD 时换成受限账号，否则就是 database_url。"""
        if not self.app_db_password:
            return self.database_url
        return runtime_url(self.database_url, self.app_db_user, self.app_db_password)

    def mocked_channels(self) -> list[str]:
        """正在用模拟实现的支付、登录，启动时写进日志。"""
        return [
            label
            for label, value in (
                ("支付", self.pay_provider),
                ("微信登录", self.wechat_auth_adapter),
            )
            if value == "mock"
        ]

    def check_production_safety(self) -> None:
        """生产环境的启动检查：缺少密钥，或支付、微信登录还没接好时拒绝启动。"""
        if not self.is_prod:
            return
        if self.app_secret == DEV_SECRET or len(self.app_secret) < 32:
            raise RuntimeError("生产环境必须设置 APP_SECRET（至少 32 个字符的随机值）")
        if self.wechat_auth_adapter == "mock":
            raise RuntimeError("生产环境不能使用模拟登录（WECHAT_AUTH_ADAPTER=mock）")
        if self.pay_provider == "mock":
            raise RuntimeError("生产环境不能使用模拟支付（PAY_PROVIDER=mock）")
        if self.wechat_auth_adapter not in READY_WECHAT_AUTH_ADAPTERS:
            raise RuntimeError(
                f"微信登录还没有接入（WECHAT_AUTH_ADAPTER={self.wechat_auth_adapter}），"
                "生产环境不能启动"
            )
        if self.pay_provider not in READY_PAY_PROVIDERS:
            raise RuntimeError(
                f"微信支付还没有接入（PAY_PROVIDER={self.pay_provider}），生产环境不能启动"
            )
        if self.wechat_app_id.strip() in ("", MOCK_APP_ID):
            raise RuntimeError("生产环境必须设置 WECHAT_APP_ID")
        if len(self.app_db_password) < 16:
            raise RuntimeError(
                "生产环境必须设置 APP_DB_PASSWORD（至少 16 个字符的随机值）："
                "应用用受限的数据库账号运行"
            )
        # 改密码接口不需要登录：初始密码公开时，上线后店长改密码之前谁都能抢先接管 admin
        if self.admin_initial_password == DEV_ADMIN_PASSWORD or (
            len(self.admin_initial_password) < PROD_ADMIN_PASSWORD_MIN
        ):
            raise RuntimeError(
                f"生产环境必须设置 ADMIN_INITIAL_PASSWORD（至少 {PROD_ADMIN_PASSWORD_MIN} 个字符的"
                "随机值，不能用默认的 123456）"
            )


def runtime_url(owner_url: str, user: str, password: str) -> str:
    """把拥有者账号的连接换成同一个库的另一个账号（主机、端口、库名不变）。"""
    url = make_url(owner_url).set(username=user, password=password)
    return url.render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
