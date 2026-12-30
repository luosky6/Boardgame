# 接口约定

> 状态：**已确认**（S1，S2 补充鉴权与令牌，S3 补充盒子标签） · 更新：2026-12-05 · 关联：PLT-03、PLT-04、IAM-06 · SPEC §14 · 来源：[S1 plan §3](../slices/S1/plan.md)

所有后端接口都遵守本约定。新增约定先改这里，再写代码。

## 1. 路径与版本

| 类型 | 路径 | 说明 |
|---|---|---|
| 业务接口 | `/api/v1/<模块>/…` | 模块用小写缩写，如 `/api/v1/ses/…`。破坏性变更才升版本号 |
| 健康检查 | `/health`、`/ready` | 公开；`/ready` 检查数据库连接和迁移是否最新 |
| 接口文档 | `/docs`、`/openapi.json` | 只在开发和测试环境开放 |
| 测试接口 | `/_test/…` | 只在开发和测试环境注册，生产环境不存在 |

## 2. 字段

- 字段名一律 snake_case。
- **金额**：整数"分"，字段名以 `_fen` 结尾（如 `amount_fen`）；后端用 `Fen` 类型，严格拒绝小数和字符串（硬性规则 3）。
- **时间**：带时区的 ISO 8601 字符串，后端一律输出 UTC；前端按 `Asia/Shanghai` 展示。不接受不带时区的时间。
- **ID**：UUIDv7 字符串。业务编号（如 `T001`、`G0001-V01-C001`）是单独的字段，不能当主键用。
- 枚举值用大写下划线（如 `CHECKOUT_REQUESTED`），与 [state-machines.md](../domain/state-machines.md) 一致。

## 3. 错误

所有错误都返回同一种结构：

```json
{ "code": "PLT_IDEMPOTENCY_CONFLICT", "message": "给人看的说明", "request_id": "…", "details": {} }
```

| HTTP 状态 | 含义 |
|---|---|
| 400 | 业务规则不允许（`code` 说明原因） |
| 401 | 未登录，或登录已失效 |
| 403 | 没有对应的权限点 |
| 404 | 资源不存在，或无权知道它存在 |
| 409 | 状态冲突、并发冲突、幂等键冲突 |
| 422 | 请求格式校验失败（`CORE_VALIDATION_FAILED`，`details.errors` 列出字段） |
| 503 | 服务未就绪（`/ready`） |

- `code` 格式：`<模块大写缩写>_<原因>`，如 `SES_TABLE_NOT_LOCKED`；公共错误用 `CORE_` 前缀。前端按 `code` 分支处理，不解析 `message`。
- 错误信息和 `details` 中不能出现个人资料（硬性规则 9）。

## 4. 写接口与幂等

- 所有写接口（POST / PUT / PATCH / DELETE）必须带请求头 `Idempotency-Key`（≤128 字符，前端用 `newIdempotencyKey()` 生成）。缺少时返回 400 `PLT_IDEMPOTENCY_KEY_REQUIRED`。
- 同一个键、同样的请求体：返回第一次的结果，不重复执行。
- 同一个键、不同的请求体：返回 409 `PLT_IDEMPOTENCY_CONFLICT`。
- 用户点"重试"时沿用同一个键；用户重新发起操作时生成新键。重复提交会多花钱或多记账的写操作，小程序用 `services/pending.ts`，后台用 `src/pending.tsx` 的 `useSafeWrite`：发送前记下键和内容，没收到结果就先让用户确认（S37、S38）。
- 摘要要包含全部业务内容，否则同键换了内容不会报冲突。会员码这类凭证只参与算摘要，不以明文保存。
- 实现：路由用 `idempotency.require_key` 取键，在同一个事务里用 `idempotency.run` 包住业务逻辑；返回 JSON 的接口用 `idempotency.respond`（见 `backend/app/str/api.py`）。
- 幂等记录长期保留，但响应里的昵称、头像、脱敏手机号满 24 小时后清成 `null`，之后重试拿到的结果里没有这些。响应新增这类字段时要列进 `idempotency.PERSONAL_FIELDS`（S49）。
- **例外：签发令牌或一次性密钥的接口不走幂等记录**，因为幂等记录会把响应（含明文令牌）存进数据库。包括：登录 `auth/wechat-login`、后台登录票据及扫码确认 `admin-login/*`、身份码 `me/identity-code`、邀请码 `staff-invites`、桌位标签 `tables/{id}/tags`、盒子标签 `gam/copies/{id}/tags`（S3）。重复提交只会多生成一个码，没有其他副作用；前端调用时不带幂等键。

## 5. 请求追踪与日志

- 请求头 `X-Request-ID` 可以由调用方传入（64 位以内的字母、数字、`-`、`_`），不传或不符合时后端生成；响应头和错误体都会带上它。
- 日志是 JSON，每条都带 `request_id`；手机号、openid 等在输出前脱敏，数据库报错不带写入的值。访问日志（后端和 Nginx）不记录查询串、客户端 IP 和路径里的凭证：后端只记路由，Nginx 把凭证换成 `*`（S48）。
- **新增接口的路径里有凭证**（支付码、令牌、会员码等）时，要在 `infra/nginx/http-common.conf` 加遮盖规则；`backend/tests/core/test_access_log.py` 会检查。

## 6. 鉴权（S2）

- 请求头 `Authorization: Bearer <token>`。令牌是不透明的随机串，数据库只存 SHA-256 哈希；**所有环境都必须带令牌**（S1 的开发环境演示身份已去掉）。
- 两种会话：小程序会话（`wechat-login` 签发，默认 30 天）和后台会话（扫码确认后由后台轮询领取，默认 12 小时）。后台会话的用户不再是在职员工时立即失效。
- 每次请求实时解析身份和权限点（停用员工、改权限立即生效）。依赖：`CurrentPrincipal`（必须登录）、`OptionalPrincipal`、`require_staff()`（在职员工）、`require_permission(code)`（权限点）。
- 错误码：未登录或令牌无效 401 `CORE_AUTH_REQUIRED` / `CORE_AUTH_INVALID`；不是员工 403 `CORE_STAFF_REQUIRED`；缺权限点 403 `CORE_PERMISSION_DENIED`（`details.permission` 给出缺少的权限点）。
- **新增权限点**（S28b，[ADR 0015](adr/0015-permission-menu-tables.md)）要同时做三件事，缺一启动核对或测试就不通过：
  1. 编码加进 `backend/app/core/permissions.py`，接口用 `require_permission("<编码>")`；
  2. 写迁移插入 `iam.permission`（中英日名称和分组、排序、店员默认、需原因），店员默认有的再给已有的 `staff` 角色补 `iam.role_permission`；
  3. 更新 permissions.md §3；店员默认有的同时加进 `backend/tests/perms.py`。
- **新增后台菜单**：写迁移插入 `iam.menu`、`iam.menu_permission`，并在 `apps/admin-web/src/menu.ts` 登记编号和路径、在 `main.tsx` 登记页面。迁移里的数据直接写死，不引用应用代码。
- 需原因的权限点（permissions.md §3）：请求体带 `reason` 字段（1~200 字），写入审计日志。
- 码值格式（扫码只打开页面，硬性规则 7）：桌位标签 `{PUBLIC_BASE_URL}/t/<令牌>`（Nginx 跳到小程序 C-05）；盒子标签 `{PUBLIC_BASE_URL}/g/<令牌>`（Nginx 跳到 C-03，店员模式转 S-06，S3）；后台登录 `bg:login:<密钥>`；员工邀请 `bg:invite:<码>`；顾客身份码 `bg:id:<令牌>`。
- 前端：小程序令牌存在适配层 storage，`services/api.ts` 统一加令牌和幂等键，401 回登录页；后台令牌存 localStorage，401 回扫码登录页。

## 6a. 设置的版本（S28e）

- 用配置版本保存的设置：读取时响应头 `X-Config-Base` 给出读到的键和版本（如 `txn.settings=s3`），保存（PUT）时原样带回。期间被别人改过 → 409 `PLT_CONFIG_CHANGED`，不保存。没带的照常保存。
- 由中间件和 `plt.service.config` 统一处理，新增设置接口不用另写；后台由 `apps/admin-web/src/config-base.ts` 自动带回。

## 7. 前端类型

- 前端 API 类型全部由 OpenAPI 生成（硬性规则 8）：后端改了接口就执行 `make api`，并提交 `packages/api-client` 和 `packages/labels/src/defaults.gen.ts`（数据字典默认值，S28c）的生成结果；CI 会检查是否最新。
- 后台用 `createApiClient`（openapi-fetch）。小程序运行时没有浏览器 `fetch`，通过适配层的 `request` 发请求，再用生成的 `paths` 类型标注返回值。

## 8. 列表与分页

- 小列表（桌位、员工、角色等）一次返回全部，不分页。
- 按时间倒序的长列表用游标：`limit`（默认 50，最大 200）+ `before_id`（上一页最后一条的 id），返回条数等于 `limit` 时还有下一页（如 `GET /api/v1/plt/audit`）。
- 筛选参数直接用字段名作查询参数（如 `actor_id`、`target_type`），时间范围用 `since`（含）/ `until`（不含），带时区。
