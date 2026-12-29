# 常用命令。说明见 README.md。
SHELL := /bin/bash
.DEFAULT_GOAL := help

# 三套环境（ADR 0010）：make <命令> env=dev|test|prod，默认 dev。
#   dev  读 .env，      项目名 boardgame，      本机开发（也可以 make dev-remote 只跑前端、接口接 test）
#   test 读 .env.test， 项目名 boardgame-test， 验收服务器（站点密码必填）
#   prod 读 .env.prod， 项目名 boardgame-prod， 正式服务器（HTTPS）
# 同一台服务器可以同时跑三套（各一个部署目录）：容器、数据卷、备份目录、端口都分开。
env ?= dev
ifeq ($(filter $(env),dev test prod),)
$(error env 只能是 dev、test、prod)
endif
ENV_FILE := $(if $(filter dev,$(env)),.env,.env.$(env))
-include $(ENV_FILE)
export
ifdef COMPOSE_FILES
$(error $(ENV_FILE) 里的 COMPOSE_FILES 已废弃：删掉它，改用 env=dev|test|prod（见 docs/handover/deployment.md §3）)
endif
BG_ENV := $(env)
COMPOSE_PROJECT_NAME ?= $(if $(filter dev,$(env)),boardgame,boardgame-$(env))
WEB_PORT ?= $(if $(filter dev,$(env)),8080,$(if $(filter test,$(env)),8090,80))
# 备份目录：相对 infra/ 的路径或绝对路径；dev 用仓库下 backups/，test、prod 各用 backups/<环境>/
BACKUP_HOST_DIR ?= $(if $(filter dev,$(env)),../backups,../backups/$(env))
BACKUP_PATH := $(if $(filter /%,$(BACKUP_HOST_DIR)),$(BACKUP_HOST_DIR),infra/$(BACKUP_HOST_DIR))
COMPOSE_FILE_LIST := infra/docker-compose.yml infra/docker-compose.$(env).yml \
	$(if $(filter prod,$(env)),infra/docker-compose.tls.yml) $(subst ",,$(COMPOSE_EXTRA_FILES))
COMPOSE := docker compose -p $(COMPOSE_PROJECT_NAME) $(foreach f,$(COMPOSE_FILE_LIST),-f $(f)) --env-file $(ENV_FILE)
BACKEND := cd backend && uv run

.PHONY: help up down logs dev dev-db dev-backend dev-miniapp dev-admin install \
        migrate migration seed seed-up bgg-catalog gstone-catalog api test test-backend test-frontend lint lint-backend \
        lint-frontend lint-i18n lint-docs verify weapp backup restore-drill reset smoke compose env-check dev-remote check-nginx check-restore

help: ## 列出全部命令
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

install: ## 安装后端和前端依赖
	cd backend && uv sync
	pnpm install

env-check:
	@test -f $(ENV_FILE) || (echo "缺少 $(ENV_FILE)：dev 用 cp .env.example .env，test / prod 用 cp infra/env/$(env).env.example $(ENV_FILE)" && exit 1)

up: env-check ## 启动完整环境（含自动备份）；env=test / prod 用于服务器，默认 dev 入口 http://localhost:8080
	@mkdir -p $(BACKUP_PATH) && chmod 750 $(BACKUP_PATH)
	BACKUP_UID=$${BACKUP_UID:-$$(id -u)} BACKUP_GID=$${BACKUP_GID:-$$(id -g)} $(COMPOSE) --profile backup up -d --build

down: ## 停止完整环境（数据保留）
	$(COMPOSE) --profile backup down

compose: env-check ## 对当前环境执行任意 Compose 子命令：make compose env=test args="ps"
	$(COMPOSE) --profile backup $(args)

logs: ## 查看完整环境的日志
	$(COMPOSE) logs -f --tail=100

dev-db: ## 只启动数据库容器（本机开发用）
	$(COMPOSE) up -d db

dev: dev-db ## 本机开发模式：数据库在容器里，后端和前端热更新
	$(MAKE) migrate
	$(MAKE) -j3 dev-backend dev-miniapp dev-admin

dev-remote: ## 本机只跑两个前端，接口接到 test 环境（.env 里设 DEV_API_TARGET、DEV_API_SITE_PASSWORD）
	@test -n "$(DEV_API_TARGET)" || (echo "先在 .env 里设 DEV_API_TARGET（test 环境地址）和 DEV_API_SITE_PASSWORD（test 的站点密码）" && exit 1)
	$(MAKE) -j2 dev-miniapp dev-admin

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

api: ## 重新生成 packages/api-client 和字典默认值（packages/labels）
	$(BACKEND) python -m app.openapi_export ../packages/api-client/openapi.json
	pnpm --filter @boardgame/api-client generate
	$(BACKEND) python -m app.dict_export ../packages/labels/src/defaults.gen.ts

test: test-backend test-frontend ## 运行全部测试

test-backend:
	$(BACKEND) pytest

test-frontend:
	pnpm -r --if-present run test

lint: lint-backend lint-frontend lint-i18n lint-docs ## 运行全部检查（代码风格、模块边界、前端规则、多语言、文档链接与验收追溯）

lint-docs: ## 文档相对链接有效；CLAUDE.md、AGENTS.md 不超长；高风险切片有审查记录；每条 MVP 验收场景都有自动化测试（S11）
	python3 scripts/check_links.py
	python3 scripts/check_doc_size.py
	python3 scripts/check_review.py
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

lint-i18n: ## 两端没有未翻译的硬编码中文、每个键都有英文和日文译文（S22，docs/architecture/i18n.md）
	NODE_NO_WARNINGS=1 node scripts/check-i18n.mjs

smoke: ## 对 make up 启动的完整环境跑冒烟测试（首次需 pnpm --filter @boardgame/smoke install-browser；HTTPS 用 SMOKE_BASE_URL；自动带上 .env 的站点密码）
	BASE_URL=$${SMOKE_BASE_URL:-http://localhost:$(WEB_PORT)} \
	SMOKE_SITE_USER=$${SMOKE_SITE_USER:-$(SITE_USER)} SMOKE_SITE_PASSWORD=$${SMOKE_SITE_PASSWORD:-$(SITE_PASSWORD)} \
	pnpm --filter @boardgame/smoke smoke

check-nginx: ## 用真实 Nginx 容器检查站点配置：来源地址、限流、压缩、安全头、站点密码、HTTPS
	./scripts/check-nginx.sh

weapp: ## 把小程序编译成微信小程序产物（用于自检）
	pnpm --filter miniapp build:weapp

backup: ## 备份数据库到 backups/
	./scripts/backup.sh

check-restore: ## 恢复核验自检：在临时库里做出各种坏的恢复结果，确认恢复演练都能查出来
	./scripts/check-restore.sh

restore-drill: ## 恢复演练：最新备份恢复到临时库，按备份时的清单核对，不碰正在用的库
	./scripts/restore-drill.sh

reset: ## 清空本地数据库，重新迁移并导入种子数据
	$(BACKEND) python -m app.dbtools reset
	$(MAKE) migrate
	$(MAKE) seed
