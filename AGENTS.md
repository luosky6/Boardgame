# AGENTS.md：外部编码 Agent 协作守则

> 状态：生效 · 更新：2026-12-08 · 适用：所有参与本仓库的编码 Agent（Claude、Codex、Cursor、Copilot 等）和人
> 本文件只做汇总和入口，**每条规则的权威出处是后面链接的文档**；两者不一致时，以链接文档为准，并请修正本文件。

本项目是一家桌游店的运营系统，MVP 已经交付，并且部署在服务器上运行。规格、架构、UI 定稿都已冻结。
**你的任务是在既有约定里做事，而不是重新设计。** 拿不准就停下来问，不要猜。

---

## 0. 最重要的十条（违反任何一条，改动都会被退回）

1. **没有被要求的改动一律不做。** 不顺手重构、不改格式、不升级依赖、不重命名、不"优化"别人的代码，也不删除看起来没用的代码和文档。
2. **业务规则不自己定。** 规格没写、或者与规格冲突时，先停下来问用户。带 ？ 或 ◐ 标记的规则只能做成可配置的占位，默认值登记到 [open-questions.md](docs/quality/open-questions.md)。
3. **模块只读写自己的表。** 跨模块只能调用对方 `service/` 的公开接口，或订阅对方的事件。import-linter 会检查。
4. **计费、金额、资源状态只在后端计算。** 前端只展示和提交，不做任何计算。
5. **金额一律用整数"分"**，字段名以 `_fen` 结尾，禁止浮点。时间存 UTC，展示用 `Asia/Shanghai`。
6. **资金流水只追加。** 修正只能冲正，不能删除或修改历史。
7. **前端 API 类型只用 OpenAPI 生成的**（`make api` → `packages/api-client`），不手写，也不手改生成文件。
8. **数据库只通过版本化迁移修改**（Alembic），不手动改表，也不改已发布的迁移。
9. **界面以 UI 定稿为准**，不自创视觉。额外增加的内容必须看起来像定稿里本来就有的（见 §5）。
10. **密钥、个人资料不进仓库、日志、埋点、错误信息。** 不打印 `.env`。

---

## 1. 开工前按顺序阅读（只读当前任务需要的部分）

| 顺序 | 文档 | 作用 |
|---|---|---|
| 1 | [SPEC.md](SPEC.md) | 目标、范围、需求 ID、路线表；§2.3 列出了**不做的事** |
| 2 | [docs/domain/glossary.md](docs/domain/glossary.md) | 术语表。代码命名和界面文字都以它为准 |
| 3 | `docs/slices/<切片>/spec.md`、`plan.md`、`tasks.md` | 当前切片的规格、方案和任务 |
| 4 | [docs/architecture/overview.md](docs/architecture/overview.md)、[modules.md](docs/architecture/modules.md) | 模块边界和依赖方向 |
| 5 | [docs/architecture/api-conventions.md](docs/architecture/api-conventions.md) | 接口约定（路径、字段、错误、幂等、鉴权、分页） |
| 6 | [docs/ui/design-system.md](docs/ui/design-system.md)、[docs/ui/final-gaps.md](docs/ui/final-gaps.md) | 设计规范，以及与定稿的已知差异和用户决定 |
| 7 | [CLAUDE.md](CLAUDE.md)、[CONTRIBUTING.md](CONTRIBUTING.md) | 工作流程、硬性规则、完成定义 |

业务规则的细节在 `docs/domain/`：
- [core-flow.md](docs/domain/core-flow.md)（营业主流程）
- [state-machines.md](docs/domain/state-machines.md)
- [billing-rules.md](docs/domain/billing-rules.md)
- [membership-rules.md](docs/domain/membership-rules.md)
- [permissions.md](docs/domain/permissions.md)
- [privacy.md](docs/domain/privacy.md)
- [assets.md](docs/domain/assets.md)
- [operations-rules.md](docs/domain/operations-rules.md)

**不要一次性通读整个 `docs/`。**

---

## 2. 工作流程

- **切片制**：每项工作都属于 SPEC 路线表里的一个切片。规格（spec）冻结之前不写实现；方案（plan）审核之前不大规模写代码。
- **严格按 `tasks.md` 的顺序执行。** 每完成一项就勾选；计划外的改动记录在"计划外改动"一节。
- **规则变化要落到文档**：
  - 业务规则变化：写进 `docs/domain/`，并在 SPEC §14 变更记录里登记（需要用户确认）。
  - 技术选型变化：写 ADR（模板在 `docs/templates/adr.md`，目录 `docs/architecture/adr/`）。
  - 表结构变化：更新 [erd.md](docs/architecture/erd.md)；事件变化：更新 [events.md](docs/architecture/events.md)。
- **用户已经拍板的事项不要重新讨论**，包括：
  - 不做等位取号、排班考勤，不做面向顾客的 AI；
  - 只有店员能开台和结账；
  - SPEC §2.3 列出的全部边界。
- **多 Agent 协作**：任务单、回执格式、验收证据见 [agent-collaboration.md](docs/architecture/agent-collaboration.md)。各类角色的职责见 `.claude/agents/*.md`，同样适用于其他 Agent。

---

## 3. 后端规范（FastAPI 模块化单体）

### 3.1 结构与边界

- 模块在 `backend/app/<模块>/`，共 11 个：`plt iam str gam ses mbr txn rsv ops dat iot`。每个模块使用自己的 PostgreSQL schema。
- 模块内部的分层：
  - `models.py`：表；
  - `schemas.py`：Pydantic v2 模型；
  - `service/`：**唯一的对外接口**，在 `service/__init__.py` 的 `__all__` 中导出；
  - `api.py`：路由；
  - `domain`：纯规则。
- 依赖方向见 [overview.md](docs/architecture/overview.md) §3，不能反向依赖。IoT 只能通过 GAM 的在桌登记接口影响业务。
- 模块之间的解耦靠领域事件：在事务内写入 outbox，由订阅者处理。新事件要登记到 [events.md](docs/architecture/events.md)。
- 外部能力（登录、支付、扫码/NFC、推送、对账、RFID）全部通过适配层调用，并且必须有模拟实现。

### 3.2 写操作

- 核心写操作必须放在事务里（`UnitOfWork`），并保证幂等：
  - 所有写接口都要求 `Idempotency-Key` 请求头；
  - 用 `idempotency.respond(...)` 包住业务逻辑，写法参照 `backend/app/str/api.py`；
  - 签发令牌的接口是例外，见接口约定 §4。
- 活跃状态的唯一性用数据库约束保证（部分唯一索引），并发场景要加行锁。
- 敏感操作调用 `audit.record(...)` 写审计日志。审计内容里不放个人资料，也不放大块二进制数据。
- 需要原因的权限点，请求体要带 `reason` 字段（1~200 字）。
- 权限检查用 `require_permission("<模块>.<资源>.<动作>")`；权限点的定义见 [permissions.md](docs/domain/permissions.md)。

### 3.3 接口约定

- 路径格式为 `/api/v1/<模块>/…`，字段名用 snake_case，ID 用 UUIDv7，业务编号单独设字段。
- 枚举值用大写下划线，与状态机文档一致。
- 错误统一为 `{code, message, request_id, details}` 结构，`code` 的格式是 `<模块>_<原因>`：
  - 业务规则不允许用 `AppError`（400）；
  - 资源不存在用 `NotFound`（404）；
  - 状态或并发冲突用 `Conflict`（409）。
  - 前端只按 `code` 分支处理，不解析 `message`。
- 列表分页：小列表一次返回全部；长列表用 `limit` + `before_id` 游标分页。
- **改了接口必须执行 `make api`，并把生成的 `packages/api-client` 一起提交。** CI 会检查生成结果是否最新。

### 3.4 迁移

- 用 `make migration module=<模块> name=<说明>` 生成迁移，生成后必须人工审查。
- 迁移按编号链式排列（`revision` / `down_revision`）。新迁移接在当前 head 后面，不能分叉，也不能修改已有的迁移。
- 每个迁移都必须能升也能降。

### 3.5 测试

- 测试放在 `backend/tests/<模块>/`，用 pytest。复用各模块的 `helpers.py`，例如 `tests/plt/helpers.py` 的 `client()`、`tests/iam/helpers.py` 的 `make_staff()`。
- 每个验收用例都要有自动化测试，测试的说明文字里写上用例编号（如 `（S4-AC-03）`），由 `scripts/ac_trace.py` 做覆盖追溯。
- 代码风格用 ruff（`ruff check`、`ruff format`），行宽和导入顺序以配置为准。

---

## 4. 前端规范

### 4.1 通用

- 前端只展示和提交请求。金额由后端返回整数分，前端只负责格式化成"¥12.50"；时长显示为"2 小时 15 分"。
- 实时计时由前端按服务端给的开始时间本地走秒，**预估费用定期向服务端请求**，不在前端计算。
- 状态名、颜色、界面文字一律以[术语表](docs/domain/glossary.md)和[状态机](docs/domain/state-machines.md)为准，不自己发明。
- 每个页面都要处理这些状态：加载中、空状态、出错（可重试）、无权限、离线。
- 写操作要防止重复提交，并带幂等键。后台的 `api.ts` 会自动加幂等键。
- 没有权限的操作，按钮直接不显示，而不是点了之后报错。
- 危险操作（移除玩家、解绑、改开始时间、转欠款、打折、免单、退款）要弹出二次确认，并且必须填写原因。
- **不要对整个文件运行 prettier 或其他格式化工具**，那会改动大量无关代码。项目风格是：
  - 不加分号；
  - 单引号，JSX 属性也用单引号；
  - 不加尾逗号；
  - 行宽约 120~180。
  - 修改时照着所在文件的现有风格写。

### 4.2 微信小程序（`apps/miniapp`，Taro + React + TS，MVP 以 H5 运行）

- 顾客和店员共用一个小程序，按分包组织：
  - 顾客页面在 `src/customer/`；
  - 店员页面在 `src/staff/`；
  - 平台能力**只在** `src/adapters/`，有 mock 和 weapp 两套实现。
- **页面里禁止直接调用 `wx.*` 或任何平台 API**，ESLint 会检查。
- **碰 NFC 或扫码只用来打开页面**，不能直接触发入桌、付费或结账。
- 组件库是 NutUI React Taro，使用 TDesign 主题变量。新增非标签页要在 `index.config.ts` 里设置 `navigationStyle: 'default'`。
- 内联 `style` 不经过 px 换算，所以字号和间距写在 scss 里；行内尺寸用 `layout.px()` 换算。
- 通用样式类：`.card`、`.tag--brand/success/warning/danger`、`.seg`、`.sec`、`.note`。图标用 `components/Icon`（颜色跟随文字）。
- 改动要能编译成微信小程序产物（`make weapp`）。

### 4.3 店长后台（`apps/admin-web`，React + Vite + TS + TDesign React）

- 数据请求用 TanStack Query，写操作用 `pages/common.ts` 的 `useWrite`（统一处理成功和失败提示，以及刷新缓存）。
- 外框是 216 宽的深色侧栏加 60 高的白色顶栏，面包屑格式为"首页 / 当前页"。菜单由 `menu.ts` 按权限点过滤。
- **二级、三级界面统一使用 `components/Detail.tsx`**：
  - 组件包括 `Detail`、`DetailHead`、`Section`、`InfoGrid`、`Pill`（色调：green / blue / orange / red / gray / violet）、`Empty`；
  - 抽屉加 `className='detail-drawer'`；
  - 弹窗统一用全局的 `dialog.css`。
  - 新的详情页和抽屉照着现有页面（如 `pages/games/Titles.tsx`、`pages/finance/OrderDrawer.tsx`）写，不要另起一套样式。
- 覆盖 TDesign 样式时，`className` 加在组件的根元素上，要用复合选择器（`.x.t-table`），不能用后代选择器。

---

## 5. UI 设计语言（三端统一，"方向 B · 清爽现代"）

- **主题令牌是唯一的取值来源**：[packages/design-tokens/tokens.json](packages/design-tokens/tokens.json)。
  - 页面和组件里禁止写死颜色、圆角、字号、间距、阴影；
  - 换肤只改令牌文件；
  - 令牌名只增不删。
- 基调：
  - 靛蓝主色 `#3F51D8`、浅灰页面底色 `#F4F6FA`、白色卡片、细边框 `#E3E7EE`；
  - 后台侧栏为深色 `#111827`；
  - 卡片圆角 12~16，阴影很轻；
  - 状态色有成功、警告、危险三种，各配浅色底；
  - 桌位状态有专用的五个颜色。
- 三端的风格差异：
  - 顾客端：卡片式、留白多、重要操作用大按钮，底部五格导航，中间是凸起的"会员码"按钮；
  - 店员端：信息密度高、列表为主，常用操作一步可达，兼顾手机和平板；
  - 后台：以表格和表单为主，二级界面用卡片式详情。
- **UI 定稿**：三端的定稿画布由主 Agent 拉取到 `.ui-final/`（不提交到仓库），在 http://localhost:8766/ 预览。
  - 改界面前，先找到定稿里对应的页面，照着它的结构、文案和数值做，不要凭印象。
  - 用户后来另做决定、因而不按定稿实现的地方，都记录在 [final-gaps.md](docs/ui/final-gaps.md)，以那里的记录为准。
- **定稿之外的额外内容必须协调**（用户硬性要求）：
  - 只用定稿里已有的组件和数值，并和同类元素对齐；
  - 判断标准是"看起来像定稿里本来就有"。
- 隐私展示规则：
  - 公开页面（桌位页、首页地图）不显示任何人的信息；
  - 顾客只能看到自己的计时，看不到同桌其他人；
  - 账单只对付款人、玩家本人和有权限的员工显示。

---

## 6. 提交、分支与发布

- **提交信息必须引用需求 ID 或切片编号**，用中文写，例如 `SES-04: 顾客按编号绑定接口`。
- **提交和 PR 中不要加任何 AI 署名**：不加 `Co-Authored-By: Claude…`，也不加 "Generated with…" 之类的字样。仓库的贡献者只能是仓库所有者本人。
- 不要提交这些内容：
  - `.env` 和任何密钥；
  - `.ui-final/`、`backups/`；
  - 个人本地配置，如 `.claude/launch.json` 里的个人条目、`settings.local.json`。
- 以下操作要先得到用户明确同意：强制推送、改写历史、删除分支、部署到服务器、修改服务器数据库。
- 交付前要在本机跑 `make verify`（lint + 全部测试 + API 类型是否最新 + 小程序构建）。涉及页面的改动还要在完整环境里跑 `make smoke`。CI（`.github/workflows/ci.yml`）必须是绿的。

## 7. 完成定义（DoD）

- [ ] 实现符合 spec，验收用例全部有测试覆盖并且通过
- [ ] 迁移可以审查，没有违反模块边界（`make lint` 包括 import-linter 检查）
- [ ] 权限和审计记录正确，日志里没有个人资料
- [ ] 受影响的文档已更新（erd、events、modules、state-machines 等），`tasks.md` 已勾选，SPEC 路线表的状态已更新，CHANGELOG 已记录
- [ ] 没有用 UI 演示代替后端实现，也没有用模拟代替硬件实测

## 8. 文档规则

- 一个事实只写在一处：SPEC 只放摘要和链接，细节写在 `docs/` 的子文档里。
- 子文档开头要写明：状态、更新日期、关联的需求 ID、对应的 SPEC 章节。
- 文件名用英文 kebab-case，正文用中文。文件按需创建，不预先建空文件。
- `make lint` 会检查文档的相对链接和验收用例的追溯，新增文档里的链接必须有效。

## 9. 常用命令

完整列表见 `make help`。

| 命令 | 用途 |
|---|---|
| `make install` / `make dev` | 安装依赖 / 启动本地开发环境（后端 :8000，小程序 H5 :10086/m/，后台 :5173/admin/） |
| `make migrate` / `make seed` / `make reset` | 执行迁移 / 导入种子数据 / 清空重建本地库 |
| `make migration module=<模块> name=<说明>` | 生成迁移（生成后必须人工审查） |
| `make api` | 后端接口改动后重新生成 `packages/api-client` |
| `make lint` / `make test` / `make verify` | 检查 / 全部测试 / 交付前全部检查 |
| `make up` / `make smoke` | 完整环境（:8080）/ 冒烟测试 |

## 10. 遇到这些情况，先停下来问用户

- 需求、规格没有覆盖，或者与现有规则冲突；
- 要改业务规则、状态机、计费和资金逻辑、权限点；
- 要新增依赖、更换技术选型、调整模块边界；
- 要改 UI 定稿里已有的页面结构或视觉，或者要加定稿里没有的元素；
- 要删除文件、改写 git 历史、部署，或者操作生产数据。
