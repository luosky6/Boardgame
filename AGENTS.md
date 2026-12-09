# AGENTS.md：外部编码 Agent 协作守则

> 状态：生效 · 更新：2026-12-09 · 适用：所有参与本仓库的编码 Agent（Claude、Codex、Cursor、Copilot 等）和人
> 本文件只做汇总和入口，**每条规则的权威出处是后面链接的文档**；两者不一致时，以链接文档为准，并请修正本文件。

本项目是一家桌游店的运营系统。MVP 已经交付，正在服务器上运行。规格、架构、模块边界和 UI 定稿都已冻结。

**你的角色是协作者，不是架构师。** 你的任务是在既有约定里完成被指派的那一件事，而不是重新设计。拿不准的时候，停下来问，不要猜。

---

## 0. 最重要的十条（违反任何一条，改动都会被退回）

1. **没有被要求的改动一律不做。** 不要顺手重构、改格式、升级依赖、重命名，也不要"优化"别人的代码。看起来没用的代码和文档也不要删。
2. **业务规则不自己定。** 规格没写、或者与规格冲突时，先停下来问用户。带 ？ 或 ◐ 标记的规则只能做成可配置的占位，默认值登记到 [open-questions.md](docs/quality/open-questions.md)。
3. **模块只读写自己的表。** 跨模块只能调用对方 `service/` 的公开接口，或者订阅对方的事件。import-linter 会检查。
4. **计费、金额、资源状态只在后端计算。** 前端只负责展示和提交，不做任何计算。
5. **金额一律用整数"分"表示**，字段名以 `_fen` 结尾，禁止使用浮点数。时间存 UTC，展示时用 `Asia/Shanghai`。
6. **资金和积分流水只追加。** 修正只能冲正，不能删除或修改历史记录。
7. **前端 API 类型只用 OpenAPI 生成的版本**（`make api` 生成到 `packages/api-client`）。不要手写类型，也不要手改生成文件。
8. **数据库只通过版本化迁移修改**（Alembic）。不要手动改表，也不要改已发布的迁移。
9. **界面以 UI 定稿为准，不自创视觉。** 定稿之外新增的内容，必须看起来像定稿里本来就有的（见 §6）。
10. **密钥和个人资料不进仓库、日志、埋点或错误信息。** 不要打印 `.env`。

---

## 1. 改动边界：哪些能改、哪些要先问、哪些不能碰

一项改动只要落在后两级，就**必须先停下来，得到用户（或派你来的主 Agent）的明确同意**。不能因为"顺便"、"更合理"或"改动很小"就跳过这一步。

### 1.1 可以直接改（限于被指派的任务范围）

- 当前切片 `tasks.md` 列出的文件：本模块的 `models.py`、`schemas.py`、`service/`、`api.py`、`hooks.py`、`jobs.py`；
- 本模块新增的迁移，必须接在当前 head 之后；
- 本模块的测试，即 `backend/tests/<模块>/`；
- 任务指定的前端页面文件，以及新增的同类页面；
- 本任务对应的文档条目：`tasks.md` 的勾选，erd、events、CHANGELOG 中与本改动直接相关的行。

### 1.2 要先问（说明理由，等用户确认后再动）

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

### 1.3 不能碰（即使看起来能解决问题）

- **手改 `packages/api-client/` 里的生成文件**：只能用 `make api` 重新生成。
- **修改已经合并的迁移文件**：有问题时新写一个迁移来修正。
- **跨模块直接 import 对方的 `models`、`api`、`domain`，或者用 SQL 直接读写对方 schema 的表。**
- 改动 `.ui-final/`（这是定稿副本）、`.env`、`backups/`，或者仓库以外的任何文件。
- 强制推送、改写 git 历史、删除分支、部署到服务器、操作服务器上的数据库。
- 为了让测试或 lint 通过而做下面这些事：删除或跳过测试、放宽断言、加 `# noqa` 或 `type: ignore`、修改 import-linter 规则。

---

## 2. 开工前按顺序阅读（只读当前任务需要的部分）

| 顺序 | 文档 | 作用 |
|---|---|---|
| 1 | [SPEC.md](SPEC.md) | 目标、范围、需求 ID、路线表；§2.3 列出了**不做的事** |
| 2 | [docs/domain/glossary.md](docs/domain/glossary.md) | 术语表。代码命名和界面文字都以它为准 |
| 3 | `docs/slices/<切片>/spec.md`、`plan.md`、`tasks.md` | 当前切片的规格、方案和任务 |
| 4 | [docs/architecture/overview.md](docs/architecture/overview.md)、[modules.md](docs/architecture/modules.md) | 模块边界和依赖方向 |
| 5 | [docs/architecture/api-conventions.md](docs/architecture/api-conventions.md) | 接口约定：路径、字段、错误、幂等、鉴权、分页 |
| 6 | [docs/ui/design-system.md](docs/ui/design-system.md)、[docs/ui/final-gaps.md](docs/ui/final-gaps.md) | 设计规范，以及与定稿的已知差异和用户的决定 |
| 7 | [CLAUDE.md](CLAUDE.md)、[CONTRIBUTING.md](CONTRIBUTING.md) | 工作流程、硬性规则、完成定义 |

业务规则的细节在 `docs/domain/` 下：
- [core-flow.md](docs/domain/core-flow.md)：营业主流程
- [state-machines.md](docs/domain/state-machines.md)
- [billing-rules.md](docs/domain/billing-rules.md)
- [membership-rules.md](docs/domain/membership-rules.md)
- [permissions.md](docs/domain/permissions.md)
- [privacy.md](docs/domain/privacy.md)
- [assets.md](docs/domain/assets.md)
- [operations-rules.md](docs/domain/operations-rules.md)

**不要一次性通读整个 `docs/`。**

---

## 3. 架构与设计逻辑（先理解"为什么"，再动手）

### 3.1 系统形态

- **三个终端**：
  - 微信小程序，顾客和店员共用，按分包组织；
  - 店长 Web 后台。
- **后端**：一个后端进程，是 FastAPI 模块化单体，使用一个 PostgreSQL。
- **IoT**：独立轨道，只能通过 GAM 的在桌登记接口影响业务。
- **权威状态在云端后端**。前端和网关只负责展示、提交和缓存。

### 3.2 每条原则背后的理由

| 原则 | 为什么 | 违反的后果 |
|---|---|---|
| 模块只读写自己的表，跨模块只走 `service` 或事件 | 任何模块都要能拆成独立服务，调用方不需要重写（G8）；每个不变量只由一个模块负责 | 边界一旦被穿透就无法拆分；两个模块同时改一张表，不变量就没有人负责 |
| 后端是唯一权威 | 防篡改；三端看到的数字一致；规则只在一处实现 | 前端算出来的金额和后端对不上，引发对账纠纷 |
| 金额用整数分，时间存 UTC | 浮点数会产生舍入误差；跨时区和营业日的统计需要统一基准 | 出现一分钱的差额；跨午夜的统计算错 |
| 资金和积分流水只追加，修正走冲正 | 财务必须可以审计、可以追溯，余额必须等于流水之和 | 历史被改写后，对账和纠纷都无法还原 |
| 写操作走事务，并带幂等键 | 小程序网络不稳定，会重复提交；支付回调会重放 | 重复扣款、重复发券、重复入桌 |
| 活跃状态的唯一性由数据库约束保证 | 并发时，应用层的检查一定会漏 | 一张桌出现两个会话，同一份桌游被借出两次 |
| 外部能力走适配层，并提供 mock | MVP 以 H5 运行，交接后再换成真实的微信、支付和设备 | 页面里散落着 `wx.*`，迁移时只能整体重写 |
| 碰 NFC 或扫码只打开页面 | 标签编号不是安全凭证，可以被复制 | 远程扫码就能入桌或扣费 |
| 规则采用"策略 + 版本化配置" | 价格和权益会频繁调整；已购的权益要按购买时的版本执行 | 每次调价都要改代码，旧订单被新规则重新计算 |
| 类型来自 OpenAPI 契约 | 前后端的字段只有一个来源，CI 能发现两边漂移 | 手写的类型和后端悄悄不一致 |
| UI 只用令牌，并以定稿为准 | 三端风格统一，换肤只改一个文件 | 每页各一种灰色、各一种圆角，越改越乱 |

### 3.3 模块归属（代码该放在哪里）

依赖方向和对外接口以 [overview.md](docs/architecture/overview.md) §3 和 [modules.md](docs/architecture/modules.md) 为准。

| 模块 | 负责 | 不负责 |
|---|---|---|
| `plt` 平台 | 审计、幂等、事件 outbox、配置中心、调度、通知、适配层 | 任何业务规则 |
| `iam` 身份 | 用户、微信身份、凭证、员工、角色权限、邀请人记录 | 会员权益、积分 |
| `str` 门店 | 门店、桌位、货架、布局、logo | 桌位会话状态 |
| `gam` 资产 | 作品、版本、库存、在桌与归位、租借、维修、评分、采购成本 | 订单金额 |
| `ses` 会话 | 桌位会话、玩家、入桌、换桌、合并与拆分、自动释放 | 价格计算 |
| `mbr` 会员 | 会员产品、权益、储值账本、积分账本、徽章、分群 | 订单与支付 |
| `txn` 交易 | 价格版本、计费、优惠券、订单、支付、退款、欠款、对账 | 储值余额本身 |
| `rsv` 预约 | 预约、拼团 | 开台 |
| `ops` 运营 | 工单、待办、交接班、异常中心、各类登记 | 其他模块的状态 |
| `dat` 数据 | 事件存储、指标、报表、数据质量、外部数据 | 业务写操作 |
| `iot` 设备 | 设备、观测、区域推断、绑定建议 | 直接改资产或订单 |

判断顺序：
1. 先看哪个模块"拥有"要改的那张表，代码就放在那个模块里。
2. 如果需要别的模块的数据，就调用对方 `service` 里已经导出的函数。
3. 对方没有提供需要的函数时，停下来问，不要自己去 import 对方的内部实现。
4. 如果是"某件事发生之后，另一个模块要跟着做点什么"，用事件解决，不要直接调用对方。

### 3.4 现成的基础设施（用这些，不要自己再造）

| 需求 | 用法 | 参考 |
|---|---|---|
| 事务 | `async with UnitOfWork() as s:` | 任意模块的 `api.py` |
| 幂等 | `plt.service.idempotency.respond(...)`，或者模块内已有的 `_idem` 包装 | `backend/app/str/api.py`、`backend/app/mbr/api.py` |
| 审计 | `audit.record(session, actor=, action=, target_type=, target_id=, reason=, before=, after=)` | `mbr/service/points.py` |
| 发布事件 | `events.publish(session, type, payload, entity_refs=, actor=, source_type=)`，并登记到 [events.md](docs/architecture/events.md) | `gam/service/ratings.py` |
| 订阅事件 | 在模块的 `hooks.py` 中使用 `@subscribe("<模块>.<用途>", "EVENT")`；处理函数必须幂等 | `mbr/hooks.py` |
| 定时任务 | 在模块的 `jobs.py` 中使用 `@scheduler.job("<名>", every=timedelta(...))`，由数据库锁防止重复执行 | `mbr/jobs.py` |
| 可配置规则 | `config.get(...)` / `config.publish(...)`（带版本和生效时间） | `mbr/service/points.py` 的 `get_settings` |
| 权限 | `require_permission("<模块>.<资源>.<动作>")`；新增权限点要先问 | [permissions.md](docs/domain/permissions.md) |
| 并发串行 | 行锁，或者 `pg_advisory_xact_lock`（按用户或资源加锁） | `mbr/service/points.py` 的 `_lock` |

---

## 4. 工作流程

- **切片制**：每项工作都属于 SPEC 路线表里的一个切片。规格（spec）冻结之前不写实现；方案（plan）审核之前不大规模写代码。
- **严格按 `tasks.md` 的顺序执行。** 每完成一项就勾选；计划外的改动记录在"计划外改动"一节。
- **规则变化要落到文档：**
  - 业务规则变化：写进 `docs/domain/`，并在 SPEC §14 变更记录里登记。这需要用户确认。
  - 技术选型变化：写 ADR，模板在 `docs/templates/adr.md`，存放在 `docs/architecture/adr/`。
  - 表结构变化：更新 [erd.md](docs/architecture/erd.md)。
  - 事件变化：更新 [events.md](docs/architecture/events.md)。
- **用户已经拍板的事项不要重新讨论**，包括：
  - 不做等位取号，不做排班考勤，不做面向顾客的 AI；
  - 只有店员能开台和结账；
  - SPEC §2.3 列出的全部边界。
- **多 Agent 协作**：任务单、回执格式和验收证据见 [agent-collaboration.md](docs/architecture/agent-collaboration.md)。各角色的职责见 `.claude/agents/*.md`，同样适用于其他 Agent。
  - 回执里要如实写明：改了哪些文件、跑了哪些检查、结果是什么、哪些没做或没有验证。

---

## 5. 后端规范（FastAPI 模块化单体）

### 5.1 结构与边界

- 模块放在 `backend/app/<模块>/` 下，共 11 个：`plt iam str gam ses mbr txn rsv ops dat iot`。每个模块使用自己的 PostgreSQL schema。
- 模块内部的分层：

  | 文件 | 内容 |
  |---|---|
  | `models.py` | 表 |
  | `schemas.py` | Pydantic v2 模型 |
  | `service/` | **唯一的对外接口**，在 `service/__init__.py` 的 `__all__` 中导出 |
  | `api.py` | 路由 |
  | `hooks.py` | 事件订阅 |
  | `jobs.py` | 定时任务 |
  | `domain` | 纯规则 |

- 依赖方向见 [overview.md](docs/architecture/overview.md) §3，不能反向依赖。
- 外部能力（登录、支付、扫码/NFC、推送、对账、RFID）全部通过适配层调用，并且必须有 mock 实现。

### 5.2 写操作

- 核心写操作必须放在事务里，并保证幂等。
  - 所有写接口都要求 `Idempotency-Key` 请求头。签发令牌的接口是例外，见接口约定 §4。
  - 事件订阅者和定时任务用业务唯一键（如 `source_key`）保证幂等，重复执行不能产生第二条记录。
- 活跃状态的唯一性用数据库约束保证（部分唯一索引）。并发场景要加行锁或咨询锁。
- 敏感操作写审计日志。审计里不放个人资料，也不放大块二进制数据。
- 需要原因的操作，请求体要带 `reason` 字段，长度 1~200 字。

### 5.3 接口约定

- 路径格式为 `/api/v1/<模块>/…`。字段名用 snake_case，ID 用 UUIDv7，业务编号另设字段。
- 枚举值用大写下划线，与状态机文档一致。
- 错误统一为 `{code, message, request_id, details}` 结构，`code` 的格式是 `<模块>_<原因>`：
  - 业务规则不允许：`AppError`（400）；
  - 资源不存在：`NotFound`（404）；
  - 状态或并发冲突：`Conflict`（409）。
  - 前端只按 `code` 分支处理，不解析 `message`。
- 列表分页：小列表一次返回全部；长列表用 `limit` + `before_id` 游标分页。
- **改了接口必须执行 `make api`，并把生成的 `packages/api-client` 一起提交。** CI 会检查生成结果是否最新。

### 5.4 迁移

- 用 `make migration module=<模块> name=<说明>` 生成迁移，生成后必须人工审查。
- 迁移按编号链式排列（`revision` / `down_revision`）。新迁移接在当前 head 后面，不能分叉。
- 每个迁移都必须既能升级，也能降级。

### 5.5 测试

- 测试放在 `backend/tests/<模块>/`，用 pytest，并复用各模块的 `helpers.py`。
- 每个验收用例都要有自动化测试。测试的说明文字里写上用例编号，例如 `（S4-AC-03）`，由 `scripts/ac_trace.py` 追溯覆盖情况。
- 代码风格用 ruff（`ruff check`、`ruff format`），只格式化你改过的 Python 文件。

---

## 6. 前端规范与 UI 设计语言

### 6.1 通用

- 前端只展示和提交请求。
  - 金额由后端返回整数分，前端只格式化成"¥12.50"；
  - 时长显示为"2 小时 15 分"；
  - 积分、余额、进度都用后端返回的值，前端不推算。
- 实时计时由前端按服务端给的开始时间在本地走秒；**预估费用要定期向服务端请求**，不在前端计算。
- 状态名、颜色和界面文字一律以[术语表](docs/domain/glossary.md)和[状态机](docs/domain/state-machines.md)为准。
- 每个页面都要处理这些状态：加载中、空状态、出错（可重试）、无权限、离线。
- 写操作要防止重复提交，并带幂等键。
- 没有权限的操作，按钮直接不显示，而不是点了之后报错。
- 危险操作（移除玩家、解绑、改开始时间、转欠款、打折、免单、退款、调整积分）要弹出二次确认，并且必须填写原因。
- **不要对整个文件运行 prettier 或其他格式化工具。** 项目风格是：
  - 不加分号；
  - 单引号，JSX 属性也用单引号；
  - 不加尾逗号；
  - 行宽约 120~180。

  修改时照着所在文件的现有风格写。

### 6.2 UI 定稿：必须遵循（用户硬性要求）

**定稿是用户逐页确认过的最终视觉。** 实现以定稿为准，而不是以你的审美、组件库默认样式或"常见做法"为准。

定稿画布有：
- `FinalCustomer`（顾客端 C-xx）
- `FinalStaff`（店员端 S-xx）
- `FinalAdmin`、`AdminShowcase`（后台 M-xx）
- 若干单页补充稿，如 `AllGames`、`C02Arrivals`、`RatePrompt`

画布由主 Agent 拉取到 `.ui-final/`（不提交到仓库），预览地址是 http://localhost:8766/。**如果你看不到定稿，就向用户或主 Agent 要对应页面的截图，不要凭印象做。**

改任何页面之前，按顺序完成：

1. **找到定稿里对应的页面**，照着它的结构、区块顺序、文案、数值样式和交互做。
2. **查 [final-gaps.md](docs/ui/final-gaps.md)**。用户后来另做决定、因而不按定稿做的地方都记在那里，以那里的记录为准。
3. **定稿里没有的页面或元素**：在定稿和现有代码里找同类页面，复用它的骨架。
   - 设置页照着同类设置页写；
   - 列表页照着同类列表页写；
   - 二级页照着同类二级页写。
4. **只用令牌和现成的组件**，不新增视觉样式（见 6.3）。
5. **自检**：把页面和定稿、同类页面放在一起看（见 6.6）。如果有差异，要么改到一致，要么登记进 final-gaps 并说明原因。

**协调的判断标准**：用户看到这个页面时，应该认不出哪部分是后来加的。

### 6.3 设计令牌与基调（"方向 B · 清爽现代"）

- **主题令牌是唯一的取值来源**：[packages/design-tokens/tokens.json](packages/design-tokens/tokens.json)。
  - 页面和组件里禁止写死颜色、圆角、字号、间距和阴影；
  - 换肤只改令牌文件；
  - 令牌名只增不删，新增令牌要先问。
- 基调：
  - 主色是靛蓝 `#3F51D8`；
  - 页面底色是浅灰 `#F4F6FA`，卡片是白色，边框是细线 `#E3E7EE`；
  - 后台侧栏是深色 `#111827`；
  - 卡片圆角 12~16，阴影很轻；
  - 状态色有成功、警告、危险三种，各配一个浅色底；
  - 桌位状态有专用的五个颜色。
- **不要引入**：
  - 渐变、插画、表情符号图标、新字体、新的阴影层级；
  - 第二种主色，或者用状态色做装饰；
  - 动画效果（组件库自带的除外）。

### 6.4 三端的风格

| 端 | 风格 | 典型写法 |
|---|---|---|
| 顾客端 | 卡片式，留白多，重要操作用大按钮；底部导航有五格，中间是凸起的"会员码"按钮 | `.card` 分块；`.sec` 作分区标题；数字突出、说明文字弱化 |
| 店员端 | 信息密度高，以列表为主，常用操作一步可达，兼顾手机和平板 | 二级页用"返回箭头 + 标题"的页头，没有底栏；列表行带右侧操作 |
| 后台 | 以表格和表单为主，二级界面用卡片式详情 | 规则配置是"左侧分区 + 右侧卡片表单"；列表是"筛选 + 表格 + 弹窗编辑" |

### 6.5 两个前端工程

**微信小程序**（`apps/miniapp`，Taro + React + TS，MVP 以 H5 运行）：
- 顾客页面在 `src/customer/`，店员页面在 `src/staff/`。
- 平台能力**只在** `src/adapters/`，有 mock 和 weapp 两套实现。**页面里禁止直接调用 `wx.*`**，ESLint 会检查。
- **碰 NFC 或扫码只用来打开页面**，不能直接触发入桌、付费或结账。
- 组件库用 NutUI React Taro，套用 TDesign 主题变量。新增的非标签页要在 `index.config.ts` 里设置 `navigationStyle: 'default'`。
- 内联 `style` 不经过 px 换算，所以字号和间距写在 scss 里；行内的尺寸用 `layout.px()` 换算。
- 通用样式类：`.card`、`.tag--brand/success/warning/danger`、`.seg`、`.sec`、`.note`。图标用 `components/Icon`，颜色跟随文字。
- 先复用 `src/components/` 里的现成件，例如 `Sheet`、`Cover`、`RateStars`、`QrCode`、`PlaceholderPage`、`BadgeMedal`。
- 徽章图形只从徽章素材库 `@boardgame/badge-art` 取（奖章用 `medalUri`，小程序用 `components/BadgeMedal`），不在页面里另画、不另写铜银金颜色；新增素材和奖章规则见[设计规范](docs/ui/design-system.md) §1。奖章的光泽版只用于大图，这是唯一允许渐变的地方。
- 改动必须能编译成微信小程序产物（`make weapp`）。

**店长后台**（`apps/admin-web`，React + Vite + TS + TDesign React）：
- 数据请求用 TanStack Query；写操作用 `pages/common.ts` 的 `useWrite`，它统一处理成功和失败的提示，并刷新缓存。
- 外框：
  - 左侧是 216 宽的深色侧栏，顶部是 60 高的白色顶栏；
  - 面包屑格式为"首页 / 当前页"；
  - 菜单由 `menu.ts` 按权限点过滤。
- **二级和三级界面统一用 `components/Detail.tsx`**：
  - 组件有 `Detail`、`DetailHead`、`Section`、`InfoGrid`、`Pill`、`Empty`。`Pill` 的色调有 green、blue、orange、red、gray、violet。
  - 抽屉加 `className='detail-drawer'`；弹窗统一用全局的 `dialog.css`。
- 照着现成页面写：
  - 详情抽屉：`pages/games/Titles.tsx`、`pages/finance/OrderDrawer.tsx`；
  - 规则设置：`pages/rules/Rentals.tsx`，并在 `pages/rules/index.tsx` 的 `SECTIONS` 中注册；
  - 列表加弹窗：`pages/rules/Vouchers.tsx`。
- 覆盖 TDesign 样式时，`className` 加在组件的根元素上，用复合选择器（`.x.t-table`），不用后代选择器。

### 6.6 交付前的 UI 自检清单

- [ ] 已找到对应的定稿页或同类页面，区块顺序和文案一致；
- [ ] 没有写死的颜色、字号、间距、圆角、阴影（可以 grep 一下 `#` 和 `px`）；
- [ ] 金额、数量、日期的格式与同类页面一致（如 `¥12.50`、`2 小时 15 分`、`12-08 18:30`）；
- [ ] 状态标签的颜色和文字取自状态机和术语表；
- [ ] 加载、空、出错、无权限的状态都已处理，而且样式与同类页面一致；
- [ ] 没有权限时按钮隐藏；危险操作有二次确认并要求填写原因；
- [ ] 顾客端在 390 宽的屏幕上看过，店员端在手机和平板上都看过，后台在 1440 宽的屏幕上看过；
- [ ] 隐私：
  - 公开页面不显示任何人的信息；
  - 顾客看不到同桌其他人的计时和账单；
  - 邀请码、会员码只在本人页面显示。

---

## 7. 提交、分支与发布

- **提交信息必须引用需求 ID 或切片编号，用中文写**，例如 `SES-04: 顾客按编号绑定接口`。
- **提交和 PR 中不要加任何 AI 署名**：不加 `Co-Authored-By: Claude…`，也不加 "Generated with…" 之类的字样。仓库的贡献者只能是仓库所有者本人。
- 不要提交这些内容：
  - `.env` 和任何密钥；
  - `.ui-final/`、`backups/`；
  - 个人本地配置，例如 `.claude/launch.json` 里的个人条目、`settings.local.json`。
- 一次提交只做一件事。不要把格式化、重命名和功能改动混在同一次提交里。
- 以下操作要先得到用户明确同意：强制推送、改写历史、删除分支、部署到服务器、修改服务器数据库。
- 交付前在本机跑 `make verify`，它包括 lint、全部测试、API 类型是否最新、小程序构建。
  - 涉及页面的改动，还要在完整环境里跑 `make smoke`。
  - CI（`.github/workflows/ci.yml`）必须是绿的。

## 8. 完成定义（DoD）

- [ ] 实现符合 spec，验收用例全部有测试覆盖，并且全部通过
- [ ] 迁移可以审查，没有违反模块边界（`make lint` 包括 import-linter 检查）
- [ ] 权限和审计记录正确，日志里没有个人资料
- [ ] 受影响的文档已更新（erd、events、modules、state-machines 等），`tasks.md` 已勾选，SPEC 路线表的状态已更新，CHANGELOG 已记录
- [ ] 页面通过 §6.6 自检
- [ ] 没有用 UI 演示代替后端实现，也没有用模拟代替硬件实测

## 9. 文档规则

- 一个事实只写在一处：SPEC 只放摘要和链接，细节写在 `docs/` 的子文档里。
- 子文档开头要写明：状态、更新日期、关联的需求 ID、对应的 SPEC 章节。
- 文件名用英文 kebab-case，正文用中文。文件按需创建，不预先建空文件。
- `make lint` 会检查文档的相对链接和验收用例的追溯，新增文档里的链接必须有效。

## 10. 常用命令

完整列表见 `make help`。

| 命令 | 用途 |
|---|---|
| `make install` / `make dev` | 安装依赖 / 启动本地开发环境（后端 :8000，小程序 H5 :10086/m/，后台 :5173/admin/） |
| `make migrate` / `make seed` / `make reset` | 执行迁移 / 导入种子数据 / 清空并重建本地库 |
| `make migration module=<模块> name=<说明>` | 生成迁移（生成后必须人工审查） |
| `make api` | 后端接口改动后，重新生成 `packages/api-client` |
| `make lint` / `make test` / `make verify` | 检查 / 全部测试 / 交付前的全部检查 |
| `make up` / `make smoke` | 启动完整环境（:8080）/ 冒烟测试 |

## 11. 遇到这些情况，先停下来问用户

- 需求或规格没有覆盖，或者与现有规则冲突；
- 改动落在 §1.2 或 §1.3 的范围内；
- 要改业务规则、状态机、计费和资金逻辑、权限点；
- 要新增依赖、更换技术选型、调整模块边界；
- 要改定稿里已有页面的结构或视觉，或者找不到可以参照的定稿页或同类页面；
- 要删除文件、改写 git 历史、部署，或者操作生产数据。

提问时说清楚三件事：你打算怎么做、有哪些备选方案、各自的影响。**在得到回答之前，不要先把代码写了。**
