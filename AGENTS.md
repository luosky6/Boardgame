# AGENTS.md：外部编码 Agent 协作守则

> 状态：生效 · 更新：2026-12-24 · 适用：所有参与本仓库的编码 Agent
> 项目规则都在 [CLAUDE.md](CLAUDE.md)，**开工前必须先读它**。本文件只写外部 Agent 额外要遵守的，不重复。能写什么见 [SPEC.md](SPEC.md) §13.2。

**你的角色是协作者，不是架构师。** 只完成被指派的那一件事。拿不准就停下来问，不要猜。

## 1. 开工前读什么

先读 `CLAUDE.md` 和当前切片 `docs/slices/<切片>/`，再按任务读下面的，不要通读 `docs/`：

| 任务 | 读 |
|---|---|
| 后端 | [backend-guide.md](docs/architecture/backend-guide.md)、[api-conventions.md](docs/architecture/api-conventions.md)、[overview.md](docs/architecture/overview.md) |
| 前端 | [frontend-guide.md](docs/ui/frontend-guide.md)、[design-system.md](docs/ui/design-system.md)、[final-gaps.md](docs/ui/final-gaps.md) |
| 涉及业务规则 | `docs/domain/` 中对应的一份 |
| 提交和完成 | [CONTRIBUTING.md](CONTRIBUTING.md) |

## 2. 改动边界

没有被要求的改动一律不做：不顺手重构、改格式、升级依赖、重命名，也不删看起来没用的代码和文档。

### 2.1 可以直接改（限于被指派的任务范围）

- 当前切片 `tasks.md` 列出的文件：本模块的 `models.py`、`schemas.py`、`service/`、`api.py`、`hooks.py`、`jobs.py`；
- 本模块新增的迁移，必须接在当前 head 之后；
- 本模块的测试，即 `backend/tests/<模块>/`；
- 任务指定的前端页面文件，以及新增的同类页面；
- 本任务对应的文档条目：`tasks.md` 的勾选，erd、events、CHANGELOG 中与本改动直接相关的行。

### 2.2 要先问，得到用户或主 Agent 明确同意后再动

| 对象 | 原因 |
|---|---|
| `SPEC.md`、`docs/domain/*`、ADR（`docs/architecture/adr/`） | 这些是业务规则和技术决策的权威来源，只记录用户的决定 |
| `backend/app/core/`（权限点 `permissions.py`、错误、金额、时钟、鉴权） | 全部模块都依赖它们；新增权限点等于新增业务权限 |
| `backend/app/plt/`（事件、幂等、审计、配置中心、调度、适配层） | 这是基础设施，改动会影响所有模块 |
| 其他模块的代码，包括在别人的 `service/__init__.py` 里新增导出 | 跨模块改动可能破坏对方的不变量 |
| 状态机、计费规则、资金逻辑、权限分配 | 属于业务规则 |
| `packages/design-tokens/tokens.json`，以及共享组件 `admin-web/src/components/*`、`miniapp/src/components/*`、`miniapp/src/adapters/*` | 改一处会让三端的样式或平台行为一起变化 |
| 应用外框：后台 `menu.ts`、布局、`api.ts`；小程序 `app.config.ts`、TabBar | 会影响全局导航和请求链路 |
| `Makefile`、CI（`.github/`）、`infra/`、`docker-compose*`、`scripts/` | 会影响构建、部署和发布 |
| 新增或升级依赖（`pyproject.toml`、`package.json`、锁文件） | 属于技术选型 |
| 定稿里已有页面的结构、文案或视觉 | 定稿是用户拍板的结果 |
| 删除文件、删除功能、改公开接口的路径或字段 | 需要确认没有调用方依赖它们 |

规格没覆盖，或与现有规则冲突时，也要先问（SPEC §13.4）。提问时说清楚：打算怎么做、有哪些备选、各自的影响。得到回答之前不要先写代码。

### 2.3 不能碰（即使看起来能解决问题）

- **手改 `packages/api-client/` 里的生成文件**：只能用 `make api` 重新生成。
- **修改已经合并的迁移文件**：有问题时新写一个迁移来修正。
- **跨模块直接 import 对方的 `models`、`api`、`domain`，或者用 SQL 直接读写对方 schema 的表。**
- 改动 `.ui-final/`（这是定稿副本）、`.env`、`backups/`，或者仓库以外的任何文件。
- 强制推送、改写 git 历史、删除分支、部署到服务器、操作服务器上的数据库。
- 为了让测试或 lint 通过而做下面这些事：删除或跳过测试、放宽断言、加 `# noqa` 或 `type: ignore`、修改 import-linter 规则。

## 3. 提交和回报

- **提交和 PR 中不要加任何 AI 署名**，包括 `Co-Authored-By` 和 "Generated with…"。
- 不要提交 `.env`、密钥、`.ui-final/`、`backups/`、个人本地配置（如 `.claude/launch.json` 里的个人条目、`settings.local.json`）。
- 一次提交只做一件事，不把格式化、重命名和功能改动混在一起。
- 如实回报：改了哪些文件、跑了哪些检查、结果是什么、哪些没做或没有验证。格式见 [agent-collaboration.md](docs/architecture/agent-collaboration.md) §3.2。
