# 后端镜像。构建上下文是仓库根目录（见 infra/docker-compose.yml）。
FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

FROM python:3.14-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
WORKDIR /app

# 先只装依赖，利用镜像层缓存
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
RUN useradd --system --uid 10001 app
USER app

EXPOSE 8000
# 启动前执行迁移；迁移失败则容器启动失败
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-access-log --timeout-graceful-shutdown 5"]
