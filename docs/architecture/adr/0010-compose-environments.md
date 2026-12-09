# 0010 Compose 分 dev / test / prod 三套环境，分支自动部署

- 状态：已采纳（用户 2026-12-09 提出）
- 日期：2026-12-09
- 关联：ADR 0007（Docker Compose 部署）、PLT-04、[deployment.md](../../handover/deployment.md)

## 背景
原来只有一套 Compose：基础文件给本机用，服务器在 `.env` 里用 `COMPOSE_FILES` 叠加 `server.yml`（HTTPS）或 `http.yml`（只 HTTP）。验收和正式环境靠改同一个 `.env` 区分，项目名、数据卷、备份目录都相同，不能在一台服务器上同时跑，也没有按分支发布的约定。

## 决定
- **三套环境，一个基础文件 + 每个环境一个叠加文件**：`infra/docker-compose.yml` 放公共部分；`docker-compose.dev.yml`（数据库映射 127.0.0.1:5433、建测试库、Web 8080、重启策略可配，本机和服务器上的开发环境共用）、`docker-compose.test.yml`（站点密码必填、自动重启、Web 8090）、`docker-compose.prod.yml`（`APP_ENV` 固定 `prod`、清空站点密码、自动重启）。HTTPS 单独放在 `docker-compose.tls.yml`：prod 总是带上，test 有域名时用 `COMPOSE_EXTRA_FILES` 加上。端口只在环境文件里声明。
- **一个环境一个配置文件**：dev 读 `.env`，test 读 `.env.test`，prod 读 `.env.prod`；样例在 `.env.example` 和 `infra/env/{test,prod}.env.example`。
- **环境互相隔离**：Compose 项目名 `boardgame` / `boardgame-test` / `boardgame-prod`（数据卷、网络、容器分开），备份目录 `backups/`、`backups/test/`、`backups/prod/`。同一台服务器可以同时跑三套。
- **统一入口**：`make <命令> env=dev|test|prod`（默认 dev）；脚本用 `BG_ENV`，规则写在 `scripts/compose.sh`，与 Makefile 一致。`COMPOSE_FILES` 废弃，配置里还有它时直接报错。
- **分支与环境**（用户 2026-12-09 定）：推送后 CI 全部通过，`dev` 分支自动部署到 test 环境，`release` 分支部署到 prod 环境；`main` 只跑检查。没有专用的 test 分支：dev 分支就是开发分支，推上去即部署到 test 环境测试；本机开发时前端可以直接把接口接到 test 环境（`make dev-remote`，`DEV_API_TARGET`），服务器上的 dev 环境只在需要时手工部署。部署方式是 CI 把这次提交的代码 rsync 到服务器的部署目录（保留环境文件、备份、证书），再 `make up env=<环境>`；服务器不需要仓库访问权限。部署目标写在 GitHub Environments（`test`、`prod`）的变量和密钥里，没配置时跳过。

## 理由
- test 的后端仍用 `APP_ENV=dev`：`APP_ENV=test` 是给 pytest 的，会跳过内置管理员，并且验收要用模拟登录。
- prod 的 `APP_ENV` 写死在叠加文件里，避免配置文件写错导致正式环境以 dev 模式运行（开放模拟扫码、开发接口）。
- 项目名分开是数据隔离的关键：同名项目会共用数据卷。
- rsync 推送比服务器 `git pull` 少一份凭据，也保证部署的正是 CI 测过的那次提交。

## 代价与影响
- 已有的单环境服务器迁移一次（deployment.md §9）：原来那套改作 dev 环境（项目名本来就是 `boardgame`，数据卷和备份目录不变），只需删掉 `COMPOSE_FILES`、加 `RESTART_POLICY=unless-stopped`；test、prod 另建目录新部署。
- prod 在正式适配器完成前起不来（启动检查拒绝 mock），release 分支在那之前不要配置 prod 部署目标。
- 自动部署依赖 GitHub Actions 能 SSH 到服务器；prod 环境建议在 GitHub 上加人工审批。
