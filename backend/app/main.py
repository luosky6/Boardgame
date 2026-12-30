"""FastAPI 应用入口：uvicorn app.main:app"""

import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response

from app.agt import api as agt_api
from app.agt import hooks as _agt_hooks  # noqa: F401 — 费用账本注册给 RUL；注销删对话
from app.agt import jobs as _agt_jobs  # noqa: F401 — 中断的轮次、过期对话
from app.core import db
from app.core.auth import register_permission_label, register_token_resolver
from app.core.config import AppEnv, Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import (
    accept_request_id,
    configure_logging,
    reset_request_id,
    set_request_id,
)
from app.dat import api as dat_api
from app.dat import hooks as _dat_hooks  # noqa: F401 — 注销时删除报告
from app.dat import jobs as _dat_jobs  # noqa: F401 — 埋点汇总、清理与个人报告
from app.gam import api as gam_api
from app.gam import hooks as _gam_hooks  # noqa: F401 — 订阅桌位释放、注销
from app.gam import jobs as _gam_jobs  # noqa: F401 — 想玩清单有货提醒
from app.iam import api as iam_api
from app.iam import jobs as _iam_jobs  # noqa: F401 — 登记定时任务
from app.iam import service as iam_service
from app.iot import api as iot_api
from app.iot import jobs as _iot_jobs  # noqa: F401 — 推断时钟、离线检查、观测清理
from app.mbr import api as mbr_api
from app.mbr import hooks as _mbr_hooks  # noqa: F401 — 注销时删除画像
from app.mbr import jobs as _mbr_jobs  # noqa: F401 — 每天刷新顾客画像
from app.member_services import register_member_services
from app.ops import api as ops_api
from app.ops import hooks as _ops_hooks  # noqa: F401 — 归位工单、异常
from app.ops import jobs as _ops_jobs  # noqa: F401 — 超时未结账
from app.plt import api as plt_api
from app.plt import hooks as _plt_hooks  # noqa: F401 — 通知中心、实时信号
from app.plt import jobs as _plt_jobs  # noqa: F401 — 清幂等记录里的顾客资料
from app.plt.service import config as plt_config
from app.rsv import api as rsv_api
from app.rsv import hooks as _rsv_hooks  # noqa: F401 — 订阅押金付清、到店
from app.rsv import jobs as _rsv_jobs  # noqa: F401 — 爽约与押金过期
from app.rul import api as rul_api
from app.rul import hooks as _rul_hooks  # noqa: F401 — 注销时删除问答
from app.rul import jobs as _rul_jobs  # noqa: F401 — 中断的提问、过期记录
from app.ses import api as ses_api
from app.ses import hooks as _ses_hooks  # noqa: F401 — 注册停用 / 注销检查
from app.str import api as str_api
from app.txn import api as txn_api
from app.txn import hooks as _txn_hooks  # noqa: F401 — 注销检查
from app.txn import jobs as _txn_jobs  # noqa: F401 — 关闭超时未付的支付

logger = logging.getLogger("app.access")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    register_member_services()
    register_token_resolver(iam_service.resolve_token)
    register_permission_label(iam_service.permission_label)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        from app.plt.runtime import BackgroundRuntime

        settings.check_production_safety()
        mocked = settings.mocked_channels()
        if mocked and settings.app_env != AppEnv.TEST:
            logger.warning("正在使用模拟实现（不会真的收款或登录微信）：%s", "、".join(mocked))
        if settings.is_prod:
            await db.check_runtime_role()
        async with db.UnitOfWork() as session:
            await iam_service.verify_permission_catalog(session)
        if settings.app_env != AppEnv.TEST:
            # 内置管理员（S11 spec §9.1）：没有任何后台密码账号时自动建
            async with db.UnitOfWork() as session:
                if await iam_service.admin_password.ensure_builtin_admin(session):
                    logger.info("builtin admin created username=admin")

        runtime = BackgroundRuntime(settings)
        await runtime.start()
        try:
            yield
        finally:
            await runtime.stop()
            await db.dispose_engine()

    app = FastAPI(
        title="桌游店数字化运营系统 API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_prod else "/docs",
        openapi_url=None if settings.is_prod else "/openapi.json",
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = accept_request_id(request.headers.get("X-Request-ID"))
        token = set_request_id(request_id)
        versions = plt_config.begin_request(request.headers.get(plt_config.BASE_HEADER))
        base = ""
        started = time.perf_counter()
        status = 500  # 接口抛出未处理的错误时，由外层返回 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            base = plt_config.end_request(versions)
            logger.info(
                "request",
                extra={
                    "method": request.method,
                    # 只记路由，不记原网址：路径里有支付码、桌位令牌、会员码（S48）
                    "route": getattr(request.scope.get("route"), "path", "-"),
                    "status": status,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            reset_request_id(token)
        response.headers["X-Request-ID"] = request_id
        if base and response.status_code < 400:
            response.headers[plt_config.BASE_HEADER] = base  # 设置的版本，保存时带回（S28e）
        return response

    app.state.settings = settings
    install_error_handlers(app)
    app.include_router(plt_api.public_router)
    app.include_router(plt_api.api_router)
    app.include_router(iam_api.router)
    app.include_router(str_api.router)
    app.include_router(gam_api.router)
    app.include_router(ses_api.router)
    app.include_router(txn_api.router)
    app.include_router(mbr_api.router)
    app.include_router(rsv_api.router)
    app.include_router(ops_api.router)
    app.include_router(dat_api.router)
    app.include_router(iot_api.router)
    app.include_router(rul_api.router)
    app.include_router(agt_api.router)
    if settings.app_env in (AppEnv.DEV, AppEnv.TEST):
        from app.plt import dev_api

        app.include_router(dev_api.router)
        from app.txn import dev_api as txn_dev_api

        app.include_router(txn_dev_api.router)
    return app


app = create_app()
