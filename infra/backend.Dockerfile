# 后端镜像。构建上下文是仓库根目录（见 infra/docker-compose.yml）。
# 国内服务器构建（deployment.md §5.1）：UV_IMAGE 换成能拉到的同版本 uv 镜像；
# PYPI_FILES_MIRROR 把 uv.lock 里的 https://files.pythonhosted.org/ 换成镜像站（哈希仍按锁文件校验）。不设则原样构建
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10
FROM ${UV_IMAGE} AS uv

FROM python:3.14-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
WORKDIR /app

# 先只装依赖，利用镜像层缓存
COPY backend/pyproject.toml backend/uv.lock ./
ARG PYPI_FILES_MIRROR=
RUN if [ -n "$PYPI_FILES_MIRROR" ]; then sed -i "s#https://files.pythonhosted.org/#${PYPI_FILES_MIRROR}#g" uv.lock; fi && \
    uv sync --frozen --no-dev --no-install-project

COPY backend/ ./
RUN useradd --system --uid 10001 app && \
    mkdir -p /data/agt-files && chown app /data/agt-files  # S27d 工作台文件卷：新卷沿用这个属主
USER app

EXPOSE 8000
# 先检查配置，不合格就退出、不动数据库（S46）。启动前用拥有者账号执行迁移，再给运行时账号授权（APP_DB_PASSWORD，安全审查 H2）；任一步失败则容器启动失败。
# 之后应用本身只用受限的运行时账号连库（Settings.runtime_database_url）
CMD ["sh", "-c", "python -m app.startup_check && alembic upgrade head && python -m app.dbtools grant-runtime && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-access-log --timeout-graceful-shutdown 5"]
