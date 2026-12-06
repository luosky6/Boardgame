# S11 交接包 — 任务（tasks）

> 更新：2026-12-07 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成
- 阻塞：无

## 任务清单

- [x] T01 Nginx 路由拆分与 HTTPS 入口；服务器叠加 Compose；补传适配器配置；`COMPOSE_FILES` 与脚本 —— 完成标准：S11-AC-01 本机验证 · 关联 M4
- [x] T02 追溯脚本、链接检查、`make verify`、CI —— 完成标准：S11-AC-02~04 · 关联 M5
- [x] T03 交接文档：deployment、testing（含追溯表）、manual-tests、miniapp-migration、operations、handover README —— 完成标准：链接检查通过 · 关联 M2、M6
- [x] T04 根目录 CONTRIBUTING、CHANGELOG、README —— 完成标准：链接检查通过 · 关联 M6
- [x] T05 按文档从干净克隆演练部署（HTTPS），冒烟、恢复演练 —— 完成标准：S11-AC-05 · 关联 M4、M5
- [x] T06 SPEC、open-questions 登记；推送 —— 完成标准：CI 全绿

## 计划外改动

- 切片规格补标注：S5a-AC-01 覆盖 AC-25；S5b-AC-04、S10a-AC-04/05 覆盖 AC-26（原来漏标，追溯脚本发现）。
- S3-AC-07（店员不能退役）在已有测试里补上退役 403 的断言。
- 新增 `make seed-up`（向 `make up` 的容器环境导入种子），部署手册和 README 不用再写长的 Compose 命令。

## 演练记录（S11-AC-05，2026-12-07）

从本地仓库干净克隆，按 deployment.md 配 `.env`（随机 `APP_SECRET` 和数据库密码、`COMPOSE_FILES` 叠加服务器配置、自签证书、80 / 443），`make up`、`make seed-up`：

- `https://localhost/health` 正常；`http://` 返回 301 到 `https://`；数据库容器没有宿主机端口；后端收到全部适配器配置；自动备份已写出。
- `SMOKE_BASE_URL=https://localhost SMOKE_IGNORE_HTTPS_ERRORS=1 make smoke`：24 条全部通过。
- `make restore-drill`：84 张表核验通过。
- 本机 `make verify`：全部通过（后端 318 个测试）。
- 发现并补上：执行 `make` 的用户需要 docker 权限（deployment.md §2）。
