# S11 交接包 — 方案（plan）

> 更新：2026-12-06 · 规格：[spec.md](spec.md)

## 部署配置

- `infra/nginx/app-locations.conf`：现有 `default.conf` 里的全部 `location`；`default.conf`（HTTP）和 `tls.conf`（HTTPS + 80 跳转）只保留 `server` 与 http 级的 `map`、`log_format`。镜像里路由放 `/etc/nginx/snippets/`，`tls.conf` 也放进镜像，由叠加文件挂成 `conf.d/default.conf`。
- `infra/docker-compose.server.yml`：`db.ports: !reset []`、各服务 `restart`、`web` 端口 80/443 与证书目录挂载。
- `COMPOSE_FILES`：Makefile 拼 `-f`；`scripts/compose.sh` 提供公用函数，backup / restore / restore-drill 改用它。

## 检查脚本

- `scripts/ac_trace.py`（已写原型）、`scripts/check_links.py`；`make lint` 增加 `lint-docs`；CI 后端任务里执行。
- `make verify` = `lint` + `test` + `./scripts/check-api-client.sh`（只在工作区干净时有意义，提示）+ `weapp`。

## 文档

- `docs/handover/` 六份：README、deployment、testing、manual-tests、miniapp-migration、operations。
- 根目录 `CONTRIBUTING.md`、`CHANGELOG.md`；README 更新。

## 演练

- 在 scratchpad 里 `git clone` 本仓库（已提交的版本），按 deployment.md 的步骤：复制 `.env`、设 `COMPOSE_FILES`、生成自签证书、`make up`、导入种子数据，`curl` 检查 HTTP 跳转与 HTTPS，`BASE_URL=https://...` 跑冒烟（Playwright 忽略自签证书错误需要开关：冒烟加 `SMOKE_IGNORE_HTTPS_ERRORS`）、恢复演练，然后清理。
- 演练时开发环境的容器要先停（端口冲突），结束后恢复。

## 风险

- `!reset` 需要 Docker Compose 2.24 以上：文档写明版本要求。
- 冒烟对自签证书：只在显式开关时忽略证书错误。
