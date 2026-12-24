# CLAUDE.md — 编码 Agent 工作约定

## 项目一句话

本项目是桌游店的数字化运营系统，由三部分组成：

- 微信小程序（顾客和店员共用，分包）：Taro + React + TS，MVP 以 H5 运行
- 店长 Web 后台：React + Vite + TDesign
- 后端：FastAPI 模块化单体 + PostgreSQL

技术选型和理由见 `docs/architecture/adr/`

进度看 `SPEC.md` §12，范围和不做的事看 §2.3，部署位置和待决定事项看 `docs/handover/main-session.md`。这些内容不写在本文件里。

## 开工前必读（按顺序）

1. `SPEC.md`：了解目标、范围、需求 ID 和路线。
2. `docs/domain/glossary.md`：所有命名都以术语表为准。
3. 当前切片的 `docs/slices/<切片>/spec.md`、`plan.md`、`tasks.md`。
4. spec 中引用的 `docs/domain/` 规则文档，以及 `docs/architecture/overview.md`。

只读当前任务需要的文档，不要一次性读完整个 `docs/`。

## 工作流程

- **spec 未冻结的切片不能开始实现。** plan 未审核前，不能大规模写代码。
- **严格按 `tasks.md` 的顺序执行。** 每完成一项就立即勾选；遇到计划外的改动，记录在"计划外改动"一节。
- **与规格冲突时，先停下来问用户。** 规格没覆盖的细节，以及谁可以自审冻结规格，按 `SPEC.md` §13.4 处理。
- **技术选型的变化要写 ADR**（模板在 `docs/templates/adr.md`）。业务规则的变化要写进 `docs/domain/`，并在 SPEC 的第 14 节登记。
- **提交信息必须引用需求 ID 或切片编号**，例如 `SES-04: 顾客按编号绑定接口`。
- **多 agent 协作**：主 agent 负责协调和验收，按职责派 subagent（`.claude/agents/`），按任务难度选模型。任务单和回执格式、切片流程、验收证据见 `docs/architecture/agent-collaboration.md`。小改动由主 agent 直接做。

## 硬性规则（不得违反）

1. **模块只能读写自己的表。** 跨模块访问只能调用对方的公开 service，或订阅对方的事件（见 `docs/architecture/overview.md` §2）。
2. **计费、资金、资源状态只在后端计算**，前端只负责展示和提交请求。
3. **金额一律用整数"分"表示**，禁止使用浮点数。时间存 UTC，展示时使用 `Asia/Shanghai`。
4. **资金流水只能追加**，修正只能通过冲正，不能删除或修改历史记录。
5. **核心写操作必须放在事务里，并保证幂等。** 活跃状态的唯一性用数据库约束来保证。
6. **外部能力全部通过适配层调用**（登录、支付、扫码/NFC、推送），并提供模拟实现。小程序页面中禁止直接调用 `wx.*`。
7. **碰 NFC 或扫码只用来打开页面**，不能直接触发入桌、付费或结账。
8. **前端的 API 类型由 OpenAPI 生成**，不要手写。
9. **密钥和个人资料不得进入代码仓库、日志或埋点。**
10. **数据库迁移必须版本化**，不允许手动改表。

## 文档规则

- 一个事实只写在一处：SPEC 只放摘要和链接，细节放在 `docs/` 子文档中。
- 子文档开头要写明：状态、更新日期、关联的需求 ID、对应的 SPEC 章节。
- 文件名用英文 kebab-case，正文用中文。
- 文件按需创建，不预先建空文件。
- **本文件和 `AGENTS.md` 只写长期有效的规则和指向**，不写进度、范围、业务规则和一次性的决定；改这两份前先看 `SPEC.md` §13.2 第 8 条。

## 完成定义（DoD）

一个任务或切片，只有满足以下全部条件才算完成：

- [ ] 实现符合 spec，验收用例全部有测试覆盖，并且通过
- [ ] 迁移可以审查，没有违反模块边界
- [ ] 有高风险项（资金、权限、并发、迁移等）的切片经过 `reviewer` 审查，并写了审查记录（`docs/architecture/agent-collaboration.md` §5.1）
- [ ] 权限和审计记录正确，日志里没有个人资料
- [ ] erd、events 等受影响的文档已更新，`tasks.md` 已勾选，SPEC 路线表中的状态已更新
- [ ] 没有用 UI 演示代替后端实现，也没有用模拟代替硬件实测
- [ ] 推送后 CI 全绿；CI 是红的，切片不能标为已完成

## 常用命令

完整列表：`make help`。首次使用见 README「快速启动」。

| 命令 | 用途 |
|---|---|
| `make install` | 安装后端（uv）和前端（pnpm）依赖 |
| `make dev` | 数据库在容器里，后端和两个前端热更新（后端 :8000、小程序 H5 :10086/m/、后台 :5173/admin/） |
| `make up` / `make down` | 用 Docker Compose 启动 / 停止完整环境，入口 http://localhost:8080 |
| `make test` | 全部测试（后端 pytest 用 `TEST_DATABASE_URL` 指向的测试库） |
| `make lint` | ruff、import-linter（模块边界）、ESLint（平台接口）、tsc |
| `make migration module=<模块> name=<说明>` | 生成迁移，生成后必须人工审查 |
| `make migrate` / `make seed` / `make reset` | 迁移 / 导入种子数据 / 清空重建本地库 |
| `make api` | 后端接口改动后（或 `plt/dict_defaults.py` 改动后）重新生成 `packages/api-client` 和字典默认值，并提交生成结果 |
| `make smoke` | 对 `make up` 的环境跑冒烟测试 |
| `make weapp` | 编译微信小程序产物自检 |
| `make check-nginx` | 改了 `infra/nginx` 后，用真实 Nginx 容器检查限流、安全头、站点密码等 |
| `make backup` | 备份数据库到 `backups/`（`make up` 另有每天自动备份） |
| `make restore-drill` | 恢复演练：备份 → 恢复到临时库 → 核验；覆盖正在用的库用 `scripts/restore.sh <文件> --into-live` |

代码位置：后端模块在 `backend/app/<模块>/`（公开接口只放在 `service/`）；小程序页面在 `apps/miniapp/src/{customer,staff}/`，平台能力只在 `apps/miniapp/src/adapters/`；接口约定见 `docs/architecture/api-conventions.md`，后端写法见 `docs/architecture/backend-guide.md`，前端写法见 `docs/ui/frontend-guide.md`。
