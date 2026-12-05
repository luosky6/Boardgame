# 接口约定

> 状态：**已确认**（S1） · 更新：2026-12-05 · 关联：PLT-03、PLT-04 · SPEC §14 · 来源：[S1 plan §3](../slices/S1/plan.md)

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
- 用户点"重试"时沿用同一个键；用户重新发起操作时生成新键。
- 实现：路由用 `idempotency.require_key` 取键，在同一个事务里用 `idempotency.run` 包住业务逻辑（见 `backend/app/plt/dev_api.py` 的示例）。

## 5. 请求追踪与日志

- 请求头 `X-Request-ID` 可以由调用方传入，不传时后端生成；响应头和错误体都会带上它。
- 日志是 JSON，每条都带 `request_id`；手机号、openid 等在输出前脱敏。访问日志不记录查询串和客户端 IP。

## 6. 鉴权

- 请求头 `Authorization: Bearer <token>`。登录和令牌在 S2 实现。
- S1 的占位依赖 `CurrentPrincipal` 在开发 / 测试环境返回演示身份，在生产环境一律返回 401 `CORE_AUTH_NOT_CONFIGURED`。

## 7. 前端类型

- 前端 API 类型全部由 OpenAPI 生成（硬性规则 8）：后端改了接口就执行 `make api`，并提交 `packages/api-client` 下的生成结果；CI 会检查是否最新。
- 后台用 `createApiClient`（openapi-fetch）。小程序运行时没有浏览器 `fetch`，通过适配层的 `request` 发请求，再用生成的 `paths` 类型标注返回值。

## 8. 待定

- 分页、排序、筛选参数的统一格式：S2 第一个列表接口时确定，并补充到这里。
