# 常用命令。说明见 README.md。
SHELL := /bin/bash
.DEFAULT_GOAL := help

-include .env
export

# 服务器上在 .env 里设 COMPOSE_FILES="infra/docker-compose.yml infra/docker-compose.server.yml"（S11）
COMPOSE_FILES ?= infra/docker-compose.yml
COMPOSE := docker compose $(foreach f,$(subst ",,$(COMPOSE_FILES)),-f $(f)) --env-file .env
BACKEND := cd backend && uv run

.PHONY: help up down logs dev dev-db dev-backend dev-miniapp dev-admin install \
        migrate migration seed seed-up bgg-catalog gstone-catalog api test test-backend test-frontend lint lint-backend \
        lint-frontend lint-docs verify weapp backup restore-drill reset smoke

WEB_PORT ?= 8080

help: ## 列出全部命令
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## 安装后端和前端依赖
	cd backend && uv sync
	pnpm install

up: ## 用 Docker Compose 启动完整环境（含自动备份），入口 http://localhost:8080
	@mkdir -p backups && chmod 750 backups
	BACKUP_UID=$${BACKUP_UID:-$$(id -u)} BACKUP_GID=$${BACKUP_GID:-$$(id -g)} $(COMPOSE) --profile backup up -d --build

down: ## 停止完整环境
	$(COMPOSE) --profile backup down

logs: ## 查看完整环境的日志
	$(COMPOSE) logs -f --tail=100

dev-db: ## 只启动数据库容器（本机开发用）
	$(COMPOSE) up -d db

dev: dev-db ## 本机开发模式：数据库在容器里，后端和前端热更新
	$(MAKE) migrate
	$(MAKE) -j3 dev-backend dev-miniapp dev-admin

dev-backend:
	$(BACKEND) uvicorn app.main:app --reload --port 8000 --no-access-log --timeout-graceful-shutdown 3

dev-miniapp:
	pnpm --filter miniapp dev:h5

dev-admin:
	pnpm --filter admin-web dev

migrate: ## 执行数据库迁移
	$(BACKEND) alembic upgrade head

migration: ## 新建迁移：make migration module=plt name=init
	@test -n "$(module)" -a -n "$(name)" || (echo "用法：make migration module=<模块> name=<说明>" && exit 1)
	$(BACKEND) alembic revision --autogenerate -m "$(module)_$(name)"

seed: ## 导入种子数据（可以重复执行）
	$(BACKEND) python -m seeds

seed-up: ## 向 make up 启动的环境导入种子数据（演示门店、桌位、账号；可以重复执行）
	$(COMPOSE) exec -T backend python -m seeds

bgg-catalog: ## 用 BGG 官方 API 重新生成种子桌游目录（需要 .env 里的 BGG_TOKEN）
	$(BACKEND) python -m seeds.bgg_fetch

gstone-catalog: ## 从集石生成本地测试桌游目录（只存本机，不进仓库）
	$(BACKEND) python -m seeds.gstone_fetch

api: ## 导出 OpenAPI 并重新生成 packages/api-client
	$(BACKEND) python -m app.openapi_export ../packages/api-client/openapi.json
	pnpm --filter @boardgame/api-client generate

test: test-backend test-frontend ## 运行全部测试

test-backend:
	$(BACKEND) pytest

test-frontend:
	pnpm -r --if-present run test

lint: lint-backend lint-frontend lint-docs ## 运行全部检查（代码风格、模块边界、前端规则、文档链接与验收追溯）

lint-docs: ## 文档相对链接有效；每条 MVP 验收场景都有自动化测试（S11）
	python3 scripts/check_links.py
	python3 scripts/ac_trace.py

verify: ## 交付前本机全部检查：lint、全部测试、API 类型是否最新、微信小程序构建（S11）
	$(MAKE) lint
	$(MAKE) test
	./scripts/check-api-client.sh
	$(MAKE) weapp
	@echo "全部检查通过。完整环境再跑：make up → 导入种子数据 → make smoke → make restore-drill"

lint-backend:
	$(BACKEND) ruff check .
	$(BACKEND) ruff format --check .
	$(BACKEND) lint-imports

lint-frontend:
	pnpm -r --if-present run lint

smoke: ## 对 make up 启动的完整环境跑冒烟测试（首次需 pnpm --filter @boardgame/smoke install-browser；HTTPS 用 SMOKE_BASE_URL；自动带上 .env 的站点密码）
	BASE_URL=$${SMOKE_BASE_URL:-http://localhost:$(WEB_PORT)} \
	SMOKE_SITE_USER=$${SMOKE_SITE_USER:-$(SITE_USER)} SMOKE_SITE_PASSWORD=$${SMOKE_SITE_PASSWORD:-$(SITE_PASSWORD)} \
	pnpm --filter @boardgame/smoke smoke

weapp: ## 把小程序编译成微信小程序产物（用于自检）
	pnpm --filter miniapp build:weapp

backup: ## 备份数据库到 backups/
	./scripts/backup.sh

restore-drill: ## 恢复演练：最新备份恢复到临时库并核验，不碰正在用的库
	./scripts/restore-drill.sh

reset: ## 清空本地数据库，重新迁移并导入种子数据
	$(BACKEND) python -m app.dbtools reset
	$(MAKE) migrate
	$(MAKE) seed
