# S1 工程骨架与管线 — 技术方案（plan）

> 状态：**已审核**（2026-12-05，用户确认） · 更新：2026-12-05
> 对应规格：[spec.md](spec.md)

## 1. 涉及模块

| 模块 | 改动内容 | 对外新增的接口 / 事件 |
|---|---|---|
| core（公共基础层，不是业务模块，不拥有表） | 配置、数据库引擎与工作单元、UUIDv7、`Money`（整数分）、`Clock`、错误模型、JSON 日志与脱敏、门店上下文、鉴权占位依赖 | 供所有模块导入 |
| PLT | outbox、事件分发器、订阅注册、`consumed_event`、幂等、审计、配置版本、调度器、健康检查 | `events.publish`、`events.subscribe`（装饰器）、`audit.record`、`config.get`、`idempotency.run`、`scheduler.job`（装饰器） |

依赖规则（import-linter 合约）：
- `app.core` 不能导入 `app.<任何模块>`。
- `app.<模块A>` 只能导入 `app.<模块B>.service`，以及 `app.core`。
- 每个模块内部分层：`api`（路由）→ `service`（对外公开）→ `domain`（规则）→ `repo`（数据访问）；`domain` 不依赖 FastAPI 和 SQLAlchemy 会话。

## 2. 数据库

- 迁移目录 `backend/migrations/`，Alembic 配置成**多 schema**：每个模块的模型声明自己的 schema，autogenerate 时包含全部 schema。
- 迁移文件命名：`<日期>_<模块>_<说明>.py`，例如 `20261205_plt_init.py`。
- 本切片新增 schema `plt`，以及表 `outbox`、`consumed_event`、`idempotency_record`、`audit_log`、`config_version`。
- `audit_log`、`outbox` 的只追加约束：数据库触发器禁止 UPDATE / DELETE（`outbox` 例外：允许更新 `published_at` 和 `attempts`）。
- 测试使用真实的 PostgreSQL（testcontainers，或 Compose 中的测试库）；每个测试在事务中运行，结束后回滚；并发测试使用独立连接。

## 3. API

| 方法 | 路径 | 调用方 | 权限 | 幂等 | 说明 |
|---|---|---|---|---|---|
| GET | `/health` | 运维、前端空壳 | 公开 | — | 进程存活 |
| GET | `/ready` | 运维 | 公开 | — | 数据库可连接、迁移最新 |
| GET | `/openapi.json`、`/docs` | 开发者 | 仅开发环境 | — | — |
| POST | `/_test/echo` | 测试 | 仅测试环境 | 是 | 验证幂等、事务、事件分发的测试接口；生产环境不注册 |

接口约定（写入 `docs/architecture/api-conventions.md`）：
- 路径前缀 `/api/v1/<模块>/…`。
- 字段 snake_case，金额字段以 `_fen` 结尾，时间是带时区的 ISO 8601 字符串。
- 错误格式 `{code, message, request_id, details}`。
- 写接口必须接受 `Idempotency-Key`。

## 4. 事件

- 只实现机制，不定义业务事件。
- 分发器在事务提交后被唤醒，再加上定时轮询兜底（间隔可配置），按 `occurred_at` 顺序投递。
- 订阅者在自己的事务中处理，并写入 `consumed_event`。
- 失败重试使用退避策略；超过上限后标记为失败，提供手工重放命令。
- 同时预留"DAT 写入 `business_event`"的全局订阅位置（S4 实现）。

## 5. 前端

| 终端 | 内容 | 说明 |
|---|---|---|
| miniapp | Taro + React + TS；`src/adapters/{auth,pay,scan,notify,track}/`，每个目录有 `index.ts`（接口）、`mock.ts`；`weapp.ts` 只留占位并抛出"未实现" | 用环境变量选择实现 |
| miniapp | 顾客分包 `src/customer/`、店员分包 `src/staff/`；占位页按 IA 编号命名（如 `C01Home`） | — |
| miniapp | ESLint 规则：禁止在 `src/adapters/` 以外使用 `wx.` 和 `Taro.` 的平台接口 | 硬性规则 6 |
| admin-web | Vite + React + TS + TDesign；布局、路由、TanStack Query；占位页按 M- 编号 | — |
| api-client | 用 OpenAPI 生成工具产出 TS 类型和请求函数；文件头标注"自动生成，禁止手改" | 硬性规则 8 |
| design-tokens | 一份 JSON 令牌，构建时生成 NutUI 的 CSS 变量和 TDesign 的主题变量 | design-system §1 |

## 6. 适配层

| 能力 | 接口（摘要） | mock 实现 |
|---|---|---|
| 登录 | `login(): {code}` | 弹出演示用户选择，返回模拟 code（S2 接入后端） |
| 支付 | `pay(params): result` | 跳转模拟支付页，由用户选择成功或失败（S5 接入） |
| 扫码 / NFC | `scan(): {type, value}`、`onNfc(cb)` | 输入框手动输入码值，"模拟碰卡"按钮 |
| 通知 | `requestSubscribe(templates)` | 直接返回已授权，打印日志 |
| 埋点 | `track(event, props)` | 批量写入后端（接口在 S9 实现之前先输出到控制台） |

后端的适配器（微信登录、支付回调验签、订阅消息发送）在各自的切片中定义；S1 只定好目录 `backend/app/<模块>/adapters/` 的约定。

## 7. 测试策略

| 验收用例 | 测试方式 |
|---|---|
| S1-AC-01 | CI 中执行 `make up` 后跑一个 Playwright 冒烟测试，打开三个页面 |
| S1-AC-02 | pytest：在空库上执行升级、降级、再升级，并执行 autogenerate 差异检查 |
| S1-AC-03、04、05 | pytest 集成测试，使用真实 PostgreSQL 和多个连接 |
| S1-AC-06、10 | pytest 单元测试 |
| S1-AC-07 | CI 中运行 import-linter 和 ESLint；另外用两个"故意违规"的测试样例，确认规则真的会失败 |
| S1-AC-08 | CI 中执行 `make api`，再用 `git diff --exit-code` 检查 |
| S1-AC-09 | CI 中执行 H5 构建和 weapp 构建 |
| S1-AC-11、12、13 | pytest 加脚本测试 |
| S1-AC-14 | CI 本身 |

## 8. 风险与备选

| 风险 | 备选 |
|---|---|
| Taro 与最新的 React / 构建工具版本不兼容 | 锁定 Taro 官方模板支持的版本组合 |
| NutUI React Taro 主题变量与 TDesign 令牌映射不完整 | 令牌只覆盖颜色、字号、圆角、间距，组件细节在 D6 的换肤阶段再处理 |
| Alembic 多 schema 的 autogenerate 容易漏表 | 在 `env.py` 中显式列出所有 schema，并用 S1-AC-02 的差异检查兜底 |
| 进程内调度器在开发热重载时重复启动 | 依靠 advisory lock 兜底，开发模式下可以通过配置关闭调度器 |
