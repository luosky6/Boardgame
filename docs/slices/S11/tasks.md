# S11 交接包 — 任务（tasks）

> 更新：2026-12-07 · 规格：[spec.md](spec.md) · 方案：[plan.md](plan.md)

## 当前状态
- 状态：已完成（含 v2、v3 补充）
- 阻塞：无

## 任务清单

- [x] T01 Nginx 路由拆分与 HTTPS 入口；服务器叠加 Compose；补传适配器配置；`COMPOSE_FILES` 与脚本 —— 完成标准：S11-AC-01 本机验证 · 关联 M4
- [x] T02 追溯脚本、链接检查、`make verify`、CI —— 完成标准：S11-AC-02~04 · 关联 M5
- [x] T03 交接文档：deployment、testing（含追溯表）、manual-tests、miniapp-migration、operations、handover README —— 完成标准：链接检查通过 · 关联 M2、M6
- [x] T04 根目录 CONTRIBUTING、CHANGELOG、README —— 完成标准：链接检查通过 · 关联 M6
- [x] T05 按文档从干净克隆演练部署（HTTPS），冒烟、恢复演练 —— 完成标准：S11-AC-05 · 关联 M4、M5
- [x] T06 SPEC、open-questions 登记；推送 —— 完成标准：CI 全绿
- [x] T07 IAM 后台密码账号表与迁移、内置管理员创建、密码登录 / 改密码接口、锁定、重置命令 —— 完成标准：S11-AC-07~09；`make api` · 关联 IAM-06
- [x] T08 后台登录页增加账号密码登录与首次改密码 —— 完成标准：lint、构建通过，页面手工走通
- [x] T09 Nginx 站点密码（启动脚本生成密码文件、例外路径）；冒烟支持站点密码 —— 完成标准：S11-AC-10
- [x] T10 文档（permissions、erd、deployment、operations、manual-tests、open-questions、SPEC）；冒烟；推送 —— 完成标准：CI 全绿
- [x] T11 店长添加账号密码账号、重置密码；员工列表显示账号名 —— 完成标准：S11-AC-11、12；`make api` · 关联 IAM-06
- [x] T12 后台 M-09 添加账号与重置密码 —— 完成标准：lint、构建通过，页面手工走通
- [x] T13 文档（permissions、manual-tests、operations、open-questions、SPEC）；推送 —— 完成标准：CI 全绿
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

## v2 验证记录（2026-12-07）

- 后端 322 个测试通过（新增 `tests/iam/test_admin_password.py`，S11-AC-07~09）。
- 后台登录页"账号密码"手工走通：输错提示 → 初始密码 → 改密码 → 进入后台；`reset-admin-password` 恢复初始密码。
- 完整环境（启用站点密码）冒烟 25 条全部通过（含 S11-AC-10）；不设站点密码时页面、接口照常。
- 计划外：站点密码不能只用 HTTP Basic，因为前端接口的 `Authorization` 头放的是登录令牌，所以改为"页面 Basic + 接口 Cookie"；Nginx 密码文件以冒号分隔，站点密码不能含冒号；本机旧版 Docker 构建器不支持 `COPY --chmod`，改为 `RUN chmod`。

## v3 验证记录（2026-12-07）

- 后端 IAM 测试新增 S11-AC-11、12；M-09"添加账号"手工走通（账号名自动转小写、新账号首次登录要求改密码）。
- 计划外：内置管理员改为"没有账号 `admin` 时创建"（原来是"没有任何账号密码账号时"，店长先建了别的账号会导致不建 `admin`）；重置密码时让该账号已有的后台登录失效。
